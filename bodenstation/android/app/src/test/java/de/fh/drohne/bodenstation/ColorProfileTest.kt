package de.fh.drohne.bodenstation

import de.fh.drohne.bodenstation.vision.ColorProfileParser
import org.junit.Assert.assertEquals
import org.junit.Test

class ColorProfileTest {

    @Test
    fun parsesFieldBlueAndMapColorsProfiles() {
        val blueJson = """
            {
              "schema_version": 1,
              "measurement_point": "color_contour_centroid",
              "description": "Live field blue",
              "classes": [
                {"id": "blue_target", "label": "Blaues Farbziel", "hsv_ranges": [[[95, 70, 40], [135, 255, 255]]], "min_area": 40, "max_area": 50000, "max_aspect": 3.0, "min_solidity": 0.55}
              ],
              "association": {"radius_px": 12.0, "ambiguity_margin_px": 3.0, "area_ratio": 2.5, "min_views": 2}
            }
        """.trimIndent()

        val parsed = ColorProfileParser.parseAndValidate(blueJson)
        assertEquals(1, parsed.classes.size)
        assertEquals("blue_target", parsed.classes[0].id)
        assertEquals(12.0, parsed.association.radiusPx, 1e-6)
        assertEquals(2, parsed.association.minViews)
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsOverlappingClasses() {
        val overlapping = """
            {
              "schema_version": 1,
              "measurement_point": "color_contour_centroid",
              "classes": [
                {"id": "blue_a", "label": "A", "hsv_ranges": [[[95, 70, 40], [135, 255, 255]]], "min_area": 40, "max_area": 5000, "max_aspect": 3.0, "min_solidity": 0.5},
                {"id": "blue_b", "label": "B", "hsv_ranges": [[[120, 80, 50], [140, 255, 255]]], "min_area": 40, "max_area": 5000, "max_aspect": 3.0, "min_solidity": 0.5}
              ],
              "association": {"radius_px": 12.0, "ambiguity_margin_px": 3.0, "area_ratio": 2.5, "min_views": 2}
            }
        """.trimIndent()
        ColorProfileParser.parseAndValidate(overlapping)
    }
}
