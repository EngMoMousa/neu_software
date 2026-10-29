import argparse
import asyncio
import json
import os
import threading
import faulthandler

from jetson_pipeline import build_pipeline

import gi
import websockets

gi.require_version("Gst", "1.0")
gi.require_version("GstSdp", "1.0")
gi.require_version("GstWebRTC", "1.0")
from gi.repository import GLib, Gst, GstSdp, GstWebRTC


def env(name, default):
    return os.environ.get(name, default)


def parse_args():
    parser = argparse.ArgumentParser(description="Jetson WebRTC camera sender")
    parser.add_argument("--signaling-url", default=env("SIGNALING_URL", "ws://127.0.0.1:8080"))
    parser.add_argument("--sender-id", default=env("SENDER_ID", "pcA"))
    parser.add_argument("--receiver-id", default=env("RECEIVER_ID", "pcB"))
    parser.add_argument("--stun-server", default=env("STUN_SERVER", "stun://stun.l.google.com:19302"))
    parser.add_argument("--device", default=env("CAMERA_DEVICE", "/dev/video0"))
    parser.add_argument("--width", type=int, default=int(env("VIDEO_WIDTH", "1280")))
    parser.add_argument("--height", type=int, default=int(env("VIDEO_HEIGHT", "720")))
    parser.add_argument("--raw-format", default=env("RAW_FORMAT", "YUY2"))
    parser.add_argument("--check-pipeline", action="store_true", help="30 Kamerabilder bis zum RTP-Encoder ohne WebRTC pruefen")
    parser.add_argument("--fps", type=int, default=int(env("VIDEO_FPS", "30")))
    parser.add_argument("--bitrate-kbps", type=int, default=int(env("BITRATE_KBPS", "4000")))
    parser.add_argument(
        "--source",
        choices=("usb", "usb-mjpeg", "usb-raw", "csi"),
        default=env("VIDEO_SOURCE", "usb-mjpeg"),
    )
    parser.add_argument(
        "--encoder",
        choices=("nvv4l2h264enc", "x264enc"),
        default=env("VIDEO_ENCODER", "nvv4l2h264enc"),
    )
    return parser.parse_args()


class JetsonSender:
    def __init__(self, args):
        self.args = args
        self.ws = None
        self.negotiation_started = False
        self.remote_desc_set = False
        self.pending_remote_ice = []
        self.offer_promise = None
        self.local_offer = None
        self.remote_answer = None
        self.remote_promise = None

        Gst.init(None)
        print("GStreamer:", Gst.version_string(), flush=True)
        self.glib_loop = GLib.MainLoop()
        threading.Thread(target=self.glib_loop.run, daemon=True).start()

        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        self.pipeline = Gst.parse_launch(self.pipeline_description())
        self.webrtc = self.pipeline.get_by_name("sendrecv")
        if self.webrtc is None:
            raise RuntimeError("GStreamer element 'sendrecv' wurde nicht gefunden.")

        self.webrtc.connect("on-negotiation-needed", self.on_negotiation_needed)
        self.webrtc.connect("on-ice-candidate", self.on_ice_candidate)
        self.webrtc.connect("notify::ice-connection-state", self.on_ice_state)
        self.webrtc.connect("notify::connection-state", self.on_connection_state)

        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self.on_bus_message)

    def pipeline_description(self):
        return build_pipeline(self.args)

    def on_bus_message(self, bus, message):
        if message.type == Gst.MessageType.ERROR:
            error, debug = message.parse_error()
            print("GStreamer error:", error, debug)
            self.pipeline.set_state(Gst.State.NULL)
        elif message.type == Gst.MessageType.WARNING:
            warning, debug = message.parse_warning()
            print("GStreamer warning:", warning, debug)

    def on_ice_state(self, element, pspec):
        print("ICE state:", element.get_property("ice-connection-state"))

    def on_connection_state(self, element, pspec):
        print("Peer connection state:", element.get_property("connection-state"))

    def on_negotiation_needed(self, element):
        if self.negotiation_started:
            return
        self.negotiation_started = True
        print("WebRTC: GStreamer meldet Aushandlungsbedarf; erstelle Angebot.", flush=True)
        self.offer_promise = Gst.Promise.new_with_change_func(self.on_offer_created, element, None)
        element.emit("create-offer", None, self.offer_promise)

    def on_offer_created(self, promise, element, _notify=None):
        if promise.wait() != Gst.PromiseResult.REPLIED:
            print("Offer promise was not replied.", flush=True)
            return
        reply = promise.get_reply()
        if not reply:
            print("No offer reply from GStreamer.")
            return

        offer = reply.get_value("offer")
        if not offer:
            print("Offer creation failed.")
            return

        # Boxed SDP belongs to the native promise reply. Read it while that
        # reply is alive; never capture it for a later asyncio callback.
        self.local_offer = offer.copy()
        sdp_text = self.local_offer.sdp.as_text()
        local_promise = Gst.Promise.new()
        element.emit("set-local-description", self.local_offer, local_promise)
        local_promise.interrupt()
        message = {"to": self.args.receiver_id, "type": "offer", "sdp": sdp_text}
        print("WebRTC: lokales Angebot erstellt; sende SDP.", flush=True)
        self.loop.call_soon_threadsafe(
            lambda: self.loop.create_task(self.send_signaling(message))
        )

    def on_ice_candidate(self, element, mlineindex, candidate):
        self.loop.call_soon_threadsafe(
            lambda: self.loop.create_task(
                self.send_signaling(
                    {
                        "to": self.args.receiver_id,
                        "type": "ice",
                        "candidate": candidate,
                        "sdpMLineIndex": mlineindex,
                    }
                )
            )
        )

    def handle_answer(self, sdp_text):
        result, sdpmsg = GstSdp.SDPMessage.new()
        if result != GstSdp.SDPResult.OK:
            print("Could not allocate SDP message.")
            return

        result = GstSdp.sdp_message_parse_buffer(sdp_text.encode(), sdpmsg)
        if result != GstSdp.SDPResult.OK:
            print("Could not parse SDP answer.")
            return

        self.remote_answer = GstWebRTC.WebRTCSessionDescription.new(
            GstWebRTC.WebRTCSDPType.ANSWER,
            sdpmsg,
        )
        self.remote_promise = Gst.Promise.new_with_change_func(self.on_remote_desc_set, None, None)
        self.webrtc.emit("set-remote-description", self.remote_answer, self.remote_promise)

    def on_remote_desc_set(self, promise, _, _notify=None):
        if promise.wait() != Gst.PromiseResult.REPLIED:
            print("Remote description promise was not replied.", flush=True)
            return
        reply = promise.get_reply()
        if reply is not None and reply.has_field("error"):
            print("Remote description rejected:", reply.get_value("error"), flush=True)
            return
        print("Answer accepted.")
        self.remote_desc_set = True

        for mlineindex, candidate in self.pending_remote_ice:
            self.webrtc.emit("add-ice-candidate", mlineindex, candidate)

        self.pending_remote_ice.clear()

    def handle_ice(self, data):
        candidate = data.get("candidate")
        if not candidate:
            print("Skipping empty ICE candidate.")
            return

        mlineindex = int(data["sdpMLineIndex"])
        if not self.remote_desc_set:
            print("Buffered ICE candidate until remote description is set.")
            self.pending_remote_ice.append((mlineindex, candidate))
            return

        self.webrtc.emit("add-ice-candidate", mlineindex, candidate)

    async def send_signaling(self, message):
        if self.ws is None:
            print("No signaling WebSocket available.")
            return
        await self.ws.send(json.dumps(message))

    async def main(self):
        print("Connecting to signaling server:", self.args.signaling_url)
        async with websockets.connect(self.args.signaling_url) as ws:
            self.ws = ws
            await ws.send(json.dumps({"type": "register", "id": self.args.sender_id}))
            print("Registered as:", self.args.sender_id)

            result = self.pipeline.set_state(Gst.State.PLAYING)
            print("Pipeline state change:", result)
            # Negotiate only when webrtcbin signals that its RTP caps are ready.

            async for raw_message in ws:
                data = json.loads(raw_message)
                if data.get("type") == "answer":
                    self.handle_answer(data["sdp"])
                elif data.get("type") == "ice":
                    self.handle_ice(data)

    def run(self):
        try:
            self.loop.run_until_complete(self.main())
        finally:
            self.pipeline.set_state(Gst.State.NULL)
            self.glib_loop.quit()


def check_pipeline(args):
    """Separate the tested camera/encoder/RTP path from native WebRTC startup."""
    Gst.init(None)
    description = build_pipeline(args).rsplit("webrtcbin name=sendrecv", 1)[0] + "fakesink sync=false"
    for source in ("v4l2src ", "nvarguscamerasrc "):
        if source in description:
            description = description.replace(source, source + "num-buffers=30 ", 1)
            break
    print("Pruefe 30 Kamerabilder mit Encoder und RTP, ohne WebRTC ...", flush=True)
    pipeline = Gst.parse_launch(description)
    try:
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Encoder-Test konnte nicht gestartet werden.")
        message = pipeline.get_bus().timed_pop_filtered(15 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if message is None:
            raise RuntimeError("Encoder-Test: nach 15 Sekunden kein regulaeres Ende.")
        if message.type == Gst.MessageType.ERROR:
            error, debug = message.parse_error()
            raise RuntimeError("Encoder-Test: {} ({})".format(error, debug))
        print("Encoder-Test erfolgreich: 30 Kamerabilder bis RTP verarbeitet.", flush=True)
    finally:
        pipeline.set_state(Gst.State.NULL)


if __name__ == "__main__":
    faulthandler.enable()
    arguments = parse_args()
    if arguments.check_pipeline:
        check_pipeline(arguments)
    else:
        JetsonSender(arguments).run()
