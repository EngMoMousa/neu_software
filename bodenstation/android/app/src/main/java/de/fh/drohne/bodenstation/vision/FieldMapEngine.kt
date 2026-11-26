package de.fh.drohne.bodenstation.vision

import android.graphics.Bitmap
import org.json.JSONArray
import org.json.JSONObject
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfDouble
import org.opencv.core.MatOfPoint
import org.opencv.core.MatOfPoint2f
import org.opencv.core.Point
import org.opencv.core.Rect
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.imgcodecs.Imgcodecs
import org.opencv.imgproc.Imgproc
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import kotlin.math.roundToInt

data class FieldMapConfig(
    val sampleSeconds: Double = 0.75,
    val maxWidth: Int = 640,
    val maxKeyframes: Int = 24,
    val maxSamples: Int = 600,
    val minSharpness: Double = 12.0,
    val minNewFraction: Double = 0.08,
    val minMotionFraction: Double = 0.06,
    val maxCanvasPixels: Int = 4_000_000
)

data class KeyframeMetadata(
    val imageId: Int,
    val sourceFrameIndex: Int,
    val videoTimeSeconds: Double,
    val originalWidth: Int,
    val originalHeight: Int,
    val workingWidth: Int,
    val workingHeight: Int,
    val workingBgrSha256: String
)

data class CoverageContour(
    val contourId: Int,
    val parentId: Int,
    val anchorPoints: List<Point2D>,
    val relativePoints: List<Point2D>?
)

data class FieldMapSnapshot(
    val revision: Int,
    val status: String,
    val message: String,
    val streamId: String?,
    val keyframes: Int,
    val samples: Int,
    val mapBitmap: Bitmap?,
    val mapWidth: Int,
    val mapHeight: Int,
    val objects: List<MappedTarget>,
    val originAnchor: Point2D?,
    val originCanvas: Point2D?,
    val canvasToAnchor: DoubleArray?,
    val anchorWidth: Int,
    val anchorHeight: Int,
    val coveredPixels: Int,
    val currentRegistered: Boolean,
    val sourceFrameIndex: Int,
    val sourceTimeSeconds: Double,
    val workMs: Double
)

/**
 * Complete Android port of bodenstation/video_sandbox/field_mapping.py FieldMapEngine.
 * Maintains stable anchor coordinates, masked SIFT registration, origin (0,0),
 * multi-view object registry, coverage contours, and full export bundles.
 */
class FieldMapEngine(
    val profile: ColorProfile,
    val config: FieldMapConfig = FieldMapConfig()
) {
    private val stitchingConfig = StitchingConfig(
        featureLimit = 2400,
        maxCanvasPixels = config.maxCanvasPixels
    )
    private val images = mutableListOf<Mat>()
    private val metadataList = mutableListOf<KeyframeMetadata>()
    private val featuresList = mutableListOf<ExtractedFeatures>()
    private val anchorTransforms = mutableListOf<DoubleArray>()
    private val registry = ObjectRegistry(profile.association)
    private val decisions = mutableListOf<JSONObject>()

    private var streamId: String? = null
    private var lastFrameIndex = -1
    private var lastTime = -1.0
    private var origin: Point2D? = null
    private var mosaic: ComposedMosaic? = null
    private var revision = 0
    private var status = "waiting"
    private var message = "Kartierung wartet auf ein geeignetes Startbild."
    private var currentFootprint: List<Point2D>? = null
    private var currentRegistered = false

    fun setOrigin(point: Point2D) {
        if (images.isEmpty() ||
            !point.x.isFinite() || !point.y.isFinite() ||
            point.x < 0.0 || point.x >= images[0].cols() ||
            point.y < 0.0 || point.y >= images[0].rows()
        ) {
            throw IllegalArgumentException("Ursprung auf einer Bodenstelle innerhalb der ersten Aufnahme waehlen.")
        }
        origin = point
        revision++
        status = "origin_set"
        message = String.format("Ursprung (0,0) gesetzt auf Ankerpixel (%.1f, %.1f).", point.x, point.y)
    }

    private fun record(decision: String, reason: String, details: Map<String, Any?> = emptyMap()): String {
        val row = JSONObject()
            .put("source_frame_index", lastFrameIndex)
            .put("source_time_seconds", lastTime)
            .put("decision", decision)
            .put("reason", reason)
        for ((k, v) in details) {
            if (v != null) row.put(k, v)
        }
        decisions.add(row)
        status = decision
        message = reason
        revision++
        return decision
    }

    fun process(bgrImage: Mat, incomingStreamId: String, frameIndex: Int, sourceTime: Double): String {
        currentRegistered = false
        if (incomingStreamId.isBlank()) {
            throw IllegalArgumentException("Streamkennung fehlt.")
        }
        if (streamId != null && streamId != incomingStreamId) {
            status = "stream_changed"
            message = "Neuer Kamerastream: Karte gespeichert lassen und neue Teilkarte starten."
            revision++
            return status
        }
        if (frameIndex <= lastFrameIndex || !sourceTime.isFinite() || sourceTime < 0.0 || sourceTime <= lastTime) {
            return record("skipped", "Warte auf neuen aufsteigenden Quellframe.")
        }
        if (decisions.size >= config.maxSamples) {
            status = "sample_limit"
            message = "Pruefbildlimit erreicht. Karte exportieren; neue Teilkarte starten."
            revision++
            return status
        }

        streamId = incomingStreamId
        lastFrameIndex = frameIndex
        lastTime = sourceTime

        val origW = bgrImage.cols()
        val origH = bgrImage.rows()
        val scale = minOf(1.0, config.maxWidth.toDouble() / origW.toDouble())
        val workW = (origW * scale).roundToInt().coerceAtLeast(16)
        val workH = (origH * scale).roundToInt().coerceAtLeast(16)
        val work = if (scale < 1.0) {
            Mat().also {
                Imgproc.resize(bgrImage, it, Size(workW.toDouble(), workH.toDouble()), 0.0, 0.0, Imgproc.INTER_AREA)
            }
        } else {
            bgrImage.clone()
        }

        var keepWork = false
        var features: ExtractedFeatures? = null
        var keepFeatures = false

        val gray = Mat()
        val lap = Mat()
        val mean = MatOfDouble()
        val std = MatOfDouble()
        var detectionResult: DetectionResult? = null
        val excluded = Mat()
        val dilateKernel = Mat.ones(13, 13, CvType.CV_8UC1)
        val featureMask = Mat()

        try {
            Imgproc.cvtColor(work, gray, Imgproc.COLOR_BGR2GRAY)
            Imgproc.Laplacian(gray, lap, CvType.CV_64F)
            Core.meanStdDev(lap, mean, std)
            val stdVal = std.get(0, 0)?.firstOrNull() ?: 0.0
            val sharpness = stdVal * stdVal
            if (sharpness < config.minSharpness) {
                return record(
                    "low_sharpness",
                    "Zu wenig Bildschaerfe fuer eine neue Kartenzuordnung.",
                    mapOf("sharpness" to sharpness)
                )
            }

            detectionResult = ColorTargetDetector.detect(work, profile)
            // Exclude colored targets from ground-motion SIFT features
            Imgproc.dilate(detectionResult.combinedMask, excluded, dilateKernel)
            Core.bitwise_not(excluded, featureMask)
            clearBorder(featureMask, 5)

            features = StitchingEngine.detectFeatures(gray, featureMask, stitchingConfig)
            if (features.descriptors.empty() || features.keypoints.size < stitchingConfig.minMatches) {
                return record(
                    "insufficient_ground_features",
                    "Zu wenige Bodenmerkmale ausserhalb der Farbziele. Strukturierte Bodenflaeche aufnehmen.",
                    mapOf("features" to features.keypoints.size)
                )
            }

            var pair: PairRegistration? = null
            var referenceIdx: Int? = null
            var matrix = HomographyMath.identity()
            var novelty: NoveltyMetrics? = null
            var isKeyframe = true

            if (images.isNotEmpty()) {
                val options = linkedSetOf(images.lastIndex, 0, images.size / 2)
                var lastFailure: StitchingException? = null
                for (idx in options) {
                    try {
                        val candidate = StitchingEngine.estimatePair(
                            workW, workH,
                            images[idx].cols(), images[idx].rows(),
                            features, featuresList[idx],
                            stitchingConfig,
                            seedOffset = frameIndex % 10000
                        )
                        pair = candidate
                        referenceIdx = idx
                        matrix = HomographyMath.multiply(anchorTransforms[idx], candidate.homography)
                        break
                    } catch (exc: StitchingException) {
                        lastFailure = exc
                    }
                }
                if (pair == null || referenceIdx == null) {
                    return record(
                        "registration_rejected",
                        lastFailure?.message ?: "Keine verlaessliche Bild-zu-Karte-Zuordnung; bisherige Karte bleibt erhalten."
                    )
                }

                novelty = HomographyMath.pairNovelty(
                    pair.homography,
                    workW, workH,
                    images[referenceIdx].cols(), images[referenceIdx].rows()
                )
                isKeyframe = novelty.newFraction >= config.minNewFraction ||
                    novelty.cornerMotionFraction >= config.minMotionFraction

                val currentMosaic = mosaic
                if (!isKeyframe && currentMosaic != null) {
                    val toCanvas = HomographyMath.multiply(currentMosaic.anchorToMap, matrix)
                    for (det in detectionResult.detections) {
                        val pt = HomographyMath.projectPoint(toCanvas, det.centroid)
                        val cx = pt.x.roundToInt()
                        val cy = pt.y.roundToInt()
                        val covH = currentMosaic.coverage.rows()
                        val covW = currentMosaic.coverage.cols()
                        val covered = if (cx in 0 until covW && cy in 0 until covH) {
                            (currentMosaic.coverage.get(cy, cx)?.firstOrNull() ?: 0.0) > 0.0
                        } else {
                            false
                        }
                        if (!covered) {
                            isKeyframe = true
                            break
                        }
                    }
                }
            }

            if (isKeyframe && images.size >= config.maxKeyframes) {
                return record(
                    "keyframe_limit",
                    "Kartenlimit erreicht (${config.maxKeyframes} Schluesselbilder). Teilkarte exportieren."
                )
            }

            val nextMosaic: ComposedMosaic? = if (isKeyframe) {
                try {
                    StitchingEngine.compose(images + work, anchorTransforms + matrix, stitchingConfig)
                } catch (exc: StitchingException) {
                    return record("geometry_rejected", exc.message ?: "Geometrie abgelehnt.")
                }
            } else {
                mosaic
            }

            val candidateId = decisions.size
            val observations = detectionResult.detections.mapIndexed { idx, det ->
                val anchorPt = HomographyMath.projectPoint(matrix, det.centroid)
                val poly = HomographyMath.projectPoints(matrix, det.contourPoints)
                val mapArea = HomographyMath.polygonArea(poly).coerceAtLeast(1e-3)
                MapObservation(
                    observationId = "F$frameIndex-D$idx",
                    imageId = candidateId,
                    sourceFrameIndex = frameIndex,
                    classId = det.classId,
                    classLabel = det.classLabel,
                    workingPoint = det.centroid,
                    workingBbox = det.bbox,
                    anchorPoint = anchorPt,
                    mapArea = mapArea,
                    workingArea = det.area,
                    sourceTimeSeconds = sourceTime
                )
            }
            registry.addFrame(candidateId, observations)

            if (isKeyframe && nextMosaic != null) {
                mosaic?.release()
                mosaic = nextMosaic
                images.add(work)
                metadataList.add(
                    KeyframeMetadata(
                        imageId = images.lastIndex,
                        sourceFrameIndex = frameIndex,
                        videoTimeSeconds = sourceTime,
                        originalWidth = origW,
                        originalHeight = origH,
                        workingWidth = workW,
                        workingHeight = workH,
                        workingBgrSha256 = sha256Mat(work)
                    )
                )
                featuresList.add(features)
                anchorTransforms.add(matrix)
                keepWork = true
                keepFeatures = true
            }

            currentRegistered = true
            currentFootprint = HomographyMath.projectPoints(matrix, HomographyMath.imageCorners(workW, workH))
            return record(
                if (isKeyframe) "keyframe" else "registered_sample",
                if (isKeyframe) "Karte erweitert (${images.size} Schluesselbilder)." else "Neue Beobachtung auf vorhandene Karte bezogen.",
                mapOf(
                    "detections" to detectionResult.detections.size,
                    "reference_keyframe" to referenceIdx,
                    "sharpness" to sharpness,
                    "new_fraction" to novelty?.newFraction,
                    "corner_motion_fraction" to novelty?.cornerMotionFraction
                )
            )
        } finally {
            detectionResult?.release()
            gray.release()
            lap.release()
            mean.release()
            std.release()
            excluded.release()
            dilateKernel.release()
            featureMask.release()
            if (!keepWork) work.release()
            if (!keepFeatures) features?.release()
        }
    }

    fun coverageContours(): List<CoverageContour> {
        val current = mosaic ?: return emptyList()
        val mask = Mat()
        val hierarchy = Mat()
        val contours = mutableListOf<MatOfPoint>()
        try {
            Core.compare(current.coverage, Scalar(0.0), mask, Core.CMP_GT)
            Imgproc.findContours(mask, contours, hierarchy, Imgproc.RETR_TREE, Imgproc.CHAIN_APPROX_SIMPLE)
            val inv = HomographyMath.invert(current.anchorToMap)
            val rows = mutableListOf<CoverageContour>()
            for (i in contours.indices) {
                val poly2f = MatOfPoint2f(*contours[i].toArray())
                val approx = MatOfPoint2f()
                try {
                    Imgproc.approxPolyDP(poly2f, approx, 1.0, true)
                    val anchorPts = approx.toArray().map { HomographyMath.projectPoint(inv, Point2D(it.x, it.y)) }
                    val parentId = if (!hierarchy.empty() && hierarchy.cols() > i) {
                        hierarchy.get(0, i)[3].toInt()
                    } else {
                        -1
                    }
                    rows.add(
                        CoverageContour(
                            contourId = i,
                            parentId = parentId,
                            anchorPoints = anchorPts,
                            relativePoints = origin?.let { o -> anchorPts.map { HomographyMath.relativePoint(it, o) } }
                        )
                    )
                } finally {
                    poly2f.release()
                    approx.release()
                }
            }
            return rows
        } finally {
            contours.forEach { it.release() }
            hierarchy.release()
            mask.release()
        }
    }

    private fun renderAnnotatedMat(objects: List<MappedTarget>): Mat? {
        val current = mosaic ?: return null
        val image = current.image.clone()
        // Green contour: observed image area
        for (contour in coverageContours()) {
            val pts = contour.anchorPoints.map { HomographyMath.projectPoint(current.anchorToMap, it) }
            if (pts.size >= 2) {
                val polyMat = MatOfPoint(*pts.map { Point(it.x.roundToInt().toDouble(), it.y.roundToInt().toDouble()) }.toTypedArray())
                Imgproc.polylines(image, listOf(polyMat), true, Scalar(90.0, 200.0, 90.0), 1, Imgproc.LINE_AA)
                polyMat.release()
            }
        }
        // Cyan contour: latest registered camera footprint
        val footprint = currentFootprint
        if (currentRegistered && footprint != null && footprint.size >= 3) {
            val pts = footprint.map { HomographyMath.projectPoint(current.anchorToMap, it) }
            val polyMat = MatOfPoint(*pts.map { Point(it.x.roundToInt().toDouble(), it.y.roundToInt().toDouble()) }.toTypedArray())
            Imgproc.polylines(image, listOf(polyMat), true, Scalar(255.0, 200.0, 0.0), 2, Imgproc.LINE_AA)
            polyMat.release()
        }
        // Target circles & IDs
        for (obj in objects) {
            val center = Point(obj.canvasPoint.x.roundToInt().toDouble(), obj.canvasPoint.y.roundToInt().toDouble())
            val color = when {
                obj.status != "confirmed" -> Scalar(150.0, 150.0, 150.0)
                obj.classId == "blue_target" -> Scalar(230.0, 140.0, 30.0)
                else -> Scalar(30.0, 60.0, 230.0)
            }
            Imgproc.circle(image, center, 12, color, 2, Imgproc.LINE_AA)
            val text = obj.objectId + if (obj.status != "confirmed") "?" else ""
            val textPos = Point(center.x + 12.0, center.y - 8.0)
            Imgproc.putText(image, text, textPos, Imgproc.FONT_HERSHEY_SIMPLEX, 0.45, Scalar(0.0, 0.0, 0.0), 3, Imgproc.LINE_AA)
            Imgproc.putText(image, text, textPos, Imgproc.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, Imgproc.LINE_AA)
        }
        // Yellow origin (0,0) crosshair
        origin?.let { o ->
            val oc = HomographyMath.projectPoint(current.anchorToMap, o)
            val pt = Point(oc.x.roundToInt().toDouble(), oc.y.roundToInt().toDouble())
            Imgproc.drawMarker(image, pt, Scalar(0.0, 240.0, 255.0), Imgproc.MARKER_CROSS, 25, 2)
            Imgproc.putText(
                image,
                "(0,0)",
                Point(pt.x + 10.0, pt.y + 22.0),
                Imgproc.FONT_HERSHEY_SIMPLEX,
                0.55,
                Scalar(0.0, 240.0, 255.0),
                2,
                Imgproc.LINE_AA
            )
        }
        return image
    }

    fun snapshot(workMs: Double = 0.0): FieldMapSnapshot {
        val current = mosaic
        val objects = if (current != null) registry.objects(current.anchorToMap, origin) else emptyList()
        val annotated = renderAnnotatedMat(objects)
        val bitmap = annotated?.let { matToBitmap(it) }
        val mapW = annotated?.cols() ?: 0
        val mapH = annotated?.rows() ?: 0
        annotated?.release()

        val originCanvas = if (current != null && origin != null) {
            HomographyMath.projectPoint(current.anchorToMap, origin!!)
        } else null
        val canvasToAnchor = current?.let { HomographyMath.invert(it.anchorToMap) }

        return FieldMapSnapshot(
            revision = revision,
            status = status,
            message = message,
            streamId = streamId,
            keyframes = images.size,
            samples = decisions.size,
            mapBitmap = bitmap,
            mapWidth = mapW,
            mapHeight = mapH,
            objects = objects,
            originAnchor = origin,
            originCanvas = originCanvas,
            canvasToAnchor = canvasToAnchor,
            anchorWidth = images.firstOrNull()?.cols() ?: 0,
            anchorHeight = images.firstOrNull()?.rows() ?: 0,
            coveredPixels = current?.coveredPixels ?: 0,
            currentRegistered = currentRegistered,
            sourceFrameIndex = lastFrameIndex,
            sourceTimeSeconds = lastTime,
            workMs = workMs
        )
    }

    fun export(directory: File): File {
        val current = mosaic ?: throw IllegalStateException("Noch kein geeignetes Kartenbild vorhanden.")
        if (!directory.exists()) directory.mkdirs()

        val objects = registry.objects(current.anchorToMap, origin)
        val annotated = renderAnnotatedMat(objects)

        Imgcodecs.imwrite(File(directory, "mosaic.png").absolutePath, current.image)
        if (annotated != null) {
            Imgcodecs.imwrite(File(directory, "object_map.png").absolutePath, annotated)
            annotated.release()
        }
        val validMask = Mat()
        try {
            Core.compare(current.coverage, Scalar(0.0), validMask, Core.CMP_GT)
            Imgcodecs.imwrite(File(directory, "valid_mask.png").absolutePath, validMask)
        } finally {
            validMask.release()
        }

        val framesArray = JSONArray()
        for (i in images.indices) {
            val fileName = String.format("frame_%02d.png", i)
            Imgcodecs.imwrite(File(directory, fileName).absolutePath, images[i])
            val meta = metadataList[i]
            val toCanvas = HomographyMath.multiply(current.anchorToMap, anchorTransforms[i])
            framesArray.put(
                JSONObject()
                    .put("image_id", meta.imageId)
                    .put("source_frame_index", meta.sourceFrameIndex)
                    .put("video_time_seconds", meta.videoTimeSeconds)
                    .put("original_size", JSONArray(listOf(meta.originalWidth, meta.originalHeight)))
                    .put("working_size", JSONArray(listOf(meta.workingWidth, meta.workingHeight)))
                    .put("working_bgr_sha256", meta.workingBgrSha256)
                    .put("working_frame_to_anchor", matrixToJson(anchorTransforms[i]))
                    .put("working_frame_to_canvas", matrixToJson(toCanvas))
            )
        }

        val objectsJson = JSONArray()
        for (o in objects) {
            objectsJson.put(
                JSONObject()
                    .put("object_id", o.objectId)
                    .put("class_id", o.classId)
                    .put("class_label", o.classLabel)
                    .put("status", o.status)
                    .put("anchor_point", JSONArray(listOf(o.anchorPoint.x, o.anchorPoint.y)))
                    .put("relative_point", o.relativePoint?.let { JSONArray(listOf(it.x, it.y)) } ?: JSONObject.NULL)
                    .put("canvas_point", JSONArray(listOf(o.canvasPoint.x, o.canvasPoint.y)))
                    .put("views", o.views)
                    .put("max_observed_scatter_px", o.maxObservedScatterPx)
                    .put("map_area_median", o.mapAreaMedian)
                    .put("last_seen_source_time", o.lastSeenSourceTime)
                    .put("semantic_class_verified", o.semanticClassVerified)
            )
        }

        val summary = JSONObject()
            .put("revision", revision)
            .put("status", status)
            .put("message", message)
            .put("stream_id", streamId)
            .put("keyframes", images.size)
            .put("samples", decisions.size)
            .put("covered_pixels", current.coveredPixels)
            .put("origin_anchor", origin?.let { JSONArray(listOf(it.x, it.y)) } ?: JSONObject.NULL)
            .put("contour_kind", "observed_image_coverage_only")
            .put("field_boundary_verified", false)
            .put("georeferenced", false)
            .put("coordinate_space", "anchor working pixels; relative x right, y up; orientation of first image")
            .put("objects", objectsJson)

        File(directory, "summary.json").writeText(summary.toString(2) + "\n")
        File(directory, "objects.json").writeText(
            JSONObject()
                .put("objects", objectsJson)
                .put("profile", JSONObject(profile.rawJson))
                .toString(2) + "\n"
        )
        File(directory, "transforms.json").writeText(
            JSONObject()
                .put("anchor_to_canvas", matrixToJson(current.anchorToMap))
                .put("origin_anchor", origin?.let { JSONArray(listOf(it.x, it.y)) } ?: JSONObject.NULL)
                .put("frames", framesArray)
                .toString(2) + "\n"
        )

        val contoursArray = JSONArray()
        for (c in coverageContours()) {
            contoursArray.put(
                JSONObject()
                    .put("contour_id", c.contourId)
                    .put("parent_id", c.parentId)
                    .put("anchor_points", pointsToJson(c.anchorPoints))
                    .put("relative_points", c.relativePoints?.let { pointsToJson(it) } ?: JSONObject.NULL)
            )
        }
        File(directory, "coverage_contours.json").writeText(
            JSONObject()
                .put("kind", "observed_image_coverage_only")
                .put("field_boundary_verified", false)
                .put("units", "anchor_pixels")
                .put("origin_anchor", origin?.let { JSONArray(listOf(it.x, it.y)) } ?: JSONObject.NULL)
                .put("contours", contoursArray)
                .toString(2) + "\n"
        )
        File(directory, "decisions.json").writeText(JSONArray(decisions).toString(2) + "\n")

        val csv = StringBuilder()
        csv.append("object_id,class_id,status,x_relative_px,y_relative_px,views,last_seen_source_time,semantic_class_verified\n")
        for (o in objects) {
            val rx = o.relativePoint?.x?.toString() ?: ""
            val ry = o.relativePoint?.y?.toString() ?: ""
            csv.append("${o.objectId},${o.classId},${o.status},$rx,$ry,${o.views},${o.lastSeenSourceTime},${o.semanticClassVerified}\n")
        }
        File(directory, "objects.csv").writeText(csv.toString())

        return directory
    }

    fun release() {
        mosaic?.release()
        mosaic = null
        images.forEach { it.release() }
        images.clear()
        featuresList.forEach { it.release() }
        featuresList.clear()
        anchorTransforms.clear()
        metadataList.clear()
    }

    private fun clearBorder(mask: Mat, margin: Int) {
        val h = mask.rows()
        val w = mask.cols()
        if (h <= margin * 2 || w <= margin * 2) return
        mask.submat(Rect(0, 0, w, margin)).apply { setTo(Scalar(0.0)); release() }
        mask.submat(Rect(0, h - margin, w, margin)).apply { setTo(Scalar(0.0)); release() }
        mask.submat(Rect(0, 0, margin, h)).apply { setTo(Scalar(0.0)); release() }
        mask.submat(Rect(w - margin, 0, margin, h)).apply { setTo(Scalar(0.0)); release() }
    }

    private fun sha256Mat(mat: Mat): String {
        val bytes = ByteArray(mat.total().toInt() * mat.channels())
        mat.get(0, 0, bytes)
        return MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }

    private fun matrixToJson(m: DoubleArray): JSONArray = JSONArray().apply {
        put(JSONArray(listOf(m[0], m[1], m[2])))
        put(JSONArray(listOf(m[3], m[4], m[5])))
        put(JSONArray(listOf(m[6], m[7], m[8])))
    }

    private fun pointsToJson(pts: List<Point2D>): JSONArray = JSONArray().apply {
        for (p in pts) put(JSONArray(listOf(p.x, p.y)))
    }

    companion object {
        fun matToBitmap(bgrMat: Mat): Bitmap {
            val rgba = Mat()
            try {
                Imgproc.cvtColor(bgrMat, rgba, Imgproc.COLOR_BGR2RGBA)
                val bitmap = Bitmap.createBitmap(rgba.cols(), rgba.rows(), Bitmap.Config.ARGB_8888)
                Utils.matToBitmap(rgba, bitmap)
                return bitmap
            } finally {
                rgba.release()
            }
        }
    }
}

/**
 * Bounded single-pending-frame background worker for live field mapping (matches FieldMapWorker in field_mapping.py).
 */
class FieldMapWorker(
    initialProfile: ColorProfile,
    private val config: FieldMapConfig = FieldMapConfig(),
    private val onSnapshot: (FieldMapSnapshot) -> Unit,
    private val onExportComplete: (Result<File>) -> Unit = {},
    private val onLog: (String) -> Unit = {}
) {
    private sealed class Command {
        data class Reset(val profile: ColorProfile) : Command()
        data class SetOrigin(val point: Point2D) : Command()
        data class Export(val directory: File, val silent: Boolean) : Command()
    }

    private data class PendingFrame(
        val mat: Mat,
        val streamId: String,
        val frameIndex: Int,
        val sourceTime: Double
    )

    private val lock = ReentrantLock()
    private val condition = lock.newCondition()
    private val commands = ArrayDeque<Command>()
    private var pending: PendingFrame? = null
    private var stopping = false
    private var lastSubmittedStream: String? = null
    private var lastSubmittedTime = -1.0

    @Volatile
    var enabled: Boolean = false

    @Volatile
    var currentProfile: ColorProfile = initialProfile
        private set

    @Volatile
    var latestSnapshot: FieldMapSnapshot? = null
        private set

    private val workerThread = Thread({ runLoop() }, "field-map-worker").apply {
        isDaemon = true
        start()
    }

    fun submit(bgrMat: Mat, streamId: String, frameIndex: Int, mediaTimeSeconds: Double): Boolean {
        if (!enabled) return false
        lock.withLock {
            if (stopping) return false
            if (lastSubmittedStream == streamId && mediaTimeSeconds - lastSubmittedTime < config.sampleSeconds) {
                return false
            }
            lastSubmittedStream = streamId
            lastSubmittedTime = mediaTimeSeconds
            pending?.mat?.release()
            pending = PendingFrame(bgrMat.clone(), streamId, frameIndex, mediaTimeSeconds)
            condition.signal()
            return true
        }
    }

    fun reset(newProfile: ColorProfile = currentProfile) {
        currentProfile = newProfile
        enqueueCommand(Command.Reset(newProfile))
    }

    fun setOrigin(point: Point2D) {
        enqueueCommand(Command.SetOrigin(point))
    }

    fun export(directory: File, silent: Boolean = false) {
        enqueueCommand(Command.Export(directory, silent))
    }

    private fun enqueueCommand(command: Command) {
        lock.withLock {
            if (stopping) return
            if (commands.size < 8) {
                commands.addLast(command)
                condition.signal()
            } else {
                onLog("Kartierung arbeitet; Auftrag kurz warten.")
            }
        }
    }

    private fun runLoop() {
        var engine = FieldMapEngine(currentProfile, config)
        try {
            while (true) {
                var cmd: Command? = null
                var frame: PendingFrame? = null
                lock.withLock {
                    while (!stopping && commands.isEmpty() && pending == null) {
                        condition.await()
                    }
                    if (stopping) return
                    if (commands.isNotEmpty()) {
                        cmd = commands.removeFirst()
                    } else {
                        frame = pending
                        pending = null
                    }
                }

                val startNs = System.nanoTime()
                try {
                    when (val c = cmd) {
                        is Command.Reset -> {
                            engine.release()
                            engine = FieldMapEngine(c.profile, config)
                            lastSubmittedStream = null
                            lastSubmittedTime = -1.0
                            onLog("Neue Teilkarte gestartet.")
                        }
                        is Command.SetOrigin -> {
                            engine.setOrigin(c.point)
                            onLog(String.format("Ursprung (0,0) gesetzt: (%.1f, %.1f)", c.point.x, c.point.y))
                        }
                        is Command.Export -> {
                            val dir = engine.export(c.directory)
                            if (!c.silent) {
                                onLog("Karte exportiert: ${dir.absolutePath}")
                                onExportComplete(Result.success(dir))
                            }
                        }
                        null -> {
                            val pkt = frame ?: continue
                            try {
                                engine.process(pkt.mat, pkt.streamId, pkt.frameIndex, pkt.sourceTime)
                            } finally {
                                pkt.mat.release()
                            }
                        }
                    }
                    val elapsedMs = (System.nanoTime() - startNs) / 1_000_000.0
                    val snap = engine.snapshot(elapsedMs)
                    latestSnapshot = snap
                    onSnapshot(snap)
                } catch (e: Exception) {
                    val msg = e.message ?: e.javaClass.simpleName
                    onLog("Kartierung: $msg")
                    val currentCmd = cmd
                    if (currentCmd is Command.Export && !currentCmd.silent) {
                        onExportComplete(Result.failure(e))
                    }
                }
            }
        } finally {
            lock.withLock {
                pending?.mat?.release()
                pending = null
            }
            engine.release()
        }
    }

    fun close() {
        enabled = false
        lock.withLock {
            stopping = true
            pending?.mat?.release()
            pending = null
            condition.signalAll()
        }
        try {
            workerThread.join(5000)
        } catch (_: InterruptedException) {
        }
    }
}
