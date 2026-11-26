package de.fh.drohne.bodenstation.archive

import android.content.Context
import android.os.Environment
import org.json.JSONArray
import org.json.JSONObject
import org.opencv.core.Mat
import org.opencv.imgcodecs.Imgcodecs
import java.io.BufferedOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.FileWriter
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

data class ArchiveStats(
    val active: Boolean,
    val sessionDir: File?,
    val offeredFrames: Int,
    val savedFrames: Int,
    val droppedFrames: Int,
    val failedFrames: Int,
    val queueSize: Int,
    val savedMaps: Int,
    val lastError: String?
)

/**
 * Flight archive recorder matching ERSTER_FLUG.md:
 * - Saves decoded frames as lossless PNGs under erste_Flug/<timestamp_id>/frames/
 * - Logs frames.csv with SHA-256 checksums, stream ID, RTP time & receive time
 * - Logs events in logs/live_analysis.jsonl
 * - Saves map snapshots in karten/teilkarte_XXX/stand_XXXX/
 * - Writes session.json with finalized & completeness flags
 * - Can bundle any session into a shareable ZIP file directly on the tablet
 */
class FlightArchiveRecorder(
    context: Context,
    private val onStatsChanged: (ArchiveStats) -> Unit = {}
) {
    private data class QueuedFrame(
        val mat: Mat,
        val streamId: String,
        val frameIndex: Int,
        val mediaTimeSeconds: Double,
        val receivedAtMs: Long
    )

    private val rootDir: File = File(
        context.getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS) ?: context.filesDir,
        "erste_Flug"
    )
    private val queue = ArrayBlockingQueue<QueuedFrame>(60)
    private val active = AtomicBoolean(false)
    private val offered = AtomicInteger(0)
    private val saved = AtomicInteger(0)
    private val dropped = AtomicInteger(0)
    private val failed = AtomicInteger(0)
    private val savedMapsCount = AtomicInteger(0)

    @Volatile
    var sessionDir: File? = null
        private set

    @Volatile
    private var lastError: String? = null

    private var framesDir: File? = null
    private var mapsDir: File? = null
    private var logsDir: File? = null
    private var framesCsv: File? = null
    private var logFile: File? = null
    private var notFinishedMarker: File? = null
    private var writerThread: Thread? = null
    private val savedMapPaths = mutableListOf<String>()
    private val logLock = Any()

    fun startSession(profileJson: String): File {
        stopAndFinalize()

        rootDir.mkdirs()
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val shortId = UUID.randomUUID().toString().replace("-", "").take(8)
        val dir = File(rootDir, "${stamp}_$shortId").apply { mkdirs() }

        val fDir = File(dir, "frames").apply { mkdirs() }
        val mDir = File(dir, "karten").apply { mkdirs() }
        val lDir = File(dir, "logs").apply { mkdirs() }
        val cDir = File(dir, "konfiguration").apply { mkdirs() }

        File(cDir, "field_profile.json").writeText(profileJson)
        File(dir, "LESEN.txt").writeText(
            "Android Bodenstation Flugarchiv\n" +
                "- frames/: Verlustfreie PNGs der dekodierten H.264-Frames\n" +
                "- frames.csv: Frameindex, Stream-ID, Medienzeit, Empfangszeit, Groesse, Pfad, SHA-256\n" +
                "- karten/: Exportierte Feldkarten-Staende\n" +
                "- logs/live_analysis.jsonl: Sitzungsprotokoll\n" +
                "- session.json: Zaehler und Abschlussstatus\n"
        )
        val marker = File(dir, "NICHT_ABGESCHLOSSEN.txt").apply {
            writeText("Sitzung laeuft oder wurde unerwartet beendet.\n")
        }
        val csv = File(dir, "frames.csv").apply {
            writeText("saved_index,stream_id,frame_index,media_time_seconds,received_at_ms,width,height,path,sha256\n")
        }

        sessionDir = dir
        framesDir = fDir
        mapsDir = mDir
        logsDir = lDir
        framesCsv = csv
        logFile = File(lDir, "live_analysis.jsonl")
        notFinishedMarker = marker
        savedMapPaths.clear()

        offered.set(0)
        saved.set(0)
        dropped.set(0)
        failed.set(0)
        savedMapsCount.set(0)
        lastError = null
        active.set(true)

        writeSessionJson(finalized = false)
        recordLog("ARCHIVE_START", "Flugarchiv gestartet: ${dir.name}")

        writerThread = Thread({ writerLoop() }, "flight-archive-writer").apply {
            isDaemon = true
            start()
        }
        emitStats()
        return dir
    }

    fun submitFrame(bgrMat: Mat, streamId: String, frameIndex: Int, mediaTimeSeconds: Double, receivedAtMs: Long) {
        if (!active.get()) return
        offered.incrementAndGet()
        val copy = bgrMat.clone()
        if (!queue.offer(QueuedFrame(copy, streamId, frameIndex, mediaTimeSeconds, receivedAtMs))) {
            copy.release()
            dropped.incrementAndGet()
            lastError = "Archiv-Warteschlange voll (Speicher zu langsam)."
        }
        if (offered.get() % 10 == 0) {
            emitStats()
        }
    }

    fun nextMapExportDirectory(submapIndex: Int): File {
        val base = mapsDir ?: File(rootDir, "exports").apply { mkdirs() }
        val submapDir = File(base, String.format(Locale.US, "teilkarte_%03d", submapIndex)).apply { mkdirs() }
        val nextStand = (submapDir.listFiles()?.count { it.isDirectory } ?: 0) + 1
        return File(submapDir, String.format(Locale.US, "stand_%04d", nextStand)).apply { mkdirs() }
    }

    fun notifyMapSaved(dir: File) {
        synchronized(savedMapPaths) {
            savedMapPaths.add(dir.relativeToOrSelf(sessionDir ?: rootDir).path)
        }
        savedMapsCount.incrementAndGet()
        recordLog("ARCHIVE_MAP_SAVED", "Kartenstand gesichert: ${dir.name}")
        emitStats()
    }

    fun recordLog(code: String, message: String, level: String = "INFO") {
        val target = logFile ?: return
        val entry = JSONObject()
            .put("timestamp_ms", System.currentTimeMillis())
            .put("level", level)
            .put("code", code)
            .put("message", message)
            .toString()
        synchronized(logLock) {
            try {
                FileWriter(target, true).use { it.append(entry).append('\n') }
            } catch (_: Exception) {
            }
        }
    }

    fun stopAndFinalize(): File? {
        val dir = sessionDir ?: return null
        if (!active.compareAndSet(true, false)) {
            return dir
        }
        try {
            writerThread?.join(10_000)
        } catch (_: InterruptedException) {
        }
        writerThread = null
        recordLog("ARCHIVE_FINALIZED", "Flugarchiv abgeschlossen (${saved.get()} Bilder gesichert).")
        writeSessionJson(finalized = true)
        notFinishedMarker?.delete()
        emitStats()
        return dir
    }

    fun zipDirectory(sourceDir: File): File {
        val zipFile = File(sourceDir.parentFile ?: rootDir, "${sourceDir.name}.zip")
        ZipOutputStream(BufferedOutputStream(FileOutputStream(zipFile))).use { zos ->
            sourceDir.walkTopDown()
                .filter { it.isFile }
                .forEach { file ->
                    val entryName = file.relativeTo(sourceDir).path
                    zos.putNextEntry(ZipEntry(entryName))
                    FileInputStream(file).use { fis -> fis.copyTo(zos) }
                    zos.closeEntry()
                }
        }
        return zipFile
    }

    fun currentStats(): ArchiveStats = ArchiveStats(
        active = active.get(),
        sessionDir = sessionDir,
        offeredFrames = offered.get(),
        savedFrames = saved.get(),
        droppedFrames = dropped.get(),
        failedFrames = failed.get(),
        queueSize = queue.size,
        savedMaps = savedMapsCount.get(),
        lastError = lastError
    )

    private fun writerLoop() {
        while (active.get() || queue.isNotEmpty()) {
            val item = try {
                queue.poll(250, TimeUnit.MILLISECONDS)
            } catch (_: InterruptedException) {
                break
            } ?: continue

            try {
                val fDir = framesDir ?: continue
                val freeBytes = fDir.usableSpace
                if (freeBytes < 256L * 1024L * 1024L) {
                    failed.incrementAndGet()
                    lastError = "Wenig freier Speicher (< 256 MiB)."
                    continue
                }
                val idx = saved.get() + 1
                val relPath = String.format(Locale.US, "frames/frame_%06d.png", idx)
                val outFile = File(sessionDir, relPath)
                val ok = Imgcodecs.imwrite(outFile.absolutePath, item.mat)
                if (!ok || !outFile.exists()) {
                    failed.incrementAndGet()
                    lastError = "PNG konnte nicht geschrieben werden."
                    continue
                }
                val sha = sha256File(outFile)
                framesCsv?.let { csv ->
                    FileWriter(csv, true).use {
                        it.append(
                            "$idx,${item.streamId},${item.frameIndex},${item.mediaTimeSeconds}," +
                                "${item.receivedAtMs},${item.mat.cols()},${item.mat.rows()},$relPath,$sha\n"
                        )
                    }
                }
                saved.incrementAndGet()
                if (saved.get() % 25 == 0) {
                    writeSessionJson(finalized = false)
                }
            } catch (e: Exception) {
                failed.incrementAndGet()
                lastError = e.message ?: e.javaClass.simpleName
            } finally {
                item.mat.release()
                emitStats()
            }
        }
    }

    private fun writeSessionJson(finalized: Boolean) {
        val dir = sessionDir ?: return
        val mapsArr = synchronized(savedMapPaths) { JSONArray(savedMapPaths) }
        val json = JSONObject()
            .put("finalized", finalized)
            .put("offered_frames", offered.get())
            .put("saved_frames", saved.get())
            .put("dropped", dropped.get())
            .put("failed", failed.get())
            .put(
                "all_decoded_frames_saved",
                finalized && dropped.get() == 0 && failed.get() == 0 && saved.get() == offered.get()
            )
            .put("maps", mapsArr)
            .put("last_error", lastError ?: JSONObject.NULL)
            .put("platform", "android")
        try {
            File(dir, "session.json").writeText(json.toString(2) + "\n")
        } catch (_: Exception) {
        }
    }

    private fun sha256File(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        FileInputStream(file).use { fis ->
            val buf = ByteArray(16384)
            while (true) {
                val read = fis.read(buf)
                if (read <= 0) break
                md.update(buf, 0, read)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    private fun emitStats() {
        onStatsChanged(currentStats())
    }
}
