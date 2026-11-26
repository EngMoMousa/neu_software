package de.fh.drohne.bodenstation.webrtc

import android.content.Context
import de.fh.drohne.bodenstation.signaling.SignalingClient
import de.fh.drohne.bodenstation.signaling.SignalingMessage
import de.fh.drohne.bodenstation.signaling.SignalingProtocol
import org.opencv.core.Mat
import org.webrtc.DataChannel
import org.webrtc.DefaultVideoDecoderFactory
import org.webrtc.DefaultVideoEncoderFactory
import org.webrtc.EglBase
import org.webrtc.IceCandidate
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.RtpReceiver
import org.webrtc.RtpTransceiver
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import org.webrtc.VideoFrame
import org.webrtc.VideoSink
import org.webrtc.VideoTrack
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

data class DecodedFramePacket(
    val bgrMat: Mat,
    val streamId: String,
    val frameIndex: Int,
    val mediaTimeSeconds: Double,
    val receivedAtMs: Long,
    val originalWidth: Int,
    val originalHeight: Int
)

data class WebRtcStatsSnapshot(
    val connectionState: String,
    val iceState: String,
    val width: Int,
    val height: Int,
    val decodedFrames: Long,
    val packetsReceived: Long,
    val packetsLost: Long,
    val bitrateKbps: Int,
    val fps: Double
)

enum class ReceiverState {
    DISCONNECTED,
    CONNECTING,
    WAITING,
    LIVE,
    ERROR
}

/**
 * Direct WebRTC H.264 receiver for the Jetson GStreamer sender.
 * Uses libwebrtc hardware/software H.264 decoding and delivers OpenCV BGR frames at a bounded rate.
 */
class JetsonWebRtcReceiver(
    context: Context,
    private val onStateChanged: (ReceiverState, String) -> Unit,
    private val onFrameDecoded: (DecodedFramePacket) -> Unit,
    private val onStats: (WebRtcStatsSnapshot) -> Unit,
    private val onLog: (String) -> Unit
) {
    private val appContext = context.applicationContext
    private val eglBase: EglBase = EglBase.create()
    private val factory: PeerConnectionFactory
    private val executor: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor { r ->
        Thread(r, "webrtc-receiver").apply { isDaemon = true }
    }

    private var signalingClient: SignalingClient? = null
    private var peerConnection: PeerConnection? = null
    private var activeVideoTrack: VideoTrack? = null
    private val pendingRemoteIce = mutableListOf<IceCandidate>()
    private var remoteDescriptionSet = false
    private var senderId = "pcA"
    private var targetFps = 20

    private val running = AtomicBoolean(false)
    private val streamIdRef = java.util.concurrent.atomic.AtomicReference("webrtc-none")
    private val frameCounter = AtomicInteger(0)
    private val decodedTotal = AtomicLong(0)
    private val lastFrameTimeMs = AtomicLong(0)
    private val streamStartNs = AtomicLong(0)
    private val lastVideoWidth = AtomicInteger(0)
    private val lastVideoHeight = AtomicInteger(0)
    private val processingBusy = AtomicBoolean(false)

    @Volatile
    private var lastConnectionState: String = "new"

    @Volatile
    private var lastIceState: String = "new"

    private var prevBytesReceived: Long = 0L
    private var prevStatsTimeMs: Long = 0L
    private var prevDecodedForFps: Long = 0L

    init {
        ensureFactoryInitialized(appContext)
        factory = PeerConnectionFactory.builder()
            .setVideoDecoderFactory(DefaultVideoDecoderFactory(eglBase.eglBaseContext))
            .setVideoEncoderFactory(DefaultVideoEncoderFactory(eglBase.eglBaseContext, true, true))
            .createPeerConnectionFactory()

        executor.scheduleAtFixedRate({ pollStats() }, 1, 1, TimeUnit.SECONDS)
    }

    private val frameSink = VideoSink { videoFrame: VideoFrame ->
        if (!running.get()) return@VideoSink
        val nowMs = System.currentTimeMillis()
        val count = decodedTotal.incrementAndGet()
        lastVideoWidth.set(videoFrame.rotatedWidth)
        lastVideoHeight.set(videoFrame.rotatedHeight)

        if (count == 1L) {
            onStateChanged(ReceiverState.LIVE, "Livebild vom Jetson aktiv.")
            onLog("Erstes H.264-Videobild dekodiert: ${videoFrame.rotatedWidth}x${videoFrame.rotatedHeight}")
        }

        val minIntervalMs = (1000L / targetFps.coerceIn(1, 30))
        if (nowMs - lastFrameTimeMs.get() < minIntervalMs) {
            return@VideoSink
        }
        if (!processingBusy.compareAndSet(false, true)) {
            return@VideoSink
        }
        lastFrameTimeMs.set(nowMs)

        try {
            val mat = WebRtcFrameConverter.toBgrMat(videoFrame, maxWidth = 640, maxHeight = 480)
            if (mat != null) {
                val frameIdx = frameCounter.getAndIncrement()
                val startNs = streamStartNs.get().let { if (it == 0L) videoFrame.timestampNs else it }
                streamStartNs.compareAndSet(0L, startNs)
                val mediaSec = ((videoFrame.timestampNs - startNs).coerceAtLeast(0L) / 1_000_000_000.0)
                    .let { if (frameIdx == 0) it else maxOf(it, frameIdx * 0.001) }

                onFrameDecoded(
                    DecodedFramePacket(
                        bgrMat = mat,
                        streamId = streamIdRef.get(),
                        frameIndex = frameIdx,
                        mediaTimeSeconds = mediaSec,
                        receivedAtMs = nowMs,
                        originalWidth = videoFrame.rotatedWidth,
                        originalHeight = videoFrame.rotatedHeight
                    )
                )
            }
        } catch (e: Exception) {
            onLog("Frame-Verarbeitung: ${e.message}")
        } finally {
            processingBusy.set(false)
        }
    }

    fun start(signalingUrl: String, receiverId: String, senderId: String, targetFps: Int = 20) {
        stop()
        this.senderId = senderId
        this.targetFps = targetFps.coerceIn(1, 30)
        running.set(true)
        onStateChanged(ReceiverState.CONNECTING, "Verbinde mit Signaling-Server …")

        val client = SignalingClient(
            url = signalingUrl,
            receiverId = receiverId,
            onConnected = {
                onStateChanged(ReceiverState.WAITING, "Bereit ($receiverId). Warte auf Jetson-Sender ($senderId) …")
            },
            onMessageReceived = { msg ->
                executor.execute { handleSignalingMessage(msg) }
            },
            onDisconnected = { reason ->
                if (running.get()) {
                    onStateChanged(ReceiverState.ERROR, reason)
                }
            },
            onLog = onLog
        )
        signalingClient = client
        client.start()
    }

    fun stop() {
        running.set(false)
        signalingClient?.stop()
        signalingClient = null
        executor.execute { closePeer() }
        onStateChanged(ReceiverState.DISCONNECTED, "Empfang getrennt.")
    }

    fun release() {
        stop()
        executor.execute {
            closePeer()
            try {
                factory.dispose()
            } catch (_: Exception) {
            }
            try {
                eglBase.release()
            } catch (_: Exception) {
            }
        }
        executor.shutdown()
    }

    private fun handleSignalingMessage(msg: SignalingMessage) {
        if (!running.get()) return
        when (msg) {
            is SignalingMessage.Offer -> handleOffer(msg.sdp)
            is SignalingMessage.Ice -> handleRemoteIce(msg)
            is SignalingMessage.Error -> {
                onLog("Signaling-Fehler: ${msg.error}")
                onStateChanged(ReceiverState.ERROR, "Signaling-Fehler: ${msg.error}")
            }
            else -> Unit
        }
    }

    private fun handleOffer(sdp: String) {
        onLog("Jetson-Offer empfangen (H.264=${SdpCompat.containsH264(sdp)}). Handle WebRTC-Verbindung aus …")
        onStateChanged(ReceiverState.CONNECTING, "Jetson gefunden – WebRTC-Handshake laeuft …")

        val earlyCandidates = pendingRemoteIce.toList()
        closePeer()
        pendingRemoteIce.clear()
        remoteDescriptionSet = false
        streamIdRef.set("webrtc-${UUID.randomUUID().toString().replace("-", "").take(12)}")
        frameCounter.set(0)
        decodedTotal.set(0)
        streamStartNs.set(0)
        prevBytesReceived = 0L
        prevStatsTimeMs = 0L
        prevDecodedForFps = 0L

        val iceServers = listOf(
            PeerConnection.IceServer.builder("stun:stun.l.google.com:19302").createIceServer()
        )
        val config = PeerConnection.RTCConfiguration(iceServers).apply {
            sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
            continualGatheringPolicy = PeerConnection.ContinualGatheringPolicy.GATHER_CONTINUALLY
        }

        val pc = factory.createPeerConnection(config, object : PeerConnection.Observer {
            override fun onSignalingChange(newState: PeerConnection.SignalingState) {
                onLog("WebRTC Signaling-Status: $newState")
            }

            override fun onIceConnectionChange(newState: PeerConnection.IceConnectionState) {
                lastIceState = newState.name.lowercase()
                onLog("WebRTC ICE-Status: $newState")
                if (newState == PeerConnection.IceConnectionState.FAILED) {
                    onStateChanged(ReceiverState.ERROR, "ICE fehlgeschlagen. Tailscale/WLAN pruefen und Sender neu starten.")
                } else if (newState == PeerConnection.IceConnectionState.DISCONNECTED) {
                    onStateChanged(ReceiverState.WAITING, "ICE getrennt – warte auf Wiederverbindung oder neuen Sender …")
                }
            }

            override fun onConnectionChange(newState: PeerConnection.PeerConnectionState) {
                lastConnectionState = newState.name.lowercase()
                onLog("WebRTC Peer-Status: $newState")
                if (newState == PeerConnection.PeerConnectionState.FAILED) {
                    onStateChanged(ReceiverState.ERROR, "WebRTC-Verbindung fehlgeschlagen.")
                }
            }

            override fun onIceConnectionReceivingChange(receiving: Boolean) = Unit
            override fun onIceGatheringChange(newState: PeerConnection.IceGatheringState) = Unit

            override fun onIceCandidate(candidate: IceCandidate) {
                signalingClient?.send(
                    SignalingProtocol.encodeIce(
                        to = senderId,
                        candidate = candidate.sdp,
                        sdpMLineIndex = candidate.sdpMLineIndex
                    )
                )
            }

            override fun onIceCandidatesRemoved(candidates: Array<out IceCandidate>) = Unit

            override fun onAddStream(stream: MediaStream) {
                val track = stream.videoTracks.firstOrNull() ?: return
                executor.execute { attachVideoTrack(track) }
            }

            override fun onRemoveStream(stream: MediaStream) = Unit
            override fun onDataChannel(dataChannel: DataChannel) = Unit
            override fun onRenegotiationNeeded() = Unit

            override fun onAddTrack(receiver: RtpReceiver, mediaStreams: Array<out MediaStream>) {
                val track = receiver.track() as? VideoTrack ?: return
                executor.execute { attachVideoTrack(track) }
            }

            override fun onTrack(transceiver: RtpTransceiver) {
                val track = transceiver.receiver?.track() as? VideoTrack ?: return
                executor.execute { attachVideoTrack(track) }
            }
        })

        if (pc == null) {
            onStateChanged(ReceiverState.ERROR, "PeerConnection konnte nicht erstellt werden.")
            return
        }
        peerConnection = pc

        val offer = SessionDescription(SessionDescription.Type.OFFER, sdp)
        pc.setRemoteDescription(SimpleSdpObserver(
            onSuccess = {
                executor.execute {
                    if (peerConnection !== pc) return@execute
                    remoteDescriptionSet = true
                    for (c in earlyCandidates) {
                        pc.addIceCandidate(c)
                    }
                    createAndSendAnswer(pc)
                }
            },
            onError = { err ->
                onLog("setRemoteDescription fehlgeschlagen: $err")
                onStateChanged(ReceiverState.ERROR, "Offer abgelehnt: $err")
            }
        ), offer)
    }

    private fun createAndSendAnswer(pc: PeerConnection) {
        val constraints = MediaConstraints().apply {
            mandatory.add(MediaConstraints.KeyValuePair("OfferToReceiveVideo", "true"))
            mandatory.add(MediaConstraints.KeyValuePair("OfferToReceiveAudio", "false"))
        }
        pc.createAnswer(SimpleSdpObserver(
            onCreate = { answer ->
                executor.execute {
                    if (peerConnection !== pc) return@execute
                    pc.setLocalDescription(SimpleSdpObserver(
                        onSuccess = {
                            executor.execute {
                                if (peerConnection !== pc) return@execute
                                val localSdp = pc.localDescription?.description ?: answer.description
                                val split = SdpCompat.splitAnswerIce(localSdp)
                                signalingClient?.send(SignalingProtocol.encodeAnswer(senderId, split.sdp))
                                for (c in split.candidates) {
                                    signalingClient?.send(
                                        SignalingProtocol.encodeIce(senderId, c.candidate, c.sdpMLineIndex)
                                    )
                                }
                                onLog("WebRTC-Answer an $senderId gesendet (+${split.candidates.size} separate ICE-Kandidaten).")
                            }
                        },
                        onError = { err ->
                            onLog("setLocalDescription fehlgeschlagen: $err")
                            onStateChanged(ReceiverState.ERROR, "Answer lokal fehlgeschlagen: $err")
                        }
                    ), answer)
                }
            },
            onError = { err ->
                onLog("createAnswer fehlgeschlagen: $err")
                onStateChanged(ReceiverState.ERROR, "Answer-Erstellung fehlgeschlagen: $err")
            }
        ), constraints)
    }

    private fun handleRemoteIce(msg: SignalingMessage.Ice) {
        if (msg.candidate.isBlank()) return
        val ice = IceCandidate(msg.sdpMid ?: "", msg.sdpMLineIndex, msg.candidate)
        val pc = peerConnection
        if (pc != null && remoteDescriptionSet) {
            pc.addIceCandidate(ice)
        } else if (pendingRemoteIce.size < 128) {
            pendingRemoteIce.add(ice)
        }
    }

    private fun attachVideoTrack(track: VideoTrack) {
        if (activeVideoTrack === track) return
        activeVideoTrack?.removeSink(frameSink)
        activeVideoTrack = track
        track.setEnabled(true)
        track.addSink(frameSink)
        onLog("Videotrack verbunden (${track.id()}).")
    }

    private fun closePeer() {
        activeVideoTrack?.let {
            try {
                it.removeSink(frameSink)
            } catch (_: Exception) {
            }
        }
        activeVideoTrack = null
        peerConnection?.let {
            try {
                it.close()
                it.dispose()
            } catch (_: Exception) {
            }
        }
        peerConnection = null
        remoteDescriptionSet = false
        pendingRemoteIce.clear()
    }

    private fun pollStats() {
        val pc = peerConnection ?: return
        if (!running.get()) return
        try {
            pc.getStats { report ->
                var bytes = 0L
                var pktsRecv = 0L
                var pktsLost = 0L
                var framesDecoded = decodedTotal.get()

                for (stat in report.statsMap.values) {
                    if (stat.type != "inbound-rtp") continue
                    val kind = (stat.members["kind"] ?: stat.members["mediaType"])?.toString()
                    if (kind != "video") continue
                    bytes += (stat.members["bytesReceived"] as? Number)?.toLong() ?: 0L
                    pktsRecv += (stat.members["packetsReceived"] as? Number)?.toLong() ?: 0L
                    pktsLost += (stat.members["packetsLost"] as? Number)?.toLong() ?: 0L
                    val statDecoded = (stat.members["framesDecoded"] as? Number)?.toLong()
                    if (statDecoded != null && statDecoded > framesDecoded) {
                        framesDecoded = statDecoded
                    }
                }

                val nowMs = System.currentTimeMillis()
                val dtSec = if (prevStatsTimeMs > 0L && nowMs > prevStatsTimeMs) {
                    (nowMs - prevStatsTimeMs) / 1000.0
                } else {
                    0.0
                }
                val bitrateKbps = if (dtSec > 0.0 && bytes >= prevBytesReceived) {
                    (((bytes - prevBytesReceived) * 8.0) / dtSec / 1000.0).toInt()
                } else {
                    0
                }
                val fps = if (dtSec > 0.0 && framesDecoded >= prevDecodedForFps) {
                    (framesDecoded - prevDecodedForFps) / dtSec
                } else {
                    0.0
                }
                prevBytesReceived = bytes
                prevStatsTimeMs = nowMs
                prevDecodedForFps = framesDecoded

                onStats(
                    WebRtcStatsSnapshot(
                        connectionState = lastConnectionState,
                        iceState = lastIceState,
                        width = lastVideoWidth.get(),
                        height = lastVideoHeight.get(),
                        decodedFrames = framesDecoded,
                        packetsReceived = pktsRecv,
                        packetsLost = pktsLost,
                        bitrateKbps = bitrateKbps,
                        fps = fps
                    )
                )
            }
        } catch (_: Exception) {
        }
    }

    private class SimpleSdpObserver(
        private val onCreate: (SessionDescription) -> Unit = {},
        private val onSuccess: () -> Unit = {},
        private val onError: (String) -> Unit = {}
    ) : SdpObserver {
        override fun onCreateSuccess(sdp: SessionDescription?) {
            if (sdp != null) onCreate(sdp) else onError("Leere SDP-Antwort")
        }
        override fun onSetSuccess() = onSuccess()
        override fun onCreateFailure(error: String?) = onError(error ?: "unbekannt")
        override fun onSetFailure(error: String?) = onError(error ?: "unbekannt")
    }

    companion object {
        private val initialized = AtomicBoolean(false)

        fun ensureFactoryInitialized(context: Context) {
            if (initialized.compareAndSet(false, true)) {
                PeerConnectionFactory.initialize(
                    PeerConnectionFactory.InitializationOptions.builder(context.applicationContext)
                        .setEnableInternalTracer(false)
                        .createInitializationOptions()
                )
            }
        }
    }
}
