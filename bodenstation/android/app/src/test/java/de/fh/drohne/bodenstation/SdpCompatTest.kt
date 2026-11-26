package de.fh.drohne.bodenstation

import de.fh.drohne.bodenstation.webrtc.SdpCompat
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SdpCompatTest {

    @Test
    fun splitAnswerIceExtractsCandidatesPerMediaSection() {
        val sdp = listOf(
            "v=0",
            "o=- 1 2 IN IP4 127.0.0.1",
            "s=-",
            "m=video 9 UDP/TLS/RTP/SAVPF 96",
            "a=rtpmap:96 H264/90000",
            "a=candidate:1 1 UDP 2122252543 100.89.99.65 54321 typ host",
            "a=candidate:2 1 UDP 1686052863 1.2.3.4 54321 typ srflx",
            "a=end-of-candidates",
            "a=setup:active"
        ).joinToString("\r\n")

        val split = SdpCompat.splitAnswerIce(sdp)
        assertEquals(2, split.candidates.size)
        assertEquals("candidate:1 1 UDP 2122252543 100.89.99.65 54321 typ host", split.candidates[0].candidate)
        assertEquals(0, split.candidates[0].sdpMLineIndex)
        assertFalse(split.sdp.contains("a=candidate:"))
        assertFalse(split.sdp.contains("a=end-of-candidates"))
        assertTrue(SdpCompat.containsH264(split.sdp))
    }

    @Test(expected = IllegalArgumentException::class)
    fun splitAnswerIceRejectsCandidateBeforeMediaSection() {
        val badSdp = "v=0\r\na=candidate:1 1 UDP 123 127.0.0.1 9 typ host\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
        SdpCompat.splitAnswerIce(badSdp)
    }
}
