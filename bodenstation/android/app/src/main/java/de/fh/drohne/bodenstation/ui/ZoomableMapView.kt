package de.fh.drohne.bodenstation.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.util.AttributeSet
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View

/**
 * Interactive tablet map canvas supporting pinch-to-zoom, pan, double-tap fit,
 * and accurate single-tap coordinate mapping back to mosaic pixel coordinates for setting origin (0,0).
 */
class ZoomableMapView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {

    private var bitmap: Bitmap? = null
    private val drawMatrix = Matrix()
    private val inverseMatrix = Matrix()
    private val paint = Paint(Paint.FILTER_BITMAP_FLAG)
    private var hasUserTransform = false
    private var lastBitmapW = 0
    private var lastBitmapH = 0

    var onMapPointTapped: ((x: Double, y: Double) -> Unit)? = null

    private val scaleDetector = ScaleGestureDetector(
        context,
        object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(detector: ScaleGestureDetector): Boolean {
                val factor = detector.scaleFactor.coerceIn(0.5f, 2.0f)
                drawMatrix.postScale(factor, factor, detector.focusX, detector.focusY)
                hasUserTransform = true
                invalidate()
                return true
            }
        }
    )

    private val gestureDetector = GestureDetector(
        context,
        object : GestureDetector.SimpleOnGestureListener() {
            override fun onDown(e: MotionEvent): Boolean = true

            override fun onScroll(
                e1: MotionEvent?,
                e2: MotionEvent,
                distanceX: Float,
                distanceY: Float
            ): Boolean {
                drawMatrix.postTranslate(-distanceX, -distanceY)
                hasUserTransform = true
                invalidate()
                return true
            }

            override fun onDoubleTap(e: MotionEvent): Boolean {
                fitToView()
                return true
            }

            override fun onSingleTapConfirmed(e: MotionEvent): Boolean {
                val bmp = bitmap ?: return false
                if (!drawMatrix.invert(inverseMatrix)) return false
                val pts = floatArrayOf(e.x, e.y)
                inverseMatrix.mapPoints(pts)
                val mx = pts[0].toDouble()
                val my = pts[1].toDouble()
                if (mx in 0.0..bmp.width.toDouble() && my in 0.0..bmp.height.toDouble()) {
                    onMapPointTapped?.invoke(mx, my)
                    return true
                }
                return false
            }
        }
    )

    fun setMapBitmap(newBitmap: Bitmap?) {
        val old = bitmap
        bitmap = newBitmap
        if (newBitmap == null) {
            hasUserTransform = false
            lastBitmapW = 0
            lastBitmapH = 0
        } else if (!hasUserTransform || newBitmap.width != lastBitmapW || newBitmap.height != lastBitmapH) {
            lastBitmapW = newBitmap.width
            lastBitmapH = newBitmap.height
            fitToView()
        }
        if (old != null && old !== newBitmap && !old.isRecycled) {
            old.recycle()
        }
        invalidate()
    }

    fun fitToView() {
        val bmp = bitmap ?: return
        if (width <= 0 || height <= 0) return
        val sx = width.toFloat() / bmp.width.toFloat()
        val sy = height.toFloat() / bmp.height.toFloat()
        val scale = minOf(sx, sy)
        val dx = (width - bmp.width * scale) * 0.5f
        val dy = (height - bmp.height * scale) * 0.5f
        drawMatrix.reset()
        drawMatrix.postScale(scale, scale)
        drawMatrix.postTranslate(dx, dy)
        hasUserTransform = false
        invalidate()
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        if (!hasUserTransform) {
            fitToView()
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val bmp = bitmap ?: return
        if (!bmp.isRecycled) {
            canvas.drawBitmap(bmp, drawMatrix, paint)
        }
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        val s = scaleDetector.onTouchEvent(event)
        val g = gestureDetector.onTouchEvent(event)
        return s || g || super.onTouchEvent(event)
    }
}
