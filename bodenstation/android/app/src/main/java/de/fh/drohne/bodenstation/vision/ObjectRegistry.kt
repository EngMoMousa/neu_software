package de.fh.drohne.bodenstation.vision

import kotlin.math.hypot

data class MapObservation(
    val observationId: String,
    val imageId: Int,
    val sourceFrameIndex: Int,
    val classId: String,
    val classLabel: String,
    val workingPoint: Point2D,
    val workingBbox: IntArray,
    val anchorPoint: Point2D,
    val mapArea: Double,
    val workingArea: Double,
    val sourceTimeSeconds: Double,
    var objectId: String? = null,
    var association: String = "ambiguous"
)

data class MappedTarget(
    val objectId: String,
    val classId: String,
    val classLabel: String,
    val status: String,
    val anchorPoint: Point2D,
    val relativePoint: Point2D?,
    val canvasPoint: Point2D,
    val views: Int,
    val sampleIds: List<Int>,
    val observationIds: List<String>,
    val maxObservedScatterPx: Double,
    val mapAreaMedian: Double,
    val lastSeenSourceTime: Double,
    val semanticClassVerified: Boolean = false
)

/**
 * Pure Kotlin port of bodenstation/video_sandbox/object_mapping.py ObjectRegistry.
 * One observation per source image, conservative mutual unambiguous matching,
 * confirmed only after minViews distinct frames.
 */
class ObjectRegistry(private val config: AssociationConfig) {
    private val clusters = mutableListOf<MutableList<MapObservation>>()
    private val allObservations = mutableListOf<MapObservation>()
    private val processedImages = mutableSetOf<Int>()
    private val seenObservationIds = mutableSetOf<String>()
    private val seenSources = mutableSetOf<Int>()

    fun observations(): List<MapObservation> = allObservations.toList()

    private fun compatibleCost(obs: MapObservation, cluster: List<MapObservation>): Double? {
        if (obs.classId != cluster[0].classId) return null
        val medianX = HomographyMath.median(cluster.map { it.anchorPoint.x })
        val medianY = HomographyMath.median(cluster.map { it.anchorPoint.y })
        val dist = hypot(obs.anchorPoint.x - medianX, obs.anchorPoint.y - medianY)
        val anchorDist = hypot(
            obs.anchorPoint.x - cluster[0].anchorPoint.x,
            obs.anchorPoint.y - cluster[0].anchorPoint.y
        )
        val medianArea = HomographyMath.median(cluster.map { it.mapArea }).coerceAtLeast(1e-9)
        val ratio = obs.mapArea / medianArea
        return if (maxOf(dist, anchorDist) <= config.radiusPx &&
            ratio in (1.0 / config.areaRatio)..config.areaRatio
        ) {
            dist
        } else {
            null
        }
    }

    fun addFrame(imageId: Int, frameObservations: List<MapObservation>) {
        require(imageId >= 0 && imageId !in processedImages) {
            "Ein Quellbild darf nicht mehrfach zur Bestaetigung beitragen."
        }
        val ids = frameObservations.map { it.observationId }
        val sources = frameObservations.map { it.sourceFrameIndex }.toSet()
        require(
            ids.distinct().size == ids.size &&
                frameObservations.all { it.imageId == imageId } &&
                ids.none { it in seenObservationIds } &&
                sources.size <= 1 &&
                sources.all { it >= 0 && it !in seenSources }
        ) {
            "Beobachtungen gehoeren nicht eindeutig zum Quellbild."
        }
        for (obs in frameObservations) {
            require(
                obs.anchorPoint.x.isFinite() &&
                    obs.anchorPoint.y.isFinite() &&
                    obs.mapArea.isFinite() &&
                    obs.mapArea > 0.0
            ) {
                "Ungueltige Kartenbeobachtung."
            }
        }

        processedImages.add(imageId)
        seenObservationIds.addAll(ids)
        seenSources.addAll(sources)

        val sorted = frameObservations.sortedWith(
            compareBy<MapObservation>({ it.classId }, { it.anchorPoint.x }, { it.anchorPoint.y }, { it.observationId })
        )

        val edges = HashMap<Int, List<Pair<Double, Int>>>()
        for (i in sorted.indices) {
            val candidates = mutableListOf<Pair<Double, Int>>()
            for (j in clusters.indices) {
                val cost = compatibleCost(sorted[i], clusters[j])
                if (cost != null) {
                    candidates.add(cost to j)
                }
            }
            candidates.sortWith(compareBy({ it.first }, { it.second }))
            edges[i] = candidates
        }

        val updates = mutableListOf<Pair<Int, MapObservation>>()
        val created = mutableListOf<MapObservation>()

        for (i in sorted.indices) {
            val obs = sorted[i].copy(objectId = null, association = "ambiguous")
            val candidates = edges[i].orEmpty()
            if (candidates.isEmpty()) {
                created.add(obs)
            } else {
                val (cost, clusterIdx) = candidates[0]
                val rivals = edges.entries
                    .flatMap { (i2, list) -> list.filter { it.second == clusterIdx }.map { it.first to i2 } }
                    .sortedWith(compareBy({ it.first }, { it.second }))
                val unambiguous = candidates.size == 1 || (candidates[1].first - cost) > config.ambiguityMarginPx
                val mutual = rivals.isNotEmpty() &&
                    rivals[0].second == i &&
                    (rivals.size == 1 || (rivals[1].first - rivals[0].first) > config.ambiguityMarginPx)
                if (unambiguous && mutual) {
                    updates.add(clusterIdx to obs)
                }
            }
            allObservations.add(obs)
        }

        for ((j, obs) in updates) {
            obs.objectId = String.format("T%03d", j + 1)
            obs.association = "matched"
            clusters[j].add(obs)
        }
        for (obs in created) {
            clusters.add(mutableListOf(obs))
            obs.objectId = String.format("T%03d", clusters.size)
            obs.association = "new"
        }
    }

    fun objects(anchorToCanvas: DoubleArray, origin: Point2D?): List<MappedTarget> {
        return clusters.mapIndexed { index, cluster ->
            val medianX = HomographyMath.median(cluster.map { it.anchorPoint.x })
            val medianY = HomographyMath.median(cluster.map { it.anchorPoint.y })
            val centre = Point2D(medianX, medianY)
            val maxScatter = cluster.maxOf { hypot(it.anchorPoint.x - medianX, it.anchorPoint.y - medianY) }
            val objectId = String.format("T%03d", index + 1)
            val status = if (cluster.size >= config.minViews) "confirmed" else "tentative"
            MappedTarget(
                objectId = objectId,
                classId = cluster[0].classId,
                classLabel = cluster[0].classLabel,
                status = status,
                anchorPoint = centre,
                relativePoint = origin?.let { HomographyMath.relativePoint(centre, it) },
                canvasPoint = HomographyMath.projectPoint(anchorToCanvas, centre),
                views = cluster.size,
                sampleIds = cluster.map { it.imageId },
                observationIds = cluster.map { it.observationId },
                maxObservedScatterPx = maxScatter,
                mapAreaMedian = HomographyMath.median(cluster.map { it.mapArea }),
                lastSeenSourceTime = cluster.maxOf { it.sourceTimeSeconds },
                semanticClassVerified = false
            )
        }
    }
}
