package de.fh.drohne.bodenstation.vision

import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfInt
import org.opencv.core.MatOfPoint
import org.opencv.core.Point
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc

data class ColorDetection(
    val classId: String,
    val classLabel: String,
    val centroid: Point2D,
    val bbox: IntArray,
    val area: Double,
    val contourPoints: List<Point2D>
)

data class DetectionResult(
    val detections: List<ColorDetection>,
    val combinedMask: Mat
) {
    fun release() {
        combinedMask.release()
    }
}

enum class PreviewMode {
    OVERLAY,
    MASK,
    RAW
}

/**
 * OpenCV HSV color target detector matching bodenstation/video_sandbox/object_mapping.py detect_color_targets().
 */
object ColorTargetDetector {

    fun detect(bgrImage: Mat, profile: ColorProfile): DetectionResult {
        val h = bgrImage.rows()
        val w = bgrImage.cols()
        require(h >= 16 && w >= 16 && bgrImage.channels() == 3) {
            "Ein ausreichend grosses BGR8-Bild wird benoetigt."
        }

        val blurred = Mat()
        val hsv = Mat()
        val combinedMask = Mat.zeros(h, w, CvType.CV_8UC1)
        val openKernel = Imgproc.getStructuringElement(Imgproc.MORPH_ELLIPSE, Size(3.0, 3.0))
        val closeKernel = Imgproc.getStructuringElement(Imgproc.MORPH_ELLIPSE, Size(5.0, 5.0))
        val detections = mutableListOf<ColorDetection>()

        try {
            Imgproc.GaussianBlur(bgrImage, blurred, Size(3.0, 3.0), 0.0)
            Imgproc.cvtColor(blurred, hsv, Imgproc.COLOR_BGR2HSV)

            for (item in profile.classes) {
                val mask = Mat.zeros(h, w, CvType.CV_8UC1)
                val part = Mat()
                val hierarchy = Mat()
                val contours = mutableListOf<MatOfPoint>()
                try {
                    for (r in item.hsvRanges) {
                        Core.inRange(
                            hsv,
                            Scalar(r.lowH.toDouble(), r.lowS.toDouble(), r.lowV.toDouble()),
                            Scalar(r.highH.toDouble(), r.highS.toDouble(), r.highV.toDouble()),
                            part
                        )
                        Core.bitwise_or(mask, part, mask)
                    }
                    Imgproc.morphologyEx(mask, mask, Imgproc.MORPH_OPEN, openKernel)
                    Imgproc.morphologyEx(mask, mask, Imgproc.MORPH_CLOSE, closeKernel)
                    Core.bitwise_or(combinedMask, mask, combinedMask)

                    val contourInput = mask.clone()
                    try {
                        Imgproc.findContours(
                            contourInput,
                            contours,
                            hierarchy,
                            Imgproc.RETR_EXTERNAL,
                            Imgproc.CHAIN_APPROX_SIMPLE
                        )
                    } finally {
                        contourInput.release()
                    }

                    for (contour in contours) {
                        val area = Imgproc.contourArea(contour)
                        val rect = Imgproc.boundingRect(contour)
                        if (area < item.minArea || area > item.maxArea) continue
                        if (minOf(rect.x, rect.y) < 2 || rect.x + rect.width > w - 2 || rect.y + rect.height > h - 2) {
                            continue
                        }
                        val aspect = maxOf(
                            rect.width.toDouble() / rect.height.coerceAtLeast(1),
                            rect.height.toDouble() / rect.width.coerceAtLeast(1)
                        )
                        if (aspect > item.maxAspect) continue

                        val hullIdx = MatOfInt()
                        val hullMat = MatOfPoint()
                        val solidity = try {
                            Imgproc.convexHull(contour, hullIdx)
                            val pts = contour.toArray()
                            val hullPts = hullIdx.toArray().map { pts[it] }.toTypedArray()
                            hullMat.fromArray(*hullPts)
                            val hullArea = Imgproc.contourArea(hullMat).coerceAtLeast(1e-9)
                            area / hullArea
                        } finally {
                            hullIdx.release()
                            hullMat.release()
                        }
                        if (solidity < item.minSolidity) continue

                        val moments = Imgproc.moments(contour)
                        if (moments.m00 <= 1e-9) continue
                        val cx = moments.m10 / moments.m00
                        val cy = moments.m01 / moments.m00
                        val contourPts = contour.toArray().map { Point2D(it.x, it.y) }
                        detections.add(
                            ColorDetection(
                                classId = item.id,
                                classLabel = item.label,
                                centroid = Point2D(cx, cy),
                                bbox = intArrayOf(rect.x, rect.y, rect.width, rect.height),
                                area = area,
                                contourPoints = contourPts
                            )
                        )
                    }
                } finally {
                    contours.forEach { it.release() }
                    hierarchy.release()
                    part.release()
                    mask.release()
                }
            }
        } finally {
            blurred.release()
            hsv.release()
            openKernel.release()
            closeKernel.release()
        }

        if (detections.size > 500) {
            combinedMask.release()
            throw IllegalStateException("Zu viele Farbkandidaten fuer einen kontrollierten Kartenlauf.")
        }
        detections.sortWith(compareBy({ it.classId }, { it.centroid.x }, { it.centroid.y }))
        return DetectionResult(detections = detections, combinedMask = combinedMask)
    }

    /**
     * Renders live preview in OVERLAY, MASK, or RAW mode (matches live_field_mapping.py).
     * Caller owns the returned BGR Mat and must release it.
     */
    fun renderPreview(bgrImage: Mat, detectionResult: DetectionResult, mode: PreviewMode): Mat {
        return when (mode) {
            PreviewMode.RAW -> bgrImage.clone()
            PreviewMode.MASK -> {
                val maskBgr = Mat()
                Imgproc.cvtColor(detectionResult.combinedMask, maskBgr, Imgproc.COLOR_GRAY2BGR)
                maskBgr
            }
            PreviewMode.OVERLAY -> {
                val out = bgrImage.clone()
                for (d in detectionResult.detections) {
                    val x = d.bbox[0]
                    val y = d.bbox[1]
                    val bw = d.bbox[2]
                    val bh = d.bbox[3]
                    val boxColor = if (d.classId == "blue_target") {
                        Scalar(225.0, 150.0, 30.0)
                    } else {
                        Scalar(30.0, 60.0, 230.0)
                    }
                    Imgproc.rectangle(
                        out,
                        Point(x.toDouble(), y.toDouble()),
                        Point((x + bw).toDouble(), (y + bh).toDouble()),
                        boxColor,
                        2
                    )
                    val labelPos = Point(x.toDouble(), maxOf(16, y - 7).toDouble())
                    Imgproc.putText(out, d.classLabel, labelPos, Imgproc.FONT_HERSHEY_SIMPLEX, 0.48, Scalar(0.0, 0.0, 0.0), 3, Imgproc.LINE_AA)
                    Imgproc.putText(out, d.classLabel, labelPos, Imgproc.FONT_HERSHEY_SIMPLEX, 0.48, Scalar(255.0, 200.0, 40.0), 1, Imgproc.LINE_AA)
                }
                out
            }
        }
    }
}
