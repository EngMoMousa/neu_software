package de.fh.drohne.bodenstation

import de.fh.drohne.bodenstation.vision.HomographyMath
import de.fh.drohne.bodenstation.vision.Point2D
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class HomographyMathTest {

    @Test
    fun invertAndMultiplyRecoverIdentity() {
        val t = HomographyMath.translation(45.5, -22.25)
        val inv = HomographyMath.invert(t)
        val prod = HomographyMath.multiply(t, inv)
        assertEquals(1.0, prod[0], 1e-9)
        assertEquals(0.0, prod[2], 1e-9)
        assertEquals(1.0, prod[4], 1e-9)
        assertEquals(0.0, prod[5], 1e-9)
        assertEquals(1.0, prod[8], 1e-9)
    }

    @Test
    fun pairNoveltyMatchesExpectedShift() {
        // Identity transform: zero new area, zero corner motion
        val idle = HomographyMath.pairNovelty(HomographyMath.identity(), 640, 480, 640, 480)
        assertEquals(0.0, idle.newFraction, 1e-6)
        assertEquals(0.0, idle.cornerMotionFraction, 1e-6)

        // Shift right by 320 px (half of 640): ~50% new area
        val shifted = HomographyMath.pairNovelty(HomographyMath.translation(320.0, 0.0), 640, 480, 640, 480)
        assertEquals(0.5, shifted.newFraction, 0.02)
        assertTrue(shifted.cornerMotionFraction > 0.35)
    }

    @Test
    fun relativePointUsesXRightYUp() {
        val rel = HomographyMath.relativePoint(Point2D(150.0, 80.0), Point2D(100.0, 100.0))
        assertEquals(50.0, rel.x, 1e-9)
        assertEquals(20.0, rel.y, 1e-9)
    }
}
