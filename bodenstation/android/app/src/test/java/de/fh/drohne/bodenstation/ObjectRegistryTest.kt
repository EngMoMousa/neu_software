package de.fh.drohne.bodenstation

import de.fh.drohne.bodenstation.vision.AssociationConfig
import de.fh.drohne.bodenstation.vision.HomographyMath
import de.fh.drohne.bodenstation.vision.MapObservation
import de.fh.drohne.bodenstation.vision.ObjectRegistry
import de.fh.drohne.bodenstation.vision.Point2D
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Test

class ObjectRegistryTest {

    private fun obs(
        id: String,
        imageId: Int,
        frameIdx: Int,
        x: Double,
        y: Double,
        area: Double = 300.0,
        t: Double = 1.0
    ) = MapObservation(
        observationId = id,
        imageId = imageId,
        sourceFrameIndex = frameIdx,
        classId = "blue_target",
        classLabel = "Blaues Farbziel",
        workingPoint = Point2D(x, y),
        workingBbox = intArrayOf(x.toInt(), y.toInt(), 20, 20),
        anchorPoint = Point2D(x, y),
        mapArea = area,
        workingArea = area,
        sourceTimeSeconds = t
    )

    @Test
    fun confirmsTargetAfterTwoDistinctFramesAndComputesRelativeCoordinates() {
        val registry = ObjectRegistry(
            AssociationConfig(radiusPx = 12.0, ambiguityMarginPx = 3.0, areaRatio = 2.5, minViews = 2)
        )
        registry.addFrame(0, listOf(obs("F1-D0", 0, 1, 200.0, 150.0, t = 1.0)))
        var objects = registry.objects(HomographyMath.identity(), Point2D(100.0, 200.0))
        assertEquals(1, objects.size)
        assertEquals("tentative", objects[0].status)

        registry.addFrame(1, listOf(obs("F2-D0", 1, 2, 202.0, 148.0, t = 2.0)))
        objects = registry.objects(HomographyMath.identity(), Point2D(100.0, 200.0))
        assertEquals(1, objects.size)
        assertEquals("T001", objects[0].objectId)
        assertEquals("confirmed", objects[0].status)
        assertEquals(2, objects[0].views)
        assertNotNull(objects[0].relativePoint)
        // x right: 201 - 100 = +101; y up: -(149 - 200) = +51
        assertEquals(101.0, objects[0].relativePoint!!.x, 1e-6)
        assertEquals(51.0, objects[0].relativePoint!!.y, 1e-6)
    }

    @Test
    fun tracksMultipleDistinctTargetsSeparately() {
        val registry = ObjectRegistry(
            AssociationConfig(radiusPx = 12.0, ambiguityMarginPx = 3.0, areaRatio = 2.5, minViews = 2)
        )
        registry.addFrame(
            0,
            listOf(
                obs("F1-D0", 0, 1, 100.0, 100.0, t = 1.0),
                obs("F1-D1", 0, 1, 300.0, 250.0, t = 1.0)
            )
        )
        registry.addFrame(
            1,
            listOf(
                obs("F2-D0", 1, 2, 101.0, 99.0, t = 2.0),
                obs("F2-D1", 1, 2, 299.0, 252.0, t = 2.0)
            )
        )
        val objects = registry.objects(HomographyMath.identity(), null)
        assertEquals(2, objects.size)
        assertEquals("confirmed", objects[0].status)
        assertEquals("confirmed", objects[1].status)
    }
}
