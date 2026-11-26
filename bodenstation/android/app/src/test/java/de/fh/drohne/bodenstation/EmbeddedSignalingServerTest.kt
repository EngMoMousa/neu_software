package de.fh.drohne.bodenstation

import de.fh.drohne.bodenstation.signaling.EmbeddedSignalingServer
import de.fh.drohne.bodenstation.signaling.SignalingProtocol
import org.java_websocket.client.WebSocketClient
import org.java_websocket.handshake.ServerHandshake
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.URI
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

class EmbeddedSignalingServerTest {

    @Test
    fun relaysOfferAndAnswerBetweenJetsonAndTabletReceiverWithAlias() {
        val startedLatch = CountDownLatch(1)
        val boundPort = AtomicInteger(0)
        val server = EmbeddedSignalingServer(
            listenPort = 0, // ephemeral free port for CI test safety
            receiverAliases = mapOf("pcB-direct" to listOf("pcB")),
            onListening = { p ->
                boundPort.set(p)
                startedLatch.countDown()
            }
        )
        server.start()
        try {
            assertTrue("Server did not start", startedLatch.await(5, TimeUnit.SECONDS))
            val uri = URI("ws://127.0.0.1:${boundPort.get()}")

            val receiverReceived = AtomicReference<String>()
            val receiverLatch = CountDownLatch(1)
            val receiverOpen = CountDownLatch(1)
            val receiverWs = object : WebSocketClient(uri) {
                override fun onOpen(handshakedata: ServerHandshake?) {
                    send(SignalingProtocol.encodeRegister("pcB-direct"))
                    receiverOpen.countDown()
                }
                override fun onMessage(message: String) {
                    receiverReceived.set(message)
                    receiverLatch.countDown()
                }
                override fun onClose(code: Int, reason: String?, remote: Boolean) = Unit
                override fun onError(ex: Exception) = Unit
            }

            val senderReceived = AtomicReference<String>()
            val senderLatch = CountDownLatch(1)
            val senderOpen = CountDownLatch(1)
            val senderWs = object : WebSocketClient(uri) {
                override fun onOpen(handshakedata: ServerHandshake?) {
                    send(SignalingProtocol.encodeRegister("pcA"))
                    senderOpen.countDown()
                }
                override fun onMessage(message: String) {
                    senderReceived.set(message)
                    senderLatch.countDown()
                }
                override fun onClose(code: Int, reason: String?, remote: Boolean) = Unit
                override fun onError(ex: Exception) = Unit
            }

            receiverWs.connect()
            senderWs.connect()
            assertTrue(receiverOpen.await(5, TimeUnit.SECONDS))
            assertTrue(senderOpen.await(5, TimeUnit.SECONDS))
            Thread.sleep(150)

            // Jetson sends to default "pcB" alias -> tablet registered as "pcB-direct" receives it
            val offerMsg = SignalingProtocol.encodeOffer("pcB", "v=0\r\nm=video 9\r\n")
            senderWs.send(offerMsg)
            assertTrue("Receiver did not get offer", receiverLatch.await(5, TimeUnit.SECONDS))
            assertEquals(offerMsg, receiverReceived.get())

            // Tablet answers "pcA"
            val answerMsg = SignalingProtocol.encodeAnswer("pcA", "v=0\r\na=setup:active\r\n")
            receiverWs.send(answerMsg)
            assertTrue("Sender did not get answer", senderLatch.await(5, TimeUnit.SECONDS))
            assertEquals(answerMsg, senderReceived.get())

            receiverWs.close()
            senderWs.close()
        } finally {
            server.stop(1000)
        }
    }
}
