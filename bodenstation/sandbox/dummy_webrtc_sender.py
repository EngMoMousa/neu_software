import argparse
import asyncio
import json
import os
from pathlib import Path
import threading

import websockets

try:
    import gi
except ModuleNotFoundError as exc:
    raise SystemExit(
        "PyGObject/GStreamer Python-Bindings fehlen: Modul 'gi' wurde nicht gefunden.\n"
        "Dieser Dummy braucht dieselben systemweiten GStreamer-Bindings wie der Empfaenger."
    ) from exc

gi.require_version("Gst", "1.0")
gi.require_version("GstSdp", "1.0")
gi.require_version("GstWebRTC", "1.0")
from gi.repository import GLib, Gst, GstSdp, GstWebRTC


def env(name, default):
    return os.environ.get(name, default)


def env_bool(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def gst_string(value):
    return json.dumps(str(value))


def parse_args():
    parser = argparse.ArgumentParser(description="Lokaler WebRTC-Dummy-Sender ohne Jetson.")
    parser.add_argument("--signaling-url", default=env("SIGNALING_URL", "ws://127.0.0.1:8080"))
    parser.add_argument("--sender-id", default=env("SENDER_ID", "pcA"))
    parser.add_argument("--receiver-id", default=env("RECEIVER_ID", "pcB"))
    parser.add_argument("--stun-server", default=env("STUN_SERVER", "stun://stun.l.google.com:19302"))
    parser.add_argument(
        "--source",
        choices=("test", "file"),
        default=env("DUMMY_SOURCE", "test"),
        help="test = GStreamer-Testbild, file = Videodatei als Kameraersatz",
    )
    parser.add_argument("--video-file", default=env("VIDEO_FILE", ""))
    parser.add_argument("--width", type=int, default=int(env("VIDEO_WIDTH", "1280")))
    parser.add_argument("--height", type=int, default=int(env("VIDEO_HEIGHT", "720")))
    parser.add_argument("--fps", type=int, default=int(env("VIDEO_FPS", "30")))
    parser.add_argument("--bitrate-kbps", type=int, default=int(env("BITRATE_KBPS", "2500")))
    parser.add_argument("--pattern", default=env("DUMMY_PATTERN", "ball"))
    parser.add_argument(
        "--encoder",
        choices=("x264enc", "openh264enc"),
        default=env("VIDEO_ENCODER", "x264enc"),
    )
    parser.add_argument("--loop", dest="loop", action="store_true", default=env_bool("LOOP_VIDEO", True))
    parser.add_argument("--no-loop", dest="loop", action="store_false")
    return parser.parse_args()


class DummyWebRTCSender:
    def __init__(self, args):
        self.args = args
        self.ws = None
        self.negotiation_started = False
        self.remote_desc_set = False
        self.pending_remote_ice = []

        Gst.init(None)
        self.glib_loop = GLib.MainLoop()
        threading.Thread(target=self.glib_loop.run, daemon=True).start()

        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        pipeline_desc = self.pipeline_description()
        print("[dummy-webrtc] Pipeline:")
        print(pipeline_desc)

        self.pipeline = Gst.parse_launch(pipeline_desc)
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
        source = self.source_description()

        if self.args.encoder == "x264enc":
            encoder = (
                f"x264enc tune=zerolatency speed-preset=ultrafast bitrate={self.args.bitrate_kbps} "
                f"key-int-max={self.args.fps} ! "
            )
        else:
            encoder = f"openh264enc bitrate={self.args.bitrate_kbps * 1000} ! "

        return (
            source
            + "videoconvert ! videoscale ! videorate ! "
            + f"video/x-raw,format=I420,width={self.args.width},height={self.args.height},"
            + f"framerate={self.args.fps}/1 ! "
            + encoder
            + "h264parse config-interval=-1 ! "
            + "rtph264pay pt=96 config-interval=-1 mtu=1200 ! "
            + "application/x-rtp,media=video,encoding-name=H264,payload=96 ! "
            + f"webrtcbin name=sendrecv stun-server={self.args.stun_server}"
        )

    def source_description(self):
        if self.args.source == "test":
            return f"videotestsrc is-live=true pattern={self.args.pattern} ! "

        if not self.args.video_file:
            raise SystemExit("Bei --source file muss --video-file oder VIDEO_FILE gesetzt sein.")

        video_path = Path(self.args.video_file).expanduser().resolve()
        if not video_path.exists():
            raise SystemExit(f"Videodatei nicht gefunden: {video_path}")

        video_uri = video_path.as_uri()
        return f"uridecodebin uri={gst_string(video_uri)} name=video_source video_source. ! queue ! "

    def on_bus_message(self, bus, message):
        if message.type == Gst.MessageType.ERROR:
            error, debug = message.parse_error()
            print("[dummy-webrtc] GStreamer error:", error, debug)
            self.pipeline.set_state(Gst.State.NULL)
        elif message.type == Gst.MessageType.WARNING:
            warning, debug = message.parse_warning()
            print("[dummy-webrtc] GStreamer warning:", warning, debug)
        elif message.type == Gst.MessageType.EOS:
            if self.args.source == "file" and self.args.loop:
                print("[dummy-webrtc] Video ended. Looping from start.")
                self.pipeline.seek_simple(
                    Gst.Format.TIME,
                    Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                    0,
                )
            else:
                print("[dummy-webrtc] End of stream.")
                self.pipeline.set_state(Gst.State.NULL)

    def on_ice_state(self, element, pspec):
        print("[dummy-webrtc] ICE state:", element.get_property("ice-connection-state"))

    def on_connection_state(self, element, pspec):
        print("[dummy-webrtc] Peer connection state:", element.get_property("connection-state"))

    def on_negotiation_needed(self, element):
        if self.negotiation_started:
            return
        self.negotiation_started = True
        promise = Gst.Promise.new_with_change_func(self.on_offer_created, element)
        element.emit("create-offer", None, promise)

    def on_offer_created(self, promise, element):
        promise.wait()
        reply = promise.get_reply()
        if not reply:
            print("[dummy-webrtc] No offer reply from GStreamer.")
            return

        offer = reply.get_value("offer")
        if not offer:
            print("[dummy-webrtc] Offer creation failed.")
            return

        element.emit("set-local-description", offer, None)
        self.loop.call_soon_threadsafe(
            lambda: self.loop.create_task(
                self.send_signaling(
                    {
                        "to": self.args.receiver_id,
                        "type": "offer",
                        "sdp": offer.sdp.as_text(),
                    }
                )
            )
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
            print("[dummy-webrtc] Could not allocate SDP message.")
            return

        result = GstSdp.sdp_message_parse_buffer(sdp_text.encode(), sdpmsg)
        if result != GstSdp.SDPResult.OK:
            print("[dummy-webrtc] Could not parse SDP answer.")
            return

        answer = GstWebRTC.WebRTCSessionDescription.new(
            GstWebRTC.WebRTCSDPType.ANSWER,
            sdpmsg,
        )
        promise = Gst.Promise.new_with_change_func(self.on_remote_desc_set, None)
        self.webrtc.emit("set-remote-description", answer, promise)

    def on_remote_desc_set(self, promise, _):
        print("[dummy-webrtc] Answer accepted.")
        self.remote_desc_set = True

        for mlineindex, candidate in self.pending_remote_ice:
            self.webrtc.emit("add-ice-candidate", mlineindex, candidate)

        self.pending_remote_ice.clear()

    def handle_ice(self, data):
        candidate = data.get("candidate")
        if not candidate:
            print("[dummy-webrtc] Skipping empty ICE candidate.")
            return

        mlineindex = int(data["sdpMLineIndex"])
        if not self.remote_desc_set:
            print("[dummy-webrtc] Buffered ICE candidate until remote description is set.")
            self.pending_remote_ice.append((mlineindex, candidate))
            return

        self.webrtc.emit("add-ice-candidate", mlineindex, candidate)

    async def send_signaling(self, message):
        if self.ws is None:
            print("[dummy-webrtc] No signaling WebSocket available.")
            return
        await self.ws.send(json.dumps(message))

    async def main(self):
        print("[dummy-webrtc] Connecting to signaling server:", self.args.signaling_url)
        async with websockets.connect(self.args.signaling_url) as ws:
            self.ws = ws
            await ws.send(json.dumps({"type": "register", "id": self.args.sender_id}))
            print("[dummy-webrtc] Registered as:", self.args.sender_id)

            result = self.pipeline.set_state(Gst.State.PLAYING)
            print("[dummy-webrtc] Pipeline state change:", result)
            GLib.idle_add(lambda: (self.on_negotiation_needed(self.webrtc), False)[1])

            async for raw_message in ws:
                data = json.loads(raw_message)
                if data.get("type") == "answer":
                    self.handle_answer(data["sdp"])
                elif data.get("type") == "ice":
                    self.handle_ice(data)
                else:
                    print("[dummy-webrtc] Ignored signaling message:", data.get("type"))

    def run(self):
        try:
            self.loop.run_until_complete(self.main())
        finally:
            self.pipeline.set_state(Gst.State.NULL)
            self.glib_loop.quit()


if __name__ == "__main__":
    DummyWebRTCSender(parse_args()).run()
