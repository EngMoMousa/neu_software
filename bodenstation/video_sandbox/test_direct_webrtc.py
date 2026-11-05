import asyncio
from fractions import Fraction
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock

import numpy as np
from PySide6.QtWidgets import QApplication
from live_frame_bridge import LatestFrames
from live_analysis import LiveAnalysisWidget
from run_live_analysis import BASE, sandbox_args
from test_live_analysis import payload

AVAILABLE = importlib.util.find_spec("aiortc") is not None and importlib.util.find_spec("websockets") is not None
if AVAILABLE:
    import av
    from aiortc import RTCSessionDescription
    from aiortc.mediastreams import MediaStreamError
    from direct_webrtc import DirectWebRTCReceiver, WebRTCSession, parse_candidate, split_answer_ice, prefer_dtls_server


class FakePeer:
    def __init__(self):
        self.remoteDescription = self.localDescription = None
        self.candidates = []
        self.closed = False
    def on(self, _):
        return lambda callback: callback
    async def setRemoteDescription(self, value):
        self.remoteDescription = value
    async def addIceCandidate(self, value):
        self.candidates.append(value)
    async def createAnswer(self):
        return RTCSessionDescription(sdp="test-answer", type="answer")
    async def setLocalDescription(self, value):
        self.localDescription = value
    async def close(self):
        self.closed = True


@unittest.skipUnless(AVAILABLE, "Optional direct receiver dependencies not installed")
class DirectProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_early_jetson_string_ice_is_applied_and_answer_is_addressed_to_sender(self):
        messages, peers = [], []
        async def send(data):
            messages.append(data)
        def factory():
            peer = FakePeer()
            peers.append(peer)
            return peer
        session = WebRTCSession(LatestFrames(input_mode="jetson-webrtc"), send, peer_factory=factory)
        await session.accept(dict(type="ice", candidate="candidate:1 1 UDP 2122260223 127.0.0.1 34567 typ host", sdpMLineIndex=0))
        await session.accept(dict(type="offer", sdp="test-offer"))
        self.assertEqual(peers[0].candidates[0].sdpMLineIndex, 0)
        self.assertEqual(messages[0], dict(to="pcA", type="answer", sdp="test-answer\r\n"))
        await session.accept(dict(type="offer", sdp="new-offer"))
        self.assertTrue(peers[0].closed)
        await session.close()
        self.assertTrue(peers[1].closed)

    async def test_invalid_signaling_does_not_prevent_a_later_valid_offer(self):
        peer = FakePeer()
        async def send(_):
            pass
        session = WebRTCSession(LatestFrames(input_mode="jetson-webrtc"), send, peer_factory=lambda: peer)
        for data in ([], dict(type="offer", sdp=""), dict(type="ice", candidate="candidate:bad", sdpMLineIndex=True)):
            with self.assertRaises(ValueError):
                await session.accept(data)
        await session.accept(dict(type="offer", sdp="test-offer"))
        self.assertEqual(peer.localDescription.type, "answer")
        await session.close()

    async def test_legacy_sender_receives_answer_before_separate_candidates(self):
        sdp = ("v=0\r\nm=video 1234 UDP/TLS/RTP/SAVPF 96\r\na=mid:video0\r\n"
               "a=candidate:1 1 UDP 2122260223 100.89.99.65 34567 typ host\r\n"
               "a=end-of-candidates\r\n")
        class GatheredPeer(FakePeer):
            async def setLocalDescription(self, _):
                self.localDescription = RTCSessionDescription(sdp=sdp,type="answer")
        messages=[]
        async def send(data):messages.append(data)
        session=WebRTCSession(LatestFrames(input_mode="jetson-webrtc"),send,peer_factory=GatheredPeer)
        await session.accept(dict(type="offer",sdp="test-offer"))
        self.assertEqual([m['type'] for m in messages],['answer','ice'])
        self.assertNotIn('a=candidate:',messages[0]['sdp'])
        self.assertNotIn('a=end-of-candidates',messages[0]['sdp'])
        self.assertEqual(messages[1],dict(to='pcA',type='ice',candidate='candidate:1 1 UDP 2122260223 100.89.99.65 34567 typ host',sdpMLineIndex=0))
        await session.close()

    async def test_candidate_media_indices_survive_sdp_extraction(self):
        sdp=('v=0\nm=audio 9 UDP/TLS/RTP/SAVPF 0\na=mid:audio\n'
             'm=video 9 UDP/TLS/RTP/SAVPF 96\na=mid:video\n'
             'a=candidate:2 1 UDP 2122260223 100.89.99.65 45678 typ host\na=end-of-candidates\n')
        answer,candidates=split_answer_ice(sdp)
        self.assertEqual(candidates[0]['sdpMLineIndex'],1)
        self.assertIn('a=mid:video',answer)
        self.assertNotIn('a=candidate:',answer)

    async def test_dtls_server_preference_only_changes_role_for_actpass_offer(self):
        answer=RTCSessionDescription(sdp='v=0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\na=setup:active\r\na=fingerprint:sha-256 unchanged\r\n',type='answer')
        offer='v=0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\na=setup:actpass\r\n'
        updated=prefer_dtls_server(answer,offer)
        self.assertIn('a=setup:passive',updated.sdp)
        self.assertIn('a=fingerprint:sha-256 unchanged',updated.sdp)
        self.assertEqual(prefer_dtls_server(answer,offer.replace('actpass','passive')).sdp,answer.sdp)

    async def test_frames_with_missing_or_repeated_rtp_time_are_skipped_and_reader_drains(self):
        store = LatestFrames(input_mode="jetson-webrtc")
        async def send(_):
            pass
        session = WebRTCSession(store, send)
        peer = FakePeer()
        session.peer = peer
        frames = []
        for pts in (None, 0, 0, 9000):
            frame = av.VideoFrame.from_ndarray(np.zeros((720, 1280, 3), np.uint8), format="bgr24")
            frame.time_base, frame.pts = Fraction(1, 90000), pts
            frames.append(frame)
        class Track:
            async def recv(self):
                await asyncio.sleep(.06)
                if not frames:
                    raise MediaStreamError
                return frames.pop(0)
        await session.read_video(peer, Track())
        self.assertEqual(store.accepted, 2)
        packet = store.take()
        self.assertEqual(packet.frame.shape, (360, 640, 3))
        self.assertEqual(packet.media_time_seconds, .1)
        self.assertEqual(store.status()["transport"]["skipped_media_clock"], 2)
        await session.close()


@unittest.skipUnless(AVAILABLE, "Optional direct receiver dependencies not installed")
class DirectReceiverTests(unittest.TestCase):
    def test_browser_input_is_blocked_and_raw_frames_retain_rtp_provenance(self):
        store = LatestFrames(input_mode="jetson-webrtc")
        with self.assertRaisesRegex(ValueError, "Direkter Jetson-Empfang"):
            store.accept(payload())
        image = np.full((480, 640, 3), 22, np.uint8)
        packet = store.accept_webrtc(image, "direct-stream-A", 0, 0., time.monotonic(), 0, "1/90000")
        self.assertEqual(packet.source_kind, "jetson_webrtc_direct")
        self.assertEqual(packet.source_pts, 0)
        self.assertEqual(packet.source_time_base, "1/90000")
        self.assertEqual(len(packet.frame_sha256), 64)
        with self.assertRaises(ValueError):
            store.accept_webrtc(image, "direct-stream-A", 1, 0., time.monotonic(), 0, "1/90000")

    def test_stop_cancels_signaling_connection_or_retry_without_waiting_for_network_timeout(self):
        store = LatestFrames(input_mode="jetson-webrtc")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        receiver = DirectWebRTCReceiver(store, f"ws://127.0.0.1:{port}")
        receiver.start()
        deadline = time.monotonic()+3
        while store.status()["camera"]["state"] != "error" and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(store.status()["camera"]["state"], "error")
        receiver.close()
        receiver.thread.join(1)
        self.assertFalse(receiver.thread.is_alive())
        self.assertEqual(store.accepted, 0)

    def test_bad_addresses_ids_and_wrong_input_mode_are_rejected(self):
        for values in (dict(signaling_url="http://localhost:8080"), dict(receiver_id="pcA"), dict(receiver_id=""), dict(target_fps=0)):
            with self.assertRaises(ValueError):
                DirectWebRTCReceiver(LatestFrames(input_mode="jetson-webrtc"), **values)
        with self.assertRaises(ValueError):
            DirectWebRTCReceiver(LatestFrames())


@unittest.skipUnless(AVAILABLE, "Optional direct receiver dependencies not installed")
class DirectWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def widget(self):
        store = LatestFrames(input_mode="jetson-webrtc")
        widget = LiveAnalysisWidget(sandbox_args(BASE/"profiles/live_white.json"), store)
        self.addCleanup(widget.close)
        return widget, store

    def test_same_tracker_exports_direct_source_rtp_clock_and_no_browser_or_jpeg_claim(self):
        widget, store = self.widget()
        image = np.full((480, 640, 3), 22, np.uint8)
        image[200:223, 150:191] = 245
        for index in range(3):
            store.accept_webrtc(image, "direct-widget-A", index, index*.05, time.monotonic(), index*4500, "1/90000")
            widget.poll_frames()
        self.assertEqual(len(widget.classic_measurements), 1)
        for row in widget.classic_frame_records+widget.classic_measurements:
            self.assertEqual(row["source_kind"], "jetson_webrtc_direct")
            self.assertEqual(row["time_kind"], "webrtc_rtp_presentation_time")
            self.assertEqual(row["frame_index_kind"], "decoded_frame_sequence")
            self.assertEqual(row["source_capture_time_available"], 0)
            self.assertEqual(row["received_jpeg_sha256"], "")
            self.assertEqual(row["received_pixel_format"], "BGR8")
        self.assertIn("Jetson direkt", widget.status_value_label.text())
        self.assertNotIn("Browser", widget.source_footer.text())
        source = Mock()
        source.thread.is_alive.return_value = True
        widget.attach_camera(source)
        store.camera_state("error", "Testunterbrechung")
        widget.refresh_metrics(time.monotonic())
        widget.connect_button.click()
        source.stop.assert_called_once()
        self.assertFalse(store.enabled)

    def test_real_h264_webrtc_node_and_qt_keep_processing_hidden_and_resume_after_sender_restart(self):
        # Exercise the complete native stack in its own process, as deployed.
        # Earlier Qt fixtures must not share deferred GUI destruction with it.
        script = """
import json
from PySide6.QtWidgets import QApplication
from direct_webrtc_self_test import run_test
from live_frame_bridge import LatestFrames
from live_analysis import LiveAnalysisWidget
from run_live_analysis import BASE, sandbox_args
app = QApplication([])
widget = LiveAnalysisWidget(sandbox_args(BASE/'profiles/live_white.json'), LatestFrames(input_mode='jetson-webrtc'))
widget.show()
try:
    print(json.dumps(run_test(app, widget, save=False)), flush=True)
finally:
    widget.close()
"""
        completed = subprocess.run([sys.executable, "-X", "faulthandler", "-c", script], cwd=BASE,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), capture_output=True, text=True, timeout=40)
        self.assertEqual(completed.returncode, 0, completed.stdout+completed.stderr)
        summary = json.loads(completed.stdout.strip())
        self.assertEqual(summary["codec"], "video/H264")
        self.assertGreaterEqual(summary["frames_while_window_hidden"], 25)
        self.assertTrue(summary["sender_restart_new_stream"])
