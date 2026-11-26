package de.fh.drohne.bodenstation.webrtc

import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import org.webrtc.VideoFrame
import java.nio.ByteBuffer

/**
 * Converts WebRTC VideoFrame (I420) directly to OpenCV BGR Mat using native NEON/SIMD cvtColor.
 * Caller owns the returned Mat and must call release() when finished.
 */
object WebRtcFrameConverter {

    fun toBgrMat(frame: VideoFrame, maxWidth: Int = 640, maxHeight: Int = 480): Mat? {
        val i420 = frame.buffer.toI420() ?: return null
        val yuvMat = Mat()
        var bgrMat = Mat()
        try {
            val width = i420.width
            val height = i420.height
            val chromaWidth = (width + 1) / 2
            val chromaHeight = (height + 1) / 2
            val totalHeight = height + chromaHeight
            val yuvBytes = ByteArray(width * height + 2 * chromaWidth * chromaHeight)

            copyPlane(i420.dataY, i420.strideY, width, height, yuvBytes, 0)
            copyPlane(i420.dataU, i420.strideU, chromaWidth, chromaHeight, yuvBytes, width * height)
            copyPlane(
                i420.dataV,
                i420.strideV,
                chromaWidth,
                chromaHeight,
                yuvBytes,
                width * height + chromaWidth * chromaHeight
            )

            yuvMat.create(totalHeight, width, CvType.CV_8UC1)
            yuvMat.put(0, 0, yuvBytes)
            Imgproc.cvtColor(yuvMat, bgrMat, Imgproc.COLOR_YUV2BGR_I420)

            val rotation = ((frame.rotation % 360) + 360) % 360
            if (rotation != 0) {
                val rotated = Mat()
                when (rotation) {
                    90 -> Core.rotate(bgrMat, rotated, Core.ROTATE_90_CLOCKWISE)
                    180 -> Core.rotate(bgrMat, rotated, Core.ROTATE_180)
                    270 -> Core.rotate(bgrMat, rotated, Core.ROTATE_90_COUNTERCLOCKWISE)
                }
                bgrMat.release()
                bgrMat = rotated
            }

            if (maxWidth > 0 && maxHeight > 0 && (bgrMat.cols() > maxWidth || bgrMat.rows() > maxHeight)) {
                val scale = minOf(maxWidth.toDouble() / bgrMat.cols(), maxHeight.toDouble() / bgrMat.rows())
                val resized = Mat()
                val targetW = maxOf(16, (bgrMat.cols() * scale).toInt())
                val targetH = maxOf(16, (bgrMat.rows() * scale).toInt())
                Imgproc.resize(bgrMat, resized, Size(targetW.toDouble(), targetH.toDouble()), 0.0, 0.0, Imgproc.INTER_AREA)
                bgrMat.release()
                bgrMat = resized
            }
            return bgrMat
        } catch (e: Exception) {
            bgrMat.release()
            return null
        } finally {
            yuvMat.release()
            i420.release()
        }
    }

    private fun copyPlane(
        src: ByteBuffer,
        stride: Int,
        width: Int,
        height: Int,
        dst: ByteArray,
        dstOffset: Int
    ) {
        val dup = src.duplicate()
        var outPos = dstOffset
        for (row in 0 until height) {
            dup.position(row * stride)
            dup.get(dst, outPos, width)
            outPos += width
        }
    }
}
