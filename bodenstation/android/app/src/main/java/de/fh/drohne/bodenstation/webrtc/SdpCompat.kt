package de.fh.drohne.bodenstation.webrtc

/**
 * GStreamer 1.14 / Jetson WebRTC SDP and ICE compatibility helpers.
 * Mirrors split_answer_ice() and candidate validation from bodenstation/video_sandbox/direct_webrtc.py.
 */
data class SeparatedCandidate(
    val candidate: String,
    val sdpMLineIndex: Int
)

data class SplitSdpResult(
    val sdp: String,
    val candidates: List<SeparatedCandidate>
)

object SdpCompat {
    /**
     * Extracts inline `a=candidate:` lines from an SDP answer so they can be sent as separate
     * `type: "ice"` messages, which GStreamer 1.14 webrtcbin expects.
     */
    fun splitAnswerIce(sdp: String): SplitSdpResult {
        val lines = mutableListOf<String>()
        val candidates = mutableListOf<SeparatedCandidate>()
        var mline = -1

        for (rawLine in sdp.split("\r\n", "\n")) {
            val line = rawLine.trimEnd('\r')
            if (line.isEmpty() && lines.isNotEmpty() && lines.last().isEmpty()) continue
            if (line.startsWith("m=")) {
                mline += 1
            }
            when {
                line.startsWith("a=candidate:") -> {
                    if (mline < 0) {
                        throw IllegalArgumentException("ICE-Kandidat ohne Medienabschnitt.")
                    }
                    val candidateText = line.removePrefix("a=")
                    validateCandidate(candidateText, mline)
                    candidates.add(SeparatedCandidate(candidate = candidateText, sdpMLineIndex = mline))
                }
                line == "a=end-of-candidates" -> {
                    // Omitted for GStreamer 1.14 compatibility
                }
                else -> {
                    lines.add(line)
                }
            }
        }
        val cleaned = lines.filterIndexed { index, s -> !(index == lines.lastIndex && s.isEmpty()) }
            .joinToString("\r\n") + "\r\n"
        return SplitSdpResult(sdp = cleaned, candidates = candidates)
    }

    fun validateCandidate(candidate: String, sdpMLineIndex: Int) {
        if (candidate.isBlank() || candidate.length > 4096) {
            throw IllegalArgumentException("Ungueltiger ICE-Kandidat.")
        }
        if (sdpMLineIndex !in 0..32) {
            throw IllegalArgumentException("Ungueltiger sdpMLineIndex: $sdpMLineIndex")
        }
    }

    /**
     * Checks whether the remote SDP advertises H.264 video (expected from Jetson x264enc / nvv4l2h264enc).
     */
    fun containsH264(sdp: String): Boolean =
        sdp.contains("H264/", ignoreCase = true)
}
