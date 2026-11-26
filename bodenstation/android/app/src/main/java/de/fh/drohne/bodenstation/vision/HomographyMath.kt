package de.fh.drohne.bodenstation.vision

import kotlin.math.abs
import kotlin.math.hypot

data class Point2D(val x: Double, val y: Double)

data class NoveltyMetrics(
    val newFraction: Double,
    val cornerMotionFraction: Double
)

/**
 * Pure Kotlin 3x3 homography & planar geometry math (JVM-testable without native OpenCV).
 * Matches stitching.py and video_keyframes.py pair_novelty() exactly.
 */
object HomographyMath {

    fun identity(): DoubleArray = doubleArrayOf(
        1.0, 0.0, 0.0,
        0.0, 1.0, 0.0,
        0.0, 0.0, 1.0
    )

    fun translation(tx: Double, ty: Double): DoubleArray = doubleArrayOf(
        1.0, 0.0, tx,
        0.0, 1.0, ty,
        0.0, 0.0, 1.0
    )

    fun multiply(a: DoubleArray, b: DoubleArray): DoubleArray {
        require(a.size == 9 && b.size == 9) { "3x3 Matrix erwartet." }
        val out = DoubleArray(9)
        for (r in 0 until 3) {
            for (c in 0 until 3) {
                out[r * 3 + c] =
                    a[r * 3 + 0] * b[0 * 3 + c] +
                    a[r * 3 + 1] * b[1 * 3 + c] +
                    a[r * 3 + 2] * b[2 * 3 + c]
            }
        }
        return out
    }

    fun determinant(m: DoubleArray): Double {
        require(m.size == 9)
        return m[0] * (m[4] * m[8] - m[5] * m[7]) -
            m[1] * (m[3] * m[8] - m[5] * m[6]) +
            m[2] * (m[3] * m[7] - m[4] * m[6])
    }

    fun invert(m: DoubleArray): DoubleArray {
        require(m.size == 9)
        val det = determinant(m)
        if (!det.isFinite() || abs(det) < 1e-12) {
            throw IllegalArgumentException("Matrix ist singulaer und nicht invertierbar.")
        }
        val inv = DoubleArray(9)
        inv[0] = (m[4] * m[8] - m[5] * m[7]) / det
        inv[1] = (m[2] * m[7] - m[1] * m[8]) / det
        inv[2] = (m[1] * m[5] - m[2] * m[4]) / det
        inv[3] = (m[5] * m[6] - m[3] * m[8]) / det
        inv[4] = (m[0] * m[8] - m[2] * m[6]) / det
        inv[5] = (m[2] * m[3] - m[0] * m[5]) / det
        inv[6] = (m[3] * m[7] - m[4] * m[6]) / det
        inv[7] = (m[1] * m[6] - m[0] * m[7]) / det
        inv[8] = (m[0] * m[4] - m[1] * m[3]) / det
        return inv
    }

    fun normalize(m: DoubleArray): DoubleArray {
        require(m.size == 9 && abs(m[8]) > 1e-12)
        return DoubleArray(9) { i -> m[i] / m[8] }
    }

    fun projectPoint(m: DoubleArray, p: Point2D): Point2D {
        require(m.size == 9)
        val w = m[6] * p.x + m[7] * p.y + m[8]
        if (!w.isFinite() || abs(w) < 1e-8) {
            throw IllegalArgumentException("Bildpunkt liegt am projektiven Horizont.")
        }
        val x = (m[0] * p.x + m[1] * p.y + m[2]) / w
        val y = (m[3] * p.x + m[4] * p.y + m[5]) / w
        if (!x.isFinite() || !y.isFinite()) {
            throw IllegalArgumentException("Transformation liefert keine endlichen Bildpunkte.")
        }
        return Point2D(x, y)
    }

    fun projectPoints(m: DoubleArray, points: List<Point2D>): List<Point2D> =
        points.map { projectPoint(m, it) }

    fun imageCorners(width: Int, height: Int): List<Point2D> = listOf(
        Point2D(0.0, 0.0),
        Point2D((width - 1).toDouble(), 0.0),
        Point2D((width - 1).toDouble(), (height - 1).toDouble()),
        Point2D(0.0, (height - 1).toDouble())
    )

    /**
     * Origin-relative field coordinates: x right, y up (matches field_mapping.py relative_points).
     */
    fun relativePoint(point: Point2D, origin: Point2D): Point2D =
        Point2D(point.x - origin.x, -(point.y - origin.y))

    fun polygonAreaSigned(points: List<Point2D>): Double {
        if (points.size < 3) return 0.0
        var sum = 0.0
        for (i in points.indices) {
            val a = points[i]
            val b = points[(i + 1) % points.size]
            sum += a.x * b.y - b.x * a.y
        }
        return sum * 0.5
    }

    fun polygonArea(points: List<Point2D>): Double = abs(polygonAreaSigned(points))

    fun isConvexAndPositive(points: List<Point2D>): Boolean {
        if (points.size < 3) return false
        if (polygonAreaSigned(points) <= 0.0) return false
        for (i in points.indices) {
            val a = points[i]
            val b = points[(i + 1) % points.size]
            val c = points[(i + 2) % points.size]
            val cross = (b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x)
            if (cross <= 0.0) return false
        }
        return true
    }

    fun projectedCorners(m: DoubleArray, width: Int, height: Int): List<Point2D> {
        if (m.size != 9 || m.any { !it.isFinite() } || abs(determinant(m)) < 1e-10) {
            throw IllegalArgumentException("Homographie ist ungueltig oder entartet.")
        }
        val corners = imageCorners(width, height)
        val denoms = corners.map { m[6] * it.x + m[7] * it.y + m[8] }
        if (!(denoms.all { it > 1e-8 } || denoms.all { it < -1e-8 })) {
            throw IllegalArgumentException("Projektiver Horizont schneidet das Bild.")
        }
        val projected = projectPoints(m, corners)
        if (!isConvexAndPositive(projected)) {
            throw IllegalArgumentException("Homographie klappt oder spiegelt das Bild.")
        }
        return projected
    }

    /**
     * Exact port of video_keyframes.py pair_novelty() using Sutherland-Hodgman float64 clipping.
     */
    fun pairNovelty(
        matrix: DoubleArray,
        sourceWidth: Int,
        sourceHeight: Int,
        targetWidth: Int,
        targetHeight: Int
    ): NoveltyMetrics {
        val projected = projectPoints(matrix, imageCorners(sourceWidth, sourceHeight))
        val target = imageCorners(targetWidth, targetHeight)

        var polygon = projected
        val planes = listOf(
            Triple(0, 0.0, 1.0),
            Triple(0, (targetWidth - 1).toDouble(), -1.0),
            Triple(1, 0.0, 1.0),
            Triple(1, (targetHeight - 1).toDouble(), -1.0)
        )
        for ((axis, bound, sign) in planes) {
            if (polygon.isEmpty()) break
            val clipped = mutableListOf<Point2D>()
            for (i in polygon.indices) {
                val a = polygon[i]
                val b = polygon[(i + 1) % polygon.size]
                val aVal = if (axis == 0) a.x else a.y
                val bVal = if (axis == 0) b.x else b.y
                val insideA = sign * (aVal - bound) >= 0.0
                val insideB = sign * (bVal - bound) >= 0.0
                if (insideA) clipped.add(a)
                if (insideA != insideB) {
                    val denom = bVal - aVal
                    if (abs(denom) > 1e-12) {
                        val t = (bound - aVal) / denom
                        clipped.add(Point2D(a.x + t * (b.x - a.x), a.y + t * (b.y - a.y)))
                    }
                }
            }
            polygon = clipped
        }

        val projArea = polygonArea(projected).coerceAtLeast(1e-9)
        val newFraction = (1.0 - polygonArea(polygon) / projArea).coerceIn(0.0, 1.0)
        val diagonal = hypot(targetHeight.toDouble(), targetWidth.toDouble()).coerceAtLeast(1.0)
        val distances = projected.zip(target).map { (p, t) -> hypot(p.x - t.x, p.y - t.y) }.sorted()
        val medianDist = if (distances.size % 2 == 1) {
            distances[distances.size / 2]
        } else {
            (distances[distances.size / 2 - 1] + distances[distances.size / 2]) * 0.5
        }
        return NoveltyMetrics(newFraction = newFraction, cornerMotionFraction = medianDist / diagonal)
    }

    fun median(values: List<Double>): Double {
        require(values.isNotEmpty())
        val sorted = values.sorted()
        val mid = sorted.size / 2
        return if (sorted.size % 2 == 1) sorted[mid] else (sorted[mid - 1] + sorted[mid]) * 0.5
    }

    fun percentile(values: List<Double>, p: Double): Double {
        require(values.isNotEmpty())
        val sorted = values.sorted()
        val idx = ((p / 100.0) * (sorted.size - 1)).coerceIn(0.0, (sorted.size - 1).toDouble())
        val lo = idx.toInt()
        val hi = (lo + 1).coerceAtMost(sorted.lastIndex)
        val frac = idx - lo
        return sorted[lo] * (1.0 - frac) + sorted[hi] * frac
    }

    fun toMatrixList(m: DoubleArray): List<List<Double>> = listOf(
        listOf(m[0], m[1], m[2]),
        listOf(m[3], m[4], m[5]),
        listOf(m[6], m[7], m[8])
    )
}
