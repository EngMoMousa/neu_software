package de.fh.drohne.bodenstation.ui

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.view.View
import android.view.WindowManager
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.recyclerview.widget.LinearLayoutManager
import com.google.android.material.tabs.TabLayout
import de.fh.drohne.bodenstation.R
import de.fh.drohne.bodenstation.archive.ArchiveStats
import de.fh.drohne.bodenstation.archive.FlightArchiveRecorder
import de.fh.drohne.bodenstation.databinding.ActivityMainBinding
import de.fh.drohne.bodenstation.service.GroundStationService
import de.fh.drohne.bodenstation.signaling.EmbeddedSignalingServer
import de.fh.drohne.bodenstation.signaling.NetworkInfoHelper
import de.fh.drohne.bodenstation.signaling.SignalingProtocol
import de.fh.drohne.bodenstation.vision.ColorProfile
import de.fh.drohne.bodenstation.vision.ColorProfileParser
import de.fh.drohne.bodenstation.vision.ColorTargetDetector
import de.fh.drohne.bodenstation.vision.FieldMapEngine
import de.fh.drohne.bodenstation.vision.FieldMapSnapshot
import de.fh.drohne.bodenstation.vision.FieldMapWorker
import de.fh.drohne.bodenstation.vision.HomographyMath
import de.fh.drohne.bodenstation.vision.Point2D
import de.fh.drohne.bodenstation.vision.PreviewMode
import de.fh.drohne.bodenstation.webrtc.DecodedFramePacket
import de.fh.drohne.bodenstation.webrtc.JetsonWebRtcReceiver
import de.fh.drohne.bodenstation.webrtc.ReceiverState
import de.fh.drohne.bodenstation.webrtc.WebRtcStatsSnapshot
import org.opencv.android.OpenCVLoader
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var targetAdapter: TargetAdapter
    private lateinit var archiveRecorder: FlightArchiveRecorder

    private val backgroundExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "ui-export").apply { isDaemon = true }
    }

    private var openCvReady = false
    private var profiles: List<Pair<String, ColorProfile>> = emptyList()
    private var activeProfile: ColorProfile? = null
    private var previewMode: PreviewMode = PreviewMode.OVERLAY

    private var embeddedServer: EmbeddedSignalingServer? = null
    private var receiver: JetsonWebRtcReceiver? = null
    private var mapWorker: FieldMapWorker? = null

    private var isReceiving = false
    private var isMapping = false
    private var pickingOrigin = false
    private var submapIndex = 1
    private var lastAutoArchiveMapMs = 0L
    private var lastLiveBitmap: Bitmap? = null
    private var lastSnapshot: FieldMapSnapshot? = null
    private var lastExportedDir: File? = null
    private var latestDetectionsInFrame = 0
    private var lastWebRtcStats: WebRtcStatsSnapshot? = null

    private val logLines = ArrayDeque<String>(160)
    private val timeFormat = SimpleDateFormat("HH:mm:ss", Locale.GERMANY)

    private val notificationPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { /* Service works regardless; notification shows if granted */ }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        requestNotificationPermissionIfNeeded()

        archiveRecorder = FlightArchiveRecorder(this) { stats ->
            runOnUiThread { updateArchiveUi(stats) }
        }

        openCvReady = try {
            OpenCVLoader.initLocal()
        } catch (t: Throwable) {
            appendLog("FEHLER beim Laden von OpenCV: ${t.javaClass.simpleName}: ${t.message}")
            false
        }
        if (openCvReady) {
            appendLog("OpenCV nativ geladen.")
        } else {
            appendLog("WARNUNG: OpenCV konnte nicht geladen werden (Live-Video laeuft ohne Farberkennung/Karte).")
            Toast.makeText(this, "OpenCV konnte nicht initialisiert werden.", Toast.LENGTH_LONG).show()
        }

        profiles = loadProfilesFromAssets()
        activeProfile = profiles.firstOrNull()?.second

        setupTabs()
        setupSpinners()
        setupTargetList()
        setupControls()
        refreshNetworkBanner()

        if (openCvReady && activeProfile != null) {
            try {
                initMapWorker(activeProfile!!)
            } catch (t: Throwable) {
                appendLog("Feldkarte-Worker Fehler: ${t.message}")
            }
        }
    }

    override fun onResume() {
        super.onResume()
        refreshNetworkBanner()
    }

    override fun onDestroy() {
        super.onDestroy()
        stopReceiving()
        if (::archiveRecorder.isInitialized) {
            archiveRecorder.stopAndFinalize()
        }
        mapWorker?.close()
        receiver?.release()
        backgroundExecutor.shutdownNow()
        lastLiveBitmap?.let { if (!it.isRecycled) it.recycle() }
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }

    private fun loadProfilesFromAssets(): List<Pair<String, ColorProfile>> {
        val entries = listOf(
            "Blaues Farbziel" to "profiles/field_blue.json",
            "Blau + Rot" to "profiles/map_colors.json"
        )
        val loaded = mutableListOf<Pair<String, ColorProfile>>()
        for ((title, assetPath) in entries) {
            try {
                val text = assets.open(assetPath).bufferedReader().use { it.readText() }
                loaded.add(title to ColorProfileParser.parseAndValidate(text))
            } catch (e: Exception) {
                appendLog("Profil $assetPath fehlerhaft: ${e.message}")
            }
        }
        return loaded
    }

    private fun initMapWorker(profile: ColorProfile) {
        mapWorker?.close()
        mapWorker = FieldMapWorker(
            initialProfile = profile,
            onSnapshot = { snap ->
                runOnUiThread { applyMapSnapshot(snap) }
                maybeAutoSaveMapToArchive(snap)
            },
            onExportComplete = { result ->
                runOnUiThread {
                    result.onSuccess { dir ->
                        lastExportedDir = dir
                        archiveRecorder.notifyMapSaved(dir)
                        Toast.makeText(this, "Karte gespeichert: ${dir.name}", Toast.LENGTH_SHORT).show()
                    }.onFailure { err ->
                        Toast.makeText(this, "Export fehlgeschlagen: ${err.message}", Toast.LENGTH_LONG).show()
                    }
                }
            },
            onLog = { msg -> appendLog(msg) }
        )
    }

    private fun setupTabs() {
        binding.tabLayout.addTab(binding.tabLayout.newTab().setText("Feldkarte"))
        binding.tabLayout.addTab(binding.tabLayout.newTab().setText("Objekte (0)"))
        binding.tabLayout.addTab(binding.tabLayout.newTab().setText("Protokoll"))
        binding.tabLayout.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab) {
                binding.paneFieldMap.visibility = if (tab.position == 0) View.VISIBLE else View.GONE
                binding.paneObjects.visibility = if (tab.position == 1) View.VISIBLE else View.GONE
                binding.paneLogs.visibility = if (tab.position == 2) View.VISIBLE else View.GONE
            }

            override fun onTabUnselected(tab: TabLayout.Tab) = Unit
            override fun onTabReselected(tab: TabLayout.Tab) = Unit
        })
    }

    private fun setupSpinners() {
        val previewLabels = listOf("Farbziel-Overlay", "Farbmaske", "Rohbild")
        binding.spPreviewMode.adapter = ArrayAdapter(
            this,
            android.R.layout.simple_spinner_dropdown_item,
            previewLabels
        )
        binding.spPreviewMode.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                previewMode = when (position) {
                    1 -> PreviewMode.MASK
                    2 -> PreviewMode.RAW
                    else -> PreviewMode.OVERLAY
                }
            }

            override fun onNothingSelected(parent: AdapterView<*>?) = Unit
        }

        val profileLabels = profiles.map { it.first }
        binding.spColorProfile.adapter = ArrayAdapter(
            this,
            android.R.layout.simple_spinner_dropdown_item,
            profileLabels
        )
        binding.spColorProfile.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                val chosen = profiles.getOrNull(position)?.second ?: return
                if (chosen !== activeProfile) {
                    activeProfile = chosen
                    appendLog("Farbprofil gewechselt: ${profiles[position].first}")
                    if (openCvReady) {
                        mapWorker?.reset(chosen)
                    }
                }
            }

            override fun onNothingSelected(parent: AdapterView<*>?) = Unit
        }
    }

    private fun setupTargetList() {
        targetAdapter = TargetAdapter { target ->
            val relText = target.relativePoint?.let {
                String.format(Locale.US, "relativ (%.1f, %.1f) px", it.x, it.y)
            } ?: "noch kein Ursprung (0,0) gesetzt"
            binding.tvTargetDetails.text = String.format(
                Locale.US,
                "%s (%s, %s) · %s · Anker (%.1f, %.1f) · Sichtungen: %d · Streuung: %.1f px · Flaeche: %.0f px²\nHinweis: Farbkandidat, noch keine verifizierte Eimerklasse oder GPS-Position.",
                target.objectId,
                target.classLabel,
                if (target.status == "confirmed") "bestaetigt" else "vorlaeufig",
                relText,
                target.anchorPoint.x,
                target.anchorPoint.y,
                target.views,
                target.maxObservedScatterPx,
                target.mapAreaMedian
            )
        }
        binding.rvTargets.layoutManager = LinearLayoutManager(this)
        binding.rvTargets.adapter = targetAdapter
    }

    private fun setupControls() {
        binding.cbEmbeddedServer.setOnCheckedChangeListener { _, isChecked ->
            if (isChecked) {
                binding.etSignalingUrl.setText("ws://127.0.0.1:8080")
            }
            binding.etSignalingUrl.isEnabled = !isChecked && !isReceiving
        }
        binding.etSignalingUrl.isEnabled = false

        binding.btnCopyJetsonCmd.setOnClickListener {
            val net = NetworkInfoHelper.discoverAddresses()
            val receiverId = binding.etReceiverId.text.toString().trim().ifBlank { "pcB-direct" }
            val cmd = "GROUND_IP=${net.preferredIp} RECEIVER_ID=$receiverId bash start_browser_stream.sh"
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("Jetson Startbefehl", cmd))
            Toast.makeText(this, "Kopiert: $cmd", Toast.LENGTH_LONG).show()
        }

        binding.btnConnectToggle.setOnClickListener {
            if (isReceiving) stopReceiving() else startReceiving()
        }

        binding.btnMappingToggle.setOnClickListener {
            if (!openCvReady) {
                Toast.makeText(this, "OpenCV ist nicht bereit.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            isMapping = !isMapping
            mapWorker?.enabled = isMapping
            binding.btnMappingToggle.text = if (isMapping) "Kartierung pausieren" else "Kartierung starten"
            binding.tvMapStatus.text = if (isMapping) {
                "Kartierung aktiv – wartet auf scharfe Bodenbilder …"
            } else {
                "Kartierung pausiert."
            }
            appendLog(if (isMapping) "Live-Feldkartierung gestartet." else "Live-Feldkartierung pausiert.")
        }

        binding.btnPickOrigin.setOnClickListener {
            if (lastSnapshot?.mapBitmap == null) {
                Toast.makeText(this, "Zuerst mindestens ein Kartenbild aufnehmen.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            pickingOrigin = !pickingOrigin
            binding.btnPickOrigin.text = if (pickingOrigin) "Karte antippen …" else "Ursprung (0,0)"
            if (pickingOrigin) {
                binding.tvOriginInfo.text = "Bitte Bodenpunkt innerhalb der ersten Aufnahme auf der Karte antippen."
            }
        }

        binding.mapView.onMapPointTapped = { canvasX, canvasY ->
            if (pickingOrigin) {
                val snap = lastSnapshot
                val inv = snap?.canvasToAnchor
                if (snap != null && inv != null) {
                    try {
                        val anchorPt = HomographyMath.projectPoint(inv, Point2D(canvasX, canvasY))
                        if (anchorPt.x in 0.0..<snap.anchorWidth.toDouble() &&
                            anchorPt.y in 0.0..<snap.anchorHeight.toDouble()
                        ) {
                            mapWorker?.setOrigin(anchorPt)
                            pickingOrigin = false
                            binding.btnPickOrigin.text = "Ursprung (0,0)"
                        } else {
                            Toast.makeText(
                                this,
                                "Punkt liegt ausserhalb der ersten Aufnahme. Bitte dort antippen.",
                                Toast.LENGTH_SHORT
                            ).show()
                        }
                    } catch (e: Exception) {
                        Toast.makeText(this, "Ursprung ungueltig: ${e.message}", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }

        binding.btnNewSubmap.setOnClickListener {
            val profile = activeProfile ?: return@setOnClickListener
            submapIndex++
            pickingOrigin = false
            binding.btnPickOrigin.text = "Ursprung (0,0)"
            mapWorker?.reset(profile)
            binding.mapView.setMapBitmap(null)
            binding.tvMapPlaceholder.visibility = View.VISIBLE
            binding.tvOriginInfo.text = "Neue Teilkarte #$submapIndex bereit. Ursprung noch nicht gesetzt."
        }

        binding.btnExportMap.setOnClickListener {
            if (lastSnapshot?.mapBitmap == null) {
                Toast.makeText(this, "Noch keine Karte zum Exportieren vorhanden.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val exportDir = if (archiveRecorder.currentStats().active) {
                archiveRecorder.nextMapExportDirectory(submapIndex)
            } else {
                val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
                val root = File(
                    getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS) ?: filesDir,
                    "erste_Flug/karten_export_$stamp"
                )
                root
            }
            mapWorker?.export(exportDir, silent = false)
        }

        binding.btnArchiveToggle.setOnClickListener {
            if (archiveRecorder.currentStats().active) {
                if (lastSnapshot?.mapBitmap != null) {
                    val finalMapDir = archiveRecorder.nextMapExportDirectory(submapIndex)
                    mapWorker?.export(finalMapDir, silent = true)
                    archiveRecorder.notifyMapSaved(finalMapDir)
                }
                val finalized = archiveRecorder.stopAndFinalize()
                lastExportedDir = finalized
                Toast.makeText(
                    this,
                    "Flugarchiv gesichert: ${finalized?.name ?: ""}",
                    Toast.LENGTH_LONG
                ).show()
            } else {
                val profileJson = activeProfile?.rawJson ?: "{}"
                val dir = archiveRecorder.startSession(profileJson)
                lastExportedDir = dir
                lastAutoArchiveMapMs = System.currentTimeMillis()
                Toast.makeText(this, "Flugarchiv aktiv: ${dir.name}", Toast.LENGTH_SHORT).show()
            }
        }

        binding.btnShareArchive.setOnClickListener {
            val targetDir = archiveRecorder.sessionDir ?: lastExportedDir
            if (targetDir == null || !targetDir.exists()) {
                Toast.makeText(this, "Noch kein Archiv oder Kartenexport vorhanden.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            Toast.makeText(this, "Erstelle ZIP-Paket …", Toast.LENGTH_SHORT).show()
            backgroundExecutor.execute {
                try {
                    val zipFile = archiveRecorder.zipDirectory(targetDir)
                    runOnUiThread { shareZipFile(zipFile) }
                } catch (e: Exception) {
                    runOnUiThread {
                        Toast.makeText(this, "ZIP-Erstellung fehlgeschlagen: ${e.message}", Toast.LENGTH_LONG).show()
                    }
                }
            }
        }
    }

    private fun refreshNetworkBanner() {
        val net = NetworkInfoHelper.discoverAddresses()
        val parts = mutableListOf<String>()
        if (net.tailscaleIp != null) parts.add("Tailscale: ${net.tailscaleIp}")
        if (net.wifiIp != null) parts.add("WLAN: ${net.wifiIp}")
        if (parts.isEmpty()) parts.add("Kein Netzwerk (Tailscale/WLAN aktivieren)")
        binding.tvTabletIp.text = "${parts.joinToString(" · ")}  |  Jetson: GROUND_IP=${net.preferredIp}"
    }

    private fun startReceiving() {
        val useLocal = binding.cbEmbeddedServer.isChecked
        val url = if (useLocal) "ws://127.0.0.1:8080" else binding.etSignalingUrl.text.toString().trim()
        val receiverId = binding.etReceiverId.text.toString().trim()
        val senderId = binding.etSenderId.text.toString().trim()

        if (!SignalingProtocol.isValidPeerId(receiverId) || !SignalingProtocol.isValidPeerId(senderId) || receiverId == senderId) {
            Toast.makeText(this, "Zwei unterschiedliche gueltige Geraete-IDs angeben.", Toast.LENGTH_LONG).show()
            return
        }
        if (!url.startsWith("ws://") && !url.startsWith("wss://")) {
            Toast.makeText(this, "Signaling-Adresse muss mit ws:// oder wss:// beginnen.", Toast.LENGTH_LONG).show()
            return
        }

        isReceiving = true
        setConnectionInputsEnabled(false)
        binding.btnConnectToggle.text = "Empfang stoppen"

        val net = NetworkInfoHelper.discoverAddresses()
        GroundStationService.start(this, "Signaling & WebRTC aktiv (${net.preferredIp}:8080)")

        if (useLocal) {
            startEmbeddedSignaling(receiverId) {
                connectWebRtcReceiver(url, receiverId, senderId)
            }
        } else {
            connectWebRtcReceiver(url, receiverId, senderId)
        }
    }

    private fun startEmbeddedSignaling(receiverId: String, onReady: () -> Unit) {
        stopEmbeddedSignaling()
        val aliases = if (receiverId == "pcB-direct") {
            mapOf("pcB-direct" to listOf("pcB"))
        } else if (receiverId == "pcB") {
            mapOf("pcB" to listOf("pcB-direct"))
        } else {
            emptyMap()
        }
        val server = EmbeddedSignalingServer(
            listenPort = 8080,
            receiverAliases = aliases,
            onLog = { msg -> appendLog("[Server] $msg") },
            onPeersChanged = { peers ->
                runOnUiThread {
                    if (peers.isNotEmpty()) {
                        binding.tvStatusDetail.text = "Signaling-Peers: ${peers.joinToString(", ")}"
                    }
                }
            },
            onListening = {
                runOnUiThread { onReady() }
            },
            onFailure = { err ->
                runOnUiThread {
                    appendLog("Lokaler Signaling-Server fehlgeschlagen: $err")
                    updateReceiverState(ReceiverState.ERROR, "Port 8080 Fehler: $err")
                }
            }
        )
        embeddedServer = server
        server.start()
    }

    private fun connectWebRtcReceiver(url: String, receiverId: String, senderId: String) {
        if (!isReceiving) return
        if (receiver == null) {
            receiver = JetsonWebRtcReceiver(
                context = this,
                onStateChanged = { state, message ->
                    runOnUiThread { updateReceiverState(state, message) }
                },
                onFrameDecoded = { packet -> handleDecodedFrame(packet) },
                onStats = { stats ->
                    lastWebRtcStats = stats
                    runOnUiThread { updateVideoStatsLine() }
                },
                onLog = { msg -> appendLog(msg) }
            )
        }
        receiver?.start(url, receiverId, senderId, targetFps = 20)
    }

    private fun stopReceiving() {
        isReceiving = false
        receiver?.stop()
        stopEmbeddedSignaling()
        GroundStationService.stop(this)
        runOnUiThread {
            setConnectionInputsEnabled(true)
            binding.btnConnectToggle.text = "Empfang starten"
            binding.tvVideoPlaceholder.visibility = View.VISIBLE
            updateReceiverState(ReceiverState.DISCONNECTED, "Empfang beendet.")
        }
    }

    private fun stopEmbeddedSignaling() {
        val s = embeddedServer
        embeddedServer = null
        if (s != null) {
            backgroundExecutor.execute {
                try {
                    s.stop(500)
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun setConnectionInputsEnabled(enabled: Boolean) {
        binding.cbEmbeddedServer.isEnabled = enabled
        binding.etSignalingUrl.isEnabled = enabled && !binding.cbEmbeddedServer.isChecked
        binding.etReceiverId.isEnabled = enabled
        binding.etSenderId.isEnabled = enabled
    }

    private fun handleDecodedFrame(packet: DecodedFramePacket) {
        val mat = packet.bgrMat
        try {
            // 1. Archive raw decoded frame BEFORE analysis overlays (matches ERSTER_FLUG.md)
            if (archiveRecorder.currentStats().active) {
                archiveRecorder.submitFrame(
                    mat,
                    packet.streamId,
                    packet.frameIndex,
                    packet.mediaTimeSeconds,
                    packet.receivedAtMs
                )
            }

            // 2. Submit to asynchronous field mapping worker (bounded 1 pending frame)
            if (isMapping && openCvReady) {
                mapWorker?.submit(mat, packet.streamId, packet.frameIndex, packet.mediaTimeSeconds)
            }

            // 3. Detect color targets & render preview bitmap
            val profile = activeProfile
            val displayBitmap: Bitmap = if (openCvReady && profile != null) {
                val detection = ColorTargetDetector.detect(mat, profile)
                latestDetectionsInFrame = detection.detections.size
                val rendered = ColorTargetDetector.renderPreview(mat, detection, previewMode)
                detection.release()
                try {
                    FieldMapEngine.matToBitmap(rendered)
                } finally {
                    rendered.release()
                }
            } else {
                FieldMapEngine.matToBitmap(mat)
            }

            runOnUiThread {
                val old = lastLiveBitmap
                lastLiveBitmap = displayBitmap
                binding.ivLiveVideo.setImageBitmap(displayBitmap)
                binding.tvVideoPlaceholder.visibility = View.GONE
                if (old != null && old !== displayBitmap && !old.isRecycled) {
                    old.recycle()
                }
            }
        } catch (e: Exception) {
            appendLog("Frame-Verarbeitung: ${e.message}")
        } finally {
            mat.release()
        }
    }

    private fun maybeAutoSaveMapToArchive(snap: FieldMapSnapshot) {
        if (!archiveRecorder.currentStats().active || snap.keyframes <= 0) return
        val now = System.currentTimeMillis()
        if (now - lastAutoArchiveMapMs >= 30_000L) {
            lastAutoArchiveMapMs = now
            val dir = archiveRecorder.nextMapExportDirectory(submapIndex)
            mapWorker?.export(dir, silent = true)
            archiveRecorder.notifyMapSaved(dir)
        }
    }

    private fun applyMapSnapshot(snap: FieldMapSnapshot) {
        lastSnapshot = snap
        binding.tvMapStatus.text = String.format(
            Locale.US,
            "%s · Schluesselbilder: %d · Pruefbilder: %d · %.0f ms",
            snap.message,
            snap.keyframes,
            snap.samples,
            snap.workMs
        )
        if (snap.mapBitmap != null) {
            binding.tvMapPlaceholder.visibility = View.GONE
            binding.mapView.setMapBitmap(snap.mapBitmap)
        } else {
            binding.tvMapPlaceholder.visibility = View.VISIBLE
            binding.mapView.setMapBitmap(null)
        }

        val origin = snap.originAnchor
        binding.tvOriginInfo.text = if (origin != null) {
            String.format(Locale.US, "Ursprung (0,0) gesetzt · Ankerpixel (%.1f, %.1f)", origin.x, origin.y)
        } else {
            "Ursprung noch nicht gesetzt. 'Ursprung (0,0)' druecken und Bodenpunkt antippen."
        }

        targetAdapter.submitList(snap.objects)
        binding.tabLayout.getTabAt(1)?.text = "Objekte (${snap.objects.size})"
    }

    private fun updateReceiverState(state: ReceiverState, detail: String) {
        binding.tvStatusDetail.text = detail
        when (state) {
            ReceiverState.DISCONNECTED -> {
                binding.tvStatusBadge.text = getString(R.string.status_disconnected)
                binding.tvStatusBadge.setBackgroundResource(R.drawable.bg_badge_neutral)
            }
            ReceiverState.CONNECTING -> {
                binding.tvStatusBadge.text = getString(R.string.status_connecting)
                binding.tvStatusBadge.setBackgroundResource(R.drawable.bg_badge_neutral)
            }
            ReceiverState.WAITING -> {
                binding.tvStatusBadge.text = getString(R.string.status_waiting)
                binding.tvStatusBadge.setBackgroundResource(R.drawable.bg_badge_neutral)
            }
            ReceiverState.LIVE -> {
                binding.tvStatusBadge.text = getString(R.string.status_live)
                binding.tvStatusBadge.setBackgroundResource(R.drawable.bg_badge_live)
            }
            ReceiverState.ERROR -> {
                binding.tvStatusBadge.text = getString(R.string.status_error)
                binding.tvStatusBadge.setBackgroundResource(R.drawable.bg_badge_error)
            }
        }
    }

    private fun updateVideoStatsLine() {
        val s = lastWebRtcStats ?: return
        binding.tvVideoStats.text = String.format(
            Locale.US,
            "%d × %d · %d Bilder · %.1f fps · %d kbit/s · Verlust %d · %d Farbziele im Bild",
            s.width,
            s.height,
            s.decodedFrames,
            s.fps,
            s.bitrateKbps,
            s.packetsLost,
            latestDetectionsInFrame
        )
    }

    private fun updateArchiveUi(stats: ArchiveStats) {
        binding.btnArchiveToggle.text = if (stats.active) "Flug beenden & sichern" else "Flugarchiv starten"
        binding.tvArchiveStatus.text = if (stats.active) {
            val errSuffix = if (stats.droppedFrames > 0 || stats.failedFrames > 0) {
                " · Ausfaelle: ${stats.droppedFrames + stats.failedFrames}"
            } else ""
            "Archiv AKTIV: ${stats.savedFrames}/${stats.offeredFrames} PNGs · Karten: ${stats.savedMaps}$errSuffix"
        } else if (stats.sessionDir != null) {
            "Archiv gesichert (${stats.savedFrames} PNGs)"
        } else {
            "Archiv: inaktiv"
        }
        binding.tvArchiveStatus.setTextColor(
            ContextCompat.getColor(
                this,
                when {
                    stats.droppedFrames > 0 || stats.failedFrames > 0 -> R.color.gs_danger
                    stats.active -> R.color.gs_accent
                    else -> R.color.gs_text_muted
                }
            )
        )
    }

    private fun shareZipFile(zipFile: File) {
        val uri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", zipFile)
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "application/zip"
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_SUBJECT, "UAV Bodenstation Export: ${zipFile.name}")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        startActivity(Intent.createChooser(intent, "Flugarchiv / Karte teilen"))
    }

    private fun appendLog(message: String) {
        val line = "${timeFormat.format(Date())}  $message"
        if (::archiveRecorder.isInitialized) {
            archiveRecorder.recordLog("UI_LOG", message)
        }
        runOnUiThread {
            if (!::binding.isInitialized) return@runOnUiThread
            if (logLines.size >= 150) logLines.removeFirst()
            logLines.addLast(line)
            binding.tvLogs.text = logLines.joinToString("\n")
            binding.svLogs.post { binding.svLogs.fullScroll(View.FOCUS_DOWN) }
        }
    }
}
