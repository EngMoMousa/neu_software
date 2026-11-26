package de.fh.drohne.bodenstation.vision

import org.opencv.calib3d.Calib3d
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.DMatch
import org.opencv.core.Mat
import org.opencv.core.MatOfDMatch
import org.opencv.core.MatOfInt
import org.opencv.core.MatOfKeyPoint
import org.opencv.core.MatOfPoint
import org.opencv.core.MatOfPoint2f
import org.opencv.core.Point
import org.opencv.core.Rect
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.features2d.BFMatcher
import org.opencv.features2d.SIFT
import org.opencv.imgproc.Imgproc
import java.util.Random
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.hypot

class StitchingException(
    message: String,
    val details: Map<String, Any> = emptyMap()
) : IllegalArgumentException(message)

data class StitchingConfig(
    val featureLimit: Int = 2400,
    val ratio: Double = 0.75,
    val ransacThreshold: Double = 3.0,
    val minMatches: Int = 24,
    val minInliers: Int = 16,
    val minInlierRatio: Double = 0.45,
    val minSpread: Double = 0.04,
    val minOverlap: Double = 0.25,
    val maxCanvasPixels: Int = 4_000_000,
    val maxCanvasSide: Int = 4096,
    val seed: Int = 20261029
)

data class ExtractedFeatures(
    val keypoints: List<Point2D>,
    val descriptors: Mat
) {
    fun release() {
        descriptors.release()
    }
}

data class PairRegistration(
    val homography: DoubleArray,
    val diagnostics: Map<String, Any>
)

data class ComposedMosaic(
    val image: Mat,
    val coverage: Mat, // CV_16UC1
    val transforms: List<DoubleArray>,
    val anchorToMap: DoubleArray,
    val coveredPixels: Int
) {
    fun release() {
        image.release()
        coverage.release()
    }
}

/**
 * OpenCV planar registration and distance-weighted blending mosaic matching bodenstation/video_sandbox/stitching.py.
 */
object StitchingEngine {

    fun detectFeatures(grayImage: Mat, mask: Mat?, config: StitchingConfig): ExtractedFeatures {
        val sift = SIFT.create(config.featureLimit)
        val kpMat = MatOfKeyPoint()
        val descriptors = Mat()
        try {
            sift.detectAndCompute(grayImage, mask ?: Mat(), kpMat, descriptors)
            val pts = kpMat.toArray().map { Point2D(it.pt.x, it.pt.y) }
            return ExtractedFeatures(pts, descriptors)
        } finally {
            kpMat.release()
        }
    }

    fun estimatePair(
        sourceWidth: Int,
        sourceHeight: Int,
        targetWidth: Int,
        targetHeight: Int,
        sourceFeatures: ExtractedFeatures,
        targetFeatures: ExtractedFeatures,
        config: StitchingConfig,
        seedOffset: Int = 0
    ): PairRegistration {
        val stats = linkedMapOf<String, Any>(
            "source_features" to sourceFeatures.keypoints.size,
            "target_features" to targetFeatures.keypoints.size
        )
        if (sourceFeatures.descriptors.empty() || targetFeatures.descriptors.empty() ||
            minOf(sourceFeatures.keypoints.size, targetFeatures.keypoints.size) < config.minMatches
        ) {
            throw StitchingException("Zu wenige Bildmerkmale fuer eine verlaessliche Zuordnung.", stats)
        }

        val matcher = BFMatcher.create(Core.NORM_L2)
        val forward = mutableListOf<MatOfDMatch>()
        val reverse = mutableListOf<MatOfDMatch>()
        matcher.knnMatch(sourceFeatures.descriptors, targetFeatures.descriptors, forward, 2)
        matcher.knnMatch(targetFeatures.descriptors, sourceFeatures.descriptors, reverse, 2)

        val reciprocal = HashMap<Int, Int>()
        for (m in reverse) {
            val arr = m.toArray()
            if (arr.size == 2 && arr[0].distance < config.ratio * arr[1].distance) {
                reciprocal[arr[0].queryIdx] = arr[0].trainIdx
            }
            m.release()
        }

        val good = mutableListOf<DMatch>()
        for (m in forward) {
            val arr = m.toArray()
            if (arr.size == 2 &&
                arr[0].distance < config.ratio * arr[1].distance &&
                reciprocal[arr[0].trainIdx] == arr[0].queryIdx
            ) {
                good.add(arr[0])
            }
            m.release()
        }

        stats["mutual_ratio_matches"] = good.size
        if (good.size < config.minMatches) {
            throw StitchingException("Zu wenige beidseitig bestaetigte Merkmalszuordnungen.", stats)
        }

        val srcPts = good.map { sourceFeatures.keypoints[it.queryIdx] }
        val dstPts = good.map { targetFeatures.keypoints[it.trainIdx] }

        // Hold out 20% (at least 4) matches before RANSAC fitting for independent verification.
        val indices = (good.indices).toMutableList()
        val rng = Random((config.seed + seedOffset).toLong())
        for (i in indices.lastIndex downTo 1) {
            val j = rng.nextInt(i + 1)
            val tmp = indices[i]
            indices[i] = indices[j]
            indices[j] = tmp
        }
        val heldOutCount = maxOf(4, good.size / 5)
        val fitFlags = BooleanArray(good.size) { true }
        for (k in 0 until heldOutCount) {
            fitFlags[indices[k]] = false
        }

        val fitIndices = good.indices.filter { fitFlags[it] }
        val heldOutIndices = good.indices.filter { !fitFlags[it] }

        val srcFitMat = MatOfPoint2f(*fitIndices.map { Point(srcPts[it].x, srcPts[it].y) }.toTypedArray())
        val dstFitMat = MatOfPoint2f(*fitIndices.map { Point(dstPts[it].x, dstPts[it].y) }.toTypedArray())
        val maskMat = Mat()
        val hMat = try {
            Calib3d.findHomography(
                srcFitMat,
                dstFitMat,
                Calib3d.RANSAC,
                config.ransacThreshold,
                maskMat,
                3000,
                0.995
            )
        } finally {
            srcFitMat.release()
            dstFitMat.release()
        }

        if (hMat.empty() || maskMat.empty()) {
            hMat.release()
            maskMat.release()
            throw StitchingException("Keine stabile Homographie gefunden.", stats)
        }

        val hArr = DoubleArray(9)
        hMat.get(0, 0, hArr)
        val maskBytes = ByteArray(maskMat.rows() * maskMat.cols())
        maskMat.get(0, 0, maskBytes)
        hMat.release()
        maskMat.release()

        val inlierFlags = BooleanArray(good.size)
        var inlierCount = 0
        for (k in fitIndices.indices) {
            if (maskBytes[k].toInt() != 0) {
                inlierFlags[fitIndices[k]] = true
                inlierCount++
            }
        }
        val inlierRatio = inlierCount.toDouble() / fitIndices.size
        stats["fit_matches"] = fitIndices.size
        stats["inliers"] = inlierCount
        stats["inlier_ratio"] = inlierRatio
        stats["held_out_matches"] = heldOutIndices.size

        if (inlierCount < config.minInliers || inlierRatio < config.minInlierRatio) {
            throw StitchingException("Zu wenige konsistente Zuordnungen fuer die Karte.", stats)
        }

        val inlierSrc = good.indices.filter { inlierFlags[it] }.map { srcPts[it] }
        val inlierDst = good.indices.filter { inlierFlags[it] }.map { dstPts[it] }
        val srcSpread = convexHullArea(inlierSrc) / (sourceWidth.toDouble() * sourceHeight.toDouble())
        val dstSpread = convexHullArea(inlierDst) / (targetWidth.toDouble() * targetHeight.toDouble())
        stats["source_inlier_spread"] = srcSpread
        stats["target_inlier_spread"] = dstSpread
        if (minOf(srcSpread, dstSpread) < config.minSpread) {
            throw StitchingException(
                "Merkmale liegen nur in einem kleinen Bildbereich; keine tragfaehige Bodenregistrierung.",
                stats
            )
        }

        val geom = checkPairGeometry(hArr, sourceWidth, sourceHeight, targetWidth, targetHeight, config)
        stats.putAll(geom)

        val projectedAll = try {
            HomographyMath.projectPoints(hArr, srcPts)
        } catch (e: Exception) {
            throw StitchingException(e.message ?: "Projektionsfehler", stats)
        }
        val errors = projectedAll.zip(dstPts).map { (p, t) -> hypot(p.x - t.x, p.y - t.y) }
        val inlierErrors = good.indices.filter { inlierFlags[it] }.map { errors[it] }
        val heldOutErrors = heldOutIndices.map { errors[it] }
        val heldOutPassFrac = heldOutErrors.count { it <= config.ransacThreshold }.toDouble() / heldOutErrors.size

        stats["inlier_median_error_px"] = HomographyMath.median(inlierErrors)
        stats["inlier_p95_error_px"] = HomographyMath.percentile(inlierErrors, 95.0)
        stats["held_out_median_error_px"] = HomographyMath.median(heldOutErrors)
        stats["held_out_fraction_within_threshold"] = heldOutPassFrac

        if (heldOutPassFrac < 0.5) {
            throw StitchingException("Zurueckgehaltene Merkmalszuordnungen bestaetigen die Ausrichtung nicht.", stats)
        }

        return PairRegistration(homography = HomographyMath.normalize(hArr), diagnostics = stats)
    }

    private fun checkPairGeometry(
        matrix: DoubleArray,
        sourceWidth: Int,
        sourceHeight: Int,
        targetWidth: Int,
        targetHeight: Int,
        config: StitchingConfig
    ): Map<String, Any> {
        val polygon = try {
            HomographyMath.projectedCorners(matrix, sourceWidth, sourceHeight)
        } catch (e: Exception) {
            throw StitchingException(e.message ?: "Ungueltige Homographie")
        }
        val area = HomographyMath.polygonArea(polygon)
        val original = HomographyMath.polygonArea(HomographyMath.imageCorners(sourceWidth, sourceHeight))
        val areaRatio = area / original.coerceAtLeast(1.0)
        if (areaRatio !in 0.25..4.0) {
            throw StitchingException(
                "Zu grosse Groessenveraenderung zwischen den Aufnahmen.",
                mapOf("area_ratio" to areaRatio)
            )
        }

        val targetCorners = HomographyMath.imageCorners(targetWidth, targetHeight)
        val p1 = MatOfPoint2f(*polygon.map { Point(it.x, it.y) }.toTypedArray())
        val p2 = MatOfPoint2f(*targetCorners.map { Point(it.x, it.y) }.toTypedArray())
        val interMat = Mat()
        val intersection = try {
            Imgproc.intersectConvexConvex(p1, p2, interMat).toDouble()
        } finally {
            p1.release()
            p2.release()
            interMat.release()
        }
        val targetArea = HomographyMath.polygonArea(targetCorners)
        val overlap = intersection / minOf(area, targetArea).coerceAtLeast(1.0)
        if (overlap < config.minOverlap) {
            throw StitchingException(
                "Zu wenig geometrische Ueberlappung.",
                mapOf("overlap_fraction" to overlap)
            )
        }
        return mapOf("area_ratio" to areaRatio, "overlap_fraction" to overlap)
    }

    private fun convexHullArea(points: List<Point2D>): Double {
        if (points.size < 3) return 0.0
        val mat = MatOfPoint(*points.map { Point(it.x, it.y) }.toTypedArray())
        val hullIdx = MatOfInt()
        val hullMat = MatOfPoint()
        return try {
            Imgproc.convexHull(mat, hullIdx)
            val arr = mat.toArray()
            val hullPts = hullIdx.toArray().map { arr[it] }.toTypedArray()
            hullMat.fromArray(*hullPts)
            Imgproc.contourArea(hullMat)
        } finally {
            mat.release()
            hullIdx.release()
            hullMat.release()
        }
    }

    fun compose(images: List<Mat>, anchorTransforms: List<DoubleArray>, config: StitchingConfig): ComposedMosaic {
        if (images.isEmpty() || images.size != anchorTransforms.size || images.size > 30) {
            throw StitchingException("Bilder und Transformationen passen nicht zusammen (maximal 30 Aufnahmen).")
        }

        var minX = Double.POSITIVE_INFINITY
        var minY = Double.POSITIVE_INFINITY
        var maxX = Double.NEGATIVE_INFINITY
        var maxY = Double.NEGATIVE_INFINITY

        for (i in images.indices) {
            val img = images[i]
            val poly = try {
                HomographyMath.projectedCorners(anchorTransforms[i], img.cols(), img.rows())
            } catch (e: Exception) {
                throw StitchingException(e.message ?: "Ungueltige Homographie")
            }
            for (pt in poly) {
                if (pt.x < minX) minX = pt.x
                if (pt.y < minY) minY = pt.y
                if (pt.x > maxX) maxX = pt.x
                if (pt.y > maxY) maxY = pt.y
            }
        }

        val lowX = floor(minX)
        val lowY = floor(minY)
        val width = (ceil(maxX) + 1.0 - lowX).toInt()
        val height = (ceil(maxY) + 1.0 - lowY).toInt()
        if (minOf(width, height) < 1 ||
            maxOf(width, height) > config.maxCanvasSide ||
            width.toLong() * height.toLong() > config.maxCanvasPixels.toLong()
        ) {
            throw StitchingException(
                "Kartenflaeche ueberschreitet die Arbeitsgrenzen; Registrierung pruefen.",
                mapOf("canvas_size" to listOf(width, height))
            )
        }

        val translation = HomographyMath.translation(-lowX, -lowY)
        val transforms = anchorTransforms.map { HomographyMath.multiply(translation, it) }

        val colorsAcc = Mat.zeros(height, width, CvType.CV_32FC3)
        val weightsAcc = Mat.zeros(height, width, CvType.CV_32FC1)
        val coverage = Mat.zeros(height, width, CvType.CV_16UC1)
        val outSize = Size(width.toDouble(), height.toDouble())

        try {
            for (i in images.indices) {
                val img = images[i]
                val h = img.rows()
                val w = img.cols()

                val padded = Mat.zeros(h + 2, w + 2, CvType.CV_8UC1)
                val inner = padded.submat(Rect(1, 1, w, h))
                inner.setTo(Scalar(1.0))
                inner.release()

                val distPadded = Mat()
                val distCrop = Mat()
                val imgFloat = Mat()
                val dist3 = Mat()
                val weightedImg = Mat()
                val warpedColor = Mat()
                val warpedWeight = Mat()
                val validOne = Mat.ones(h, w, CvType.CV_8UC1)
                val warpedValid = Mat()
                val warpedValid16 = Mat()
                val hMat = Mat(3, 3, CvType.CV_64FC1)

                try {
                    hMat.put(0, 0, *transforms[i])
                    Imgproc.distanceTransform(padded, distPadded, Imgproc.DIST_L2, 3)
                    distPadded.submat(Rect(1, 1, w, h)).copyTo(distCrop)
                    val maxDist = Core.minMaxLoc(distCrop).maxVal.coerceAtLeast(1e-6)
                    Core.multiply(distCrop, Scalar(1.0 / maxDist), distCrop)

                    img.convertTo(imgFloat, CvType.CV_32FC3)
                    Core.merge(listOf(distCrop, distCrop, distCrop), dist3)
                    Core.multiply(imgFloat, dist3, weightedImg)

                    Imgproc.warpPerspective(weightedImg, warpedColor, hMat, outSize, Imgproc.INTER_LINEAR)
                    Imgproc.warpPerspective(distCrop, warpedWeight, hMat, outSize, Imgproc.INTER_LINEAR)
                    Imgproc.warpPerspective(validOne, warpedValid, hMat, outSize, Imgproc.INTER_NEAREST)

                    Core.add(colorsAcc, warpedColor, colorsAcc)
                    Core.add(weightsAcc, warpedWeight, weightsAcc)
                    warpedValid.convertTo(warpedValid16, CvType.CV_16UC1)
                    Core.add(coverage, warpedValid16, coverage)
                } finally {
                    padded.release()
                    distPadded.release()
                    distCrop.release()
                    imgFloat.release()
                    dist3.release()
                    weightedImg.release()
                    warpedColor.release()
                    warpedWeight.release()
                    validOne.release()
                    warpedValid.release()
                    warpedValid16.release()
                    hMat.release()
                }
            }

            // Normalize colorsAcc / max(weightsAcc, 1e-8) only where coverage > 0.
            val safeWeights = Mat()
            val safeWeights3 = Mat()
            val normalizedFloat = Mat()
            val mosaic8u = Mat.zeros(height, width, CvType.CV_8UC3)
            val visibleMask = Mat()
            val mosaicFinal = Mat.zeros(height, width, CvType.CV_8UC3)

            try {
                Core.max(weightsAcc, Scalar(1e-8), safeWeights)
                Core.merge(listOf(safeWeights, safeWeights, safeWeights), safeWeights3)
                Core.divide(colorsAcc, safeWeights3, normalizedFloat)
                normalizedFloat.convertTo(mosaic8u, CvType.CV_8UC3)
                Core.compare(coverage, Scalar(0.0), visibleMask, Core.CMP_GT)
                mosaic8u.copyTo(mosaicFinal, visibleMask)
                val coveredPixels = Core.countNonZero(visibleMask)
                return ComposedMosaic(
                    image = mosaicFinal,
                    coverage = coverage,
                    transforms = transforms,
                    anchorToMap = translation,
                    coveredPixels = coveredPixels
                )
            } finally {
                safeWeights.release()
                safeWeights3.release()
                normalizedFloat.release()
                mosaic8u.release()
                visibleMask.release()
            }
        } catch (e: Exception) {
            coverage.release()
            throw e
        } finally {
            colorsAcc.release()
            weightsAcc.release()
        }
    }
}
