"""Ownership and callback regressions using GI doubles, not native crash proof."""

import asyncio
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace, ModuleType
import unittest
from unittest.mock import patch


class Promise:
    REPLIED = 1

    def __init__(self, reply=None):
        self.reply = reply
        self.interrupted = False

    def wait(self):
        return self.REPLIED

    def get_reply(self):
        return self.reply

    def interrupt(self):
        self.interrupted = True

    @classmethod
    def new(cls):
        return cls()

    @classmethod
    def new_with_change_func(cls, callback, data, notify):
        value = cls()
        value.callback = callback
        value.data = data
        value.notify = notify
        return value


class Element:
    def __init__(self):
        self.calls = []

    def emit(self, *args):
        self.calls.append(args)


class DeferredLoop:
    def __init__(self):
        self.callbacks = []

    def call_soon_threadsafe(self, callback):
        self.callbacks.append(callback)

    def create_task(self, coroutine):
        asyncio.run(coroutine)


class SenderCallbackTests(unittest.TestCase):
    def setUp(self):
        gi = ModuleType("gi")
        gi.require_version = lambda *args: None
        repository = ModuleType("gi.repository")
        self.gst = SimpleNamespace(Promise=Promise, PromiseResult=SimpleNamespace(REPLIED=1))
        repository.Gst = self.gst
        repository.GLib = SimpleNamespace()
        repository.GstSdp = SimpleNamespace()
        repository.GstWebRTC = SimpleNamespace()
        module_path = Path(__file__).with_name("jetson_sender.py")
        spec = importlib.util.spec_from_file_location("sender_callback_fixture", module_path)
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"gi": gi, "gi.repository": repository,
                                      "websockets": ModuleType("websockets")}):
            spec.loader.exec_module(self.module)
        self.sender = self.module.JetsonSender.__new__(self.module.JetsonSender)
        self.sender.args = SimpleNamespace(receiver_id="pcB")
        self.sender.loop = DeferredLoop()
        self.sender.negotiation_started = False
        self.sender.remote_desc_set = False
        self.sender.pending_remote_ice = []

    def test_sdp_is_serialized_before_leaving_native_promise_callback(self):
        reads, messages = [], []

        class Offer:
            def copy(self):
                return Offer()

            @property
            def sdp(self):
                return self

            def as_text(self):
                reads.append("read-native-sdp")
                return "serialized-offer"

        async def send(message):
            messages.append(message)

        self.sender.send_signaling = send
        element = Element()
        promise = Promise(SimpleNamespace(get_value=lambda key: Offer()))
        self.sender.on_offer_created(promise, element, None)
        self.assertEqual(reads, ["read-native-sdp"])
        self.assertIsNotNone(self.sender.local_offer)
        self.assertEqual(element.calls[0][0], "set-local-description")
        self.assertTrue(element.calls[0][2].interrupted)
        for callback in self.sender.loop.callbacks:
            callback()
        self.assertEqual(reads, ["read-native-sdp"])
        self.assertEqual(messages, [{"to": "pcB", "type": "offer", "sdp": "serialized-offer"}])

    def test_negotiation_keeps_promise_and_uses_complete_gi_callback_signature(self):
        element = Element()
        self.sender.on_negotiation_needed(element)
        self.sender.on_negotiation_needed(element)
        self.assertEqual(len(element.calls), 1)
        self.assertEqual(element.calls[0][0], "create-offer")
        self.assertIs(element.calls[0][2], self.sender.offer_promise)
        self.assertIs(self.sender.offer_promise.data, element)
        self.assertIsNone(self.sender.offer_promise.notify)

    def test_remote_error_does_not_mark_description_accepted_or_apply_buffered_ice(self):
        self.sender.webrtc = Element()
        self.sender.pending_remote_ice = [(0, "candidate")]
        reply = SimpleNamespace(has_field=lambda key: key == "error", get_value=lambda key: "bad SDP")
        self.sender.on_remote_desc_set(Promise(reply), None, None)
        self.assertFalse(self.sender.remote_desc_set)
        self.assertEqual(self.sender.pending_remote_ice, [(0, "candidate")])
        self.assertEqual(self.sender.webrtc.calls, [])

    def test_successful_remote_description_releases_buffered_ice(self):
        self.sender.webrtc = Element()
        self.sender.pending_remote_ice = [(0, "candidate")]
        self.sender.on_remote_desc_set(Promise(), None, None)
        self.assertTrue(self.sender.remote_desc_set)
        self.assertEqual(self.sender.pending_remote_ice, [])
        self.assertEqual(self.sender.webrtc.calls, [("add-ice-candidate", 0, "candidate")])

    def test_preflight_runs_finite_encoder_pipeline_without_creating_webrtc(self):
        descriptions, states = [], []
        self.gst.init = lambda _: None
        self.gst.SECOND = 1000000000
        self.gst.State = SimpleNamespace(PLAYING="playing", NULL="null")
        self.gst.StateChangeReturn = SimpleNamespace(FAILURE="failure")
        self.gst.MessageType = SimpleNamespace(ERROR=1, EOS=2)
        bus = SimpleNamespace(timed_pop_filtered=lambda timeout, kinds: SimpleNamespace(type=2))
        pipeline = SimpleNamespace(set_state=lambda state: states.append(state), get_bus=lambda: bus)
        self.gst.parse_launch = lambda description: descriptions.append(description) or pipeline
        args = SimpleNamespace(source="usb-raw", raw_format="YUY2", device="/dev/video0", width=640,
            height=480, fps=30, encoder="x264enc", bitrate_kbps=1200, stun_server="stun://example.invalid")
        self.module.check_pipeline(args)
        self.assertIn("v4l2src num-buffers=30", descriptions[0])
        self.assertIn("rtph264pay", descriptions[0])
        self.assertTrue(descriptions[0].endswith("fakesink sync=false"))
        self.assertNotIn("webrtcbin", descriptions[0])
        self.assertEqual(states, ["playing", "null"])


if __name__ == "__main__":
    unittest.main()
