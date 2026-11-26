package de.fh.drohne.bodenstation.signaling

import org.java_websocket.WebSocket
import org.java_websocket.handshake.ClientHandshake
import org.java_websocket.server.WebSocketServer
import org.json.JSONObject
import java.net.InetSocketAddress

/**
 * Embedded WebSocket signaling server running directly on the Android tablet (default 0.0.0.0:8080).
 * Replaces bodenstation/signaling_server/signaling_server.js so no Mac/laptop is required in the field.
 */
class EmbeddedSignalingServer(
    val listenPort: Int = 8080,
    private val receiverAliases: Map<String, List<String>> = mapOf("pcB-direct" to listOf("pcB")),
    private val onLog: (String) -> Unit = {},
    private val onPeersChanged: (Set<String>) -> Unit = {},
    private val onListening: (Int) -> Unit = {},
    private val onFailure: (String) -> Unit = {}
) : WebSocketServer(InetSocketAddress("0.0.0.0", listenPort)) {

    private val router = PeerRouter<WebSocket>()

    init {
        isReuseAddr = true
        connectionLostTimeout = 30
    }

    override fun onStart() {
        val actualPort = port
        onLog("Signaling-Server gestartet: ws://0.0.0.0:$actualPort")
        onListening(actualPort)
    }

    override fun onOpen(conn: WebSocket, handshake: ClientHandshake) {
        val addr = conn.remoteSocketAddress?.address?.hostAddress ?: "unbekannt"
        onLog("Signaling-Client verbunden: $addr")
    }

    override fun onMessage(conn: WebSocket, message: String) {
        val obj = try {
            JSONObject(message)
        } catch (e: Exception) {
            onLog("Ungueltiges JSON ignoriert: ${e.message}")
            return
        }

        val type = obj.optString("type", "")
        if (type == "register") {
            val id = obj.optString("id", "")
            if (!SignalingProtocol.isValidPeerId(id)) {
                onLog("Ungueltige Peer-ID ignoriert: $id")
                return
            }
            val aliases = receiverAliases[id].orEmpty()
            router.register(id, conn, aliases)
            onLog(
                if (aliases.isEmpty()) "Registriert: $id"
                else "Registriert: $id (auch erreichbar als ${aliases.joinToString(", ")})"
            )
            onPeersChanged(router.registeredIds())
            return
        }

        val targetId = obj.optString("to", "")
        if (targetId.isBlank()) {
            onLog("Nachricht ohne Ziel ignoriert: $type")
            return
        }

        val peer = router.resolve(targetId)
        if (peer == null || !peer.isOpen) {
            onLog("Ziel nicht verfuegbar: $targetId (Typ: $type)")
            return
        }

        try {
            peer.send(message)
        } catch (e: Exception) {
            onLog("Weiterleitung an $targetId fehlgeschlagen: ${e.message}")
        }
    }

    override fun onClose(conn: WebSocket, code: Int, reason: String?, remote: Boolean) {
        val removed = router.unregister(conn)
        if (removed.isNotEmpty()) {
            onLog("Getrennt: ${removed.joinToString(", ")}")
            onPeersChanged(router.registeredIds())
        }
    }

    override fun onError(conn: WebSocket?, ex: Exception) {
        val message = ex.message ?: ex.javaClass.simpleName
        onLog("Signaling-Server-Fehler: $message")
        if (conn == null) {
            onFailure(message)
        }
    }

    fun registeredPeers(): Set<String> = router.registeredIds()
}
