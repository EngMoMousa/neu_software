package de.fh.drohne.bodenstation

import de.fh.drohne.bodenstation.signaling.PeerRouter
import de.fh.drohne.bodenstation.signaling.SignalingMessage
import de.fh.drohne.bodenstation.signaling.SignalingProtocol
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

class SignalingProtocolTest {

    @Test
    fun parseRegisterOfferAnswerIce() {
        val reg = SignalingProtocol.parse(SignalingProtocol.encodeRegister("pcA"))
        assertEquals(SignalingMessage.Register("pcA"), reg)

        val offer = SignalingProtocol.parse(SignalingProtocol.encodeOffer("pcB-direct", "v=0\r\n"))
        assertEquals(SignalingMessage.Offer("pcB-direct", "v=0\r\n"), offer)

        val answer = SignalingProtocol.parse(SignalingProtocol.encodeAnswer("pcA", "v=0\r\na=setup:passive\r\n"))
        assertEquals(SignalingMessage.Answer("pcA", "v=0\r\na=setup:passive\r\n"), answer)

        val ice = SignalingProtocol.parse(SignalingProtocol.encodeIce("pcA", "candidate:1 1 UDP 123 100.89.99.65 5000 typ host", 0))
        assertTrue(ice is SignalingMessage.Ice)
        ice as SignalingMessage.Ice
        assertEquals("pcA", ice.to)
        assertEquals(0, ice.sdpMLineIndex)
    }

    @Test
    fun peerIdValidationRejectsBadNames() {
        assertTrue(SignalingProtocol.isValidPeerId("pcA"))
        assertTrue(SignalingProtocol.isValidPeerId("pcB-direct"))
        assertFalse(SignalingProtocol.isValidPeerId(""))
        assertFalse(SignalingProtocol.isValidPeerId("pc B"))
        assertFalse(SignalingProtocol.isValidPeerId("../bad"))
    }

    @Test
    fun routerSupportsReceiverAliasAndCleanup() {
        val router = PeerRouter<Any>()
        val receiver = Any()
        val sender = Any()
        router.register("pcB-direct", receiver, aliasIds = listOf("pcB"))
        router.register("pcA", sender)

        assertSame(receiver, router.resolve("pcB-direct"))
        assertSame(receiver, router.resolve("pcB"))
        assertSame(sender, router.resolve("pcA"))

        val removed = router.unregister(receiver)
        assertEquals(listOf("pcB-direct"), removed)
        assertNull(router.resolve("pcB-direct"))
        assertNull(router.resolve("pcB"))
        assertSame(sender, router.resolve("pcA"))
    }
}
