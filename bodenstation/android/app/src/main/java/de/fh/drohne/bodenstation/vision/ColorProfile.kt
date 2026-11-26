package de.fh.drohne.bodenstation.vision

import org.json.JSONObject

data class HsvRange(
    val lowH: Int,
    val lowS: Int,
    val lowV: Int,
    val highH: Int,
    val highS: Int,
    val highV: Int
)

data class ColorClassConfig(
    val id: String,
    val label: String,
    val hsvRanges: List<HsvRange>,
    val minArea: Double,
    val maxArea: Double,
    val maxAspect: Double,
    val minSolidity: Double
)

data class AssociationConfig(
    val radiusPx: Double,
    val ambiguityMarginPx: Double,
    val areaRatio: Double,
    val minViews: Int
)

data class ColorProfile(
    val schemaVersion: Int,
    val measurementPoint: String,
    val description: String,
    val classes: List<ColorClassConfig>,
    val association: AssociationConfig,
    val rawJson: String
)

/**
 * Parser & validator matching bodenstation/video_sandbox/object_mapping.py validate_profile().
 */
object ColorProfileParser {
    private val classIdRegex = Regex("^[a-z][a-z0-9_]{0,39}$")

    fun parseAndValidate(jsonText: String): ColorProfile {
        val root = JSONObject(jsonText)
        val schemaVersion = root.optInt("schema_version", -1)
        if (schemaVersion != 1) {
            throw IllegalArgumentException("Unbekanntes Farbziel-Profil (schema_version=$schemaVersion).")
        }
        val measurementPoint = root.optString("measurement_point", "")
        if (measurementPoint != "color_contour_centroid") {
            throw IllegalArgumentException("Dieses Verfahren verwendet den Farbflaechen-Schwerpunkt.")
        }
        val description = root.optString("description", "")
        val classesJson = root.optJSONArray("classes")
            ?: throw IllegalArgumentException("Ein bis acht Farbklassen erforderlich.")
        if (classesJson.length() !in 1..8) {
            throw IllegalArgumentException("Ein bis acht Farbklassen erforderlich.")
        }

        val seenIds = mutableSetOf<String>()
        val allIntervals = mutableListOf<Pair<String, HsvRange>>()
        val classes = mutableListOf<ColorClassConfig>()

        for (i in 0 until classesJson.length()) {
            val item = classesJson.getJSONObject(i)
            val id = item.optString("id", "")
            if (!classIdRegex.matches(id) || !seenIds.add(id)) {
                throw IllegalArgumentException("Farbklassen brauchen eindeutige IDs: $id")
            }
            val label = item.optString("label", "")
            if (label.isBlank() || label.length > 80) {
                throw IllegalArgumentException("Klassenbezeichnung fehlt.")
            }
            val rangesJson = item.optJSONArray("hsv_ranges")
                ?: throw IllegalArgumentException("HSV-Bereiche fehlen.")
            if (rangesJson.length() !in 1..4) {
                throw IllegalArgumentException("HSV-Bereiche fehlen.")
            }

            val hsvRanges = mutableListOf<HsvRange>()
            for (r in 0 until rangesJson.length()) {
                val pair = rangesJson.getJSONArray(r)
                if (pair.length() != 2) {
                    throw IllegalArgumentException("HSV-Bereich braucht Unter- und Obergrenze.")
                }
                val low = pair.getJSONArray(0)
                val high = pair.getJSONArray(1)
                if (low.length() != 3 || high.length() != 3) {
                    throw IllegalArgumentException("HSV-Bereich braucht jeweils 3 Kanaele.")
                }
                val lo = IntArray(3) { c -> low.getInt(c) }
                val hi = IntArray(3) { c -> high.getInt(c) }
                val maxBounds = intArrayOf(179, 255, 255)
                for (c in 0 until 3) {
                    if (lo[c] !in 0..maxBounds[c] || hi[c] !in 0..maxBounds[c] || lo[c] > hi[c]) {
                        throw IllegalArgumentException("Ungueltige HSV-Grenzen in Klasse $id.")
                    }
                }
                val range = HsvRange(lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])
                for ((otherId, other) in allIntervals) {
                    if (otherId != id && overlaps(range, other)) {
                        throw IllegalArgumentException("HSV-Bereiche unterschiedlicher Klassen ueberlappen.")
                    }
                }
                allIntervals.add(id to range)
                hsvRanges.add(range)
            }

            val minArea = item.getDouble("min_area")
            val maxArea = item.getDouble("max_area")
            val maxAspect = item.getDouble("max_aspect")
            val minSolidity = item.getDouble("min_solidity")
            require(minArea in 1.0..10_000_000.0 && maxArea in minArea..10_000_000.0) {
                "Ungueltige Flaechengrenzen in Klasse $id."
            }
            require(maxAspect in 1.0..20.0 && minSolidity in 0.0..1.0) {
                "Ungueltige Formparameter in Klasse $id."
            }
            classes.add(ColorClassConfig(id, label, hsvRanges, minArea, maxArea, maxAspect, minSolidity))
        }

        val assocObj = root.optJSONObject("association")
            ?: throw IllegalArgumentException("Zuordnungsparameter fehlen.")
        val radius = assocObj.getDouble("radius_px")
        val margin = assocObj.getDouble("ambiguity_margin_px")
        val areaRatio = assocObj.getDouble("area_ratio")
        val minViews = assocObj.getInt("min_views")
        require(radius in 0.1..1000.0) { "Ungueltiger Zuordnungsradius." }
        require(margin in 0.0..radius) { "Ungueltiger Mehrdeutigkeitsabstand." }
        require(areaRatio in 1.0..100.0) { "Ungueltiges Flaechenverhaeltnis." }
        require(minViews in 2..30) { "Bestaetigung erfordert mindestens zwei unterschiedliche Bilder." }

        return ColorProfile(
            schemaVersion = schemaVersion,
            measurementPoint = measurementPoint,
            description = description,
            classes = classes,
            association = AssociationConfig(radius, margin, areaRatio, minViews),
            rawJson = jsonText
        )
    }

    private fun overlaps(a: HsvRange, b: HsvRange): Boolean =
        maxOf(a.lowH, b.lowH) <= minOf(a.highH, b.highH) &&
            maxOf(a.lowS, b.lowS) <= minOf(a.highS, b.highS) &&
            maxOf(a.lowV, b.lowV) <= minOf(a.highV, b.highV)
}
