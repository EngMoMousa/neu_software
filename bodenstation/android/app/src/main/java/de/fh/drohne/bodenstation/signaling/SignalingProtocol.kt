package de.fh.drohne.bodenstation.signaling

import org.json.JSONObject

/**
 * Pure Kotlin signaling protocol matching bodenstation/signaling_server/signaling_server.js.
 *
 * Message shapes:
 * - {"type": "register", "id": "pcA"}
 * - {"to": "pcB-direct", "type": "offer", "sdp": "..."}
 * - {"to": "pcA", "type": "answer", "sdp": "..."}
 * - {"to": "pcA", "type": "ice", "candidate": "candidate:...", "sdpMLineIndex": 0}
 */
sealed class SignalingMessage {
    data class Register(val id: String) : SignalingMessage()
    data class Offer(val to: String, val sdp: String) : SignalingMessage()
    data class Answer(val to: String, val sdp: String) : SignalingMessage()
    data class Ice(val to: String, val candidate: String, val sdpMLineIndex: Int, val sdpMid: String? = null) : SignalingMessage()
    data class Relay(val to: String, val type: String, val rawJson: String) : SignalingMessage()
    data class Error(val error: String) : SignalingMessage()
}

object SignalingProtocol {
    private val idPattern = Regex("^[A-Za-z0-9_-]{1,64}$")

    fun isValidPeerId(id: String?): Boolean = id != null && idPattern.matches(id)

    fun parse(raw: String): SignalingMessage {
        val obj = JSONObject(raw)
        val type = obj.optString("type", "")
        if (type.isBlank()) {
            throw IllegalArgumentException("Signaling-Nachricht ohne Typ.")
        }
        return when (type) {
            "register" -> {
                val id = obj.optString("id", "")
                if (!isValidPeerId(id)) {
                    throw IllegalArgumentException("Ungueltige Peer-ID bei Registrierung.")
                }
                SignalingMessage.Register(id)
            }
            "offer" -> {
                val to = obj.optString("to", "")
                val sdp = obj.optString("sdp", "")
                if (sdp.isBlank() || sdp.length > 262_144) {
                    throw IllegalArgumentException("Videobeschreibung (Offer) fehlt oder ist zu gross.")
                }
                SignalingMessage.Offer(to = to, sdp = sdp)
            }
            "answer" -> {
                val to = obj.optString("to", "")
                val sdp = obj.optString("sdp", "")
                if (sdp.isBlank() || sdp.length > 262_144) {
                    throw IllegalArgumentException("Videobeschreibung (Answer) fehlt oder ist zu gross.")
                }
                SignalingMessage.Answer(to = to, sdp = sdp)
            }
            "ice" -> {
                val to = obj.optString("to", "")
                val candidate = obj.optString("candidate", "")
                if (!obj.has("sdpMLineIndex")) {
                    throw IllegalArgumentException("ICE-Kandidat ohne sdpMLineIndex.")
                }
                val index = obj.getInt("sdpMLineIndex")
                if (candidate.length > 4096 || index !in 0..32) {
                    throw IllegalArgumentException("Ungueltiger ICE-Kandidat.")
                }
                val sdpMid = if (obj.has("sdpMid") && !obj.isNull("sdpMid")) obj.optString("sdpMid") else null
                SignalingMessage.Ice(to = to, candidate = candidate, sdpMLineIndex = index, sdpMid = sdpMid)
            }
            "error" -> {
                SignalingMessage.Error(obj.optString("error", "unbekannt").take(240))
            }
            else -> {
                val to = obj.optString("to", "")
                if (to.isBlank()) {
                    throw IllegalArgumentException("Unbekannte Signaling-Nachricht ohne Ziel: $type")
                }
                SignalingMessage.Relay(to = to, type = type, rawJson = raw)
            }
        }
    }

    fun encodeRegister(id: String): String =
        JSONObject().put("type", "register").put("id", id).toString()

    fun encodeOffer(to: String, sdp: String): String =
        JSONObject().put("to", to).put("type", "offer").put("sdp", sdp).toString()

    fun encodeAnswer(to: String, sdp: String): String =
        JSONObject().put("to", to).put("type", "answer").put("sdp", sdp).toString()

    fun encodeIce(to: String, candidate: String, sdpMLineIndex: Int): String =
        JSONObject()
            .put("to", to)
            .put("type", "ice")
            .put("candidate", candidate)
            .put("sdpMLineIndex", sdpMLineIndex)
            .toString()
}

/**
 * Thread-safe routing table mirroring signaling_server.js.
 * Supports optional aliases so the tablet receiver registered as "pcB-direct" can also
 * receive offers sent to default "pcB" without touching Jetson scripts.
 */
class PeerRouter<T> {
    private val lock = Any()
    private val peers = LinkedHashMap<String, T>()
    private val aliases = LinkedHashMap<String, String>()

    fun register(id: String, peer: T, aliasIds: Collection<String> = emptyList()) {
        require(SignalingProtocol.isValidPeerId(id)) { "Ungueltige Peer-ID: $id" }
        synchronized(lock) {
            peers[id] = peer
            for (alias in aliasIds) {
                if (SignalingProtocol.isValidPeerId(alias) && alias != id) {
                    aliases[alias] = id
                }
            }
        }
    }

    fun unregister(peer: T): List<String> = synchronized(lock) {
        val removed = peers.entries.filter { it.value === peer }.map { it.key }
        for (id in removed) {
            peers.remove(id)
            aliases.entries.removeAll { it.value == id }
        }
        removed
    }

    fun resolve(targetId: String): T? = synchronized(lock) {
        peers[targetId] ?: aliases[targetId]?.let { peers[it] }
    }

    fun registeredIds(): Set<String> = synchronized(lock) {
        peers.keys.toSet()
    }
}
