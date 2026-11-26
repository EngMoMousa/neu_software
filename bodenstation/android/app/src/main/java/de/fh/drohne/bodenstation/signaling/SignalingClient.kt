package de.fh.drohne.bodenstation.signaling

import org.java_websocket.client.WebSocketClient
import org.java_websocket.handshake.ServerHandshake
import java.net.URI
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Reconnecting WebSocket client that connects to either the tablet's own embedded
 * signaling server (ws://127.0.0.1:8080) or an external server.
 */
class SignalingClient(
    private val url: String,
    private val receiverId: String,
    private val onConnected: () -> Unit,
    private val onMessageReceived: (SignalingMessage) -> Unit,
    private val onDisconnected: (String) -> Unit,
    private val onLog: (String) -> Unit
) {
    private val running = AtomicBoolean(false)
    private val scheduler: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor { r ->
        Thread(r, "signaling-client").apply { isDaemon = true }
    }

    @Volatile
    private var client: WebSocketClient? = null
    private var retrySeconds = 1L

    fun start() {
        if (!running.compareAndSet(false, true)) return
        retrySeconds = 1L
        scheduler.execute { openSocket() }
    }

    fun send(rawJson: String): Boolean {
        val ws = client
        return if (ws != null && ws.isOpen) {
            try {
                ws.send(rawJson)
                true
            } catch (e: Exception) {
                onLog("Signaling-Senden fehlgeschlagen: ${e.message}")
                false
            }
        } else {
            onLog("Signaling-Verbindung ist nicht offen.")
            false
        }
    }

    fun stop() {
        if (!running.compareAndSet(true, false)) return
        val ws = client
        client = null
        try {
            ws?.close()
        } catch (_: Exception) {
        }
        scheduler.shutdownNow()
    }

    private fun openSocket() {
        if (!running.get()) return
        val uri = try {
            URI(url)
        } catch (e: Exception) {
            onDisconnected("Ungueltige Signaling-Adresse: ${e.message}")
            return
        }

        val ws = object : WebSocketClient(uri) {
            override fun onOpen(handshakedata: ServerHandshake?) {
                if (!running.get()) {
                    close()
                    return
                }
                retrySeconds = 1L
                send(SignalingProtocol.encodeRegister(receiverId))
                onLog("Signaling verbunden ($url) als $receiverId.")
                onConnected()
            }

            override fun onMessage(message: String) {
                if (!running.get()) return
                try {
                    val parsed = SignalingProtocol.parse(message)
                    onMessageReceived(parsed)
                } catch (e: Exception) {
                    onLog("Ungueltige Signaling-Nachricht ignoriert: ${e.message}")
                }
            }

            override fun onClose(code: Int, reason: String?, remote: Boolean) {
                if (!running.get()) return
                val detail = if (!reason.isNullOrBlank()) "$code ($reason)" else "$code"
                onDisconnected("Signaling getrennt ($detail); neuer Versuch in $retrySeconds s.")
                scheduleReconnect()
            }

            override fun onError(ex: Exception) {
                if (!running.get()) return
                onLog("Signaling-Client-Fehler: ${ex.message ?: ex.javaClass.simpleName}")
            }
        }
        ws.connectionLostTimeout = 20
        client = ws
        try {
            ws.connect()
        } catch (e: Exception) {
            onDisconnected("Signaling nicht erreichbar: ${e.message}")
            scheduleReconnect()
        }
    }

    private fun scheduleReconnect() {
        if (!running.get() || scheduler.isShutdown) return
        val delay = retrySeconds
        retrySeconds = (retrySeconds * 2L).coerceAtMost(5L)
        try {
            scheduler.schedule({ openSocket() }, delay, TimeUnit.SECONDS)
        } catch (_: Exception) {
        }
    }
}
