"""Local real H.264/WebRTC/Node/Qt test with synthetic images; no Jetson hardware."""

import asyncio
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import threading
import time

import av
from aiortc import RTCConfiguration, RTCPeerConnection, RTCRtpSender, RTCSessionDescription, VideoStreamTrack
from websockets.asyncio.client import connect
import cv2
import numpy as np

from direct_webrtc import DirectWebRTCReceiver, parse_candidate
from run_live_analysis import BASE
from run_demo import write_csv


class SyntheticVideo(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.count = 0

    async def recv(self):
        pts, time_base = await self.next_timestamp()
        image = np.full((480, 640, 3), 22, np.uint8)
        x = 150+(self.count % 180)
        cv2.rectangle(image, (x, 200), (x+40, 222), (245, 245, 245), -1)
        self.count += 1
        frame = av.VideoFrame.from_ndarray(image, format="bgr24")
        frame.pts, frame.time_base = pts, time_base
        return frame


class SyntheticSender:
    def __init__(self, url, target="pcB-direct"):
        self.url, self.target = url, target
        self.loop = self.task = self.thread = None
        self.error = None
        self.codec = None
        self.remote_ice_received = 0
        self.cancel = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.task = self.loop.create_task(self.send())
        if self.cancel.is_set():
            self.task.cancel()
        try:
            self.loop.run_until_complete(self.task)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.close()

    def close(self):
        self.cancel.set()
        if self.loop and self.task and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.task.cancel)
        if self.thread:
            self.thread.join(2)

    async def send(self):
        peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        try:
            track = SyntheticVideo()
            peer.addTrack(track)
            h264 = [c for c in RTCRtpSender.getCapabilities("video").codecs if c.mimeType == "video/H264"]
            peer.getTransceivers()[0].setCodecPreferences(h264)
            await peer.setLocalDescription(await peer.createOffer())
            candidates, lines, mline = [], [], -1
            for line in peer.localDescription.sdp.splitlines():
                if line.startswith("m="):
                    mline += 1
                if line.startswith("a=candidate:"):
                    candidates.append(dict(to=self.target, type="ice", candidate=line[2:], sdpMLineIndex=mline))
                elif line != "a=end-of-candidates":
                    lines.append(line)
            assert candidates, "Lokaler ICE-Kandidat fehlt."
            offer = "\r\n".join(lines)+"\r\n"
            assert "H264/90000" in offer and "VP8/90000" not in offer
            self.codec = "video/H264"
            async with connect(self.url, open_timeout=5) as ws:
                await ws.send(json.dumps(dict(type="register", id="pcA")))
                # Exercise the existing Jetson string-candidate protocol, including early ICE.
                await ws.send(json.dumps(candidates[0]))
                await ws.send(json.dumps(dict(to=self.target, type="offer", sdp=offer)))
                for candidate in candidates[1:]:
                    await ws.send(json.dumps(candidate))
                async for raw in ws:
                    data = json.loads(raw)
                    if data.get("type") == "answer":
                        await peer.setRemoteDescription(RTCSessionDescription(sdp=data["sdp"], type="answer"))
                    elif data.get("type") == "ice":
                        await peer.addIceCandidate(parse_candidate(data))
                        self.remote_ice_received += 1
        finally:
            await peer.close()


def run_test(app, widget, save=True):
    node = shutil.which("node") or str(Path.home()/".local/bin/node")
    script = BASE.parent/"signaling_server/signaling_server.js"
    server = subprocess.Popen([node, str(script)], env=dict(os.environ, HOST="127.0.0.1", PORT="0"),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    receiver = sender = None
    try:
        if not select.select([server.stdout], [], [], 5)[0]:
            raise RuntimeError("Lokaler Test-Signaling-Server startet nicht.")
        line = server.stdout.readline().decode()
        match = re.search(r"ws://127\.0\.0\.1:(\d+)", line)
        if not match:
            raise RuntimeError("Test-Signaling-Server: "+line)
        url = "ws://127.0.0.1:"+match.group(1)
        receiver = DirectWebRTCReceiver(widget.store, url)
        widget.attach_camera(receiver)

        def wait_for(predicate, timeout=12):
            deadline = time.monotonic()+timeout
            while not predicate() and time.monotonic() < deadline:
                app.processEvents()
                if sender and sender.error:
                    raise RuntimeError("Synthetischer Sender: "+sender.error)
                time.sleep(.005)
            app.processEvents()
            if not predicate():
                events = widget.store.diagnostics.since(0)[-8:]
                raise RuntimeError("WebRTC-Test-Zeitlimit: "+json.dumps(events))

        wait_for(lambda: widget.store.status()["camera"]["state"] == "waiting")
        sender = SyntheticSender(url)
        sender.start()
        wait_for(lambda: widget.processed_total >= 30)
        before_hidden = widget.processed_total
        widget.hide()
        wait_for(lambda: widget.processed_total >= before_hidden+25)
        hidden_frames = widget.processed_total-before_hidden
        widget.show()
        app.processEvents()
        first_stream = widget.active_stream
        sender.close()
        wait_for(lambda: widget.stream_stale, timeout=4)
        if widget.trajectory_points[-1] is not None:
            raise RuntimeError("Aktueller Kartenpunkt bleibt nach Senderstopp stehen.")
        sender = SyntheticSender(url)
        sender.start()
        wait_for(lambda: widget.active_stream != first_stream and not widget.stream_stale)
        wait_for(lambda: len(widget.classic_frame_records) >= before_hidden+hidden_frames+45)
        if sender.codec != "video/H264" or not widget.classic_measurements:
            raise RuntimeError("H.264 oder bestaetigte Messpunkte fehlen.")
        if not sender.remote_ice_received:
            raise RuntimeError("Separate Empfaenger-ICE-Nachrichten fehlen.")
        records = list(widget.classic_frame_records)
        measurements = list(widget.classic_measurements)
        if any(row["source_kind"] != "jetson_webrtc_direct" or row["time_kind"] != "webrtc_rtp_presentation_time" for row in records):
            raise RuntimeError("WebRTC-Quellen- oder Zeitkennzeichnung ist falsch.")
        if widget.connect_button.text() != "Empfang stoppen":
            raise RuntimeError("Nach Wiederanlauf bleibt der Empfangsknopf im Fehlerzustand.")
        widget.update_map_view(force=True)
        widget.refresh_metrics(time.monotonic())
        summary = dict(input="synthetic images over actual H.264, WebRTC, existing Node signaling and Qt analysis",
            source_kind="jetson_webrtc_direct", codec=sender.codec, processed=widget.processed_total,
            measurements=len(measurements), frames_while_window_hidden=hidden_frames,
            sender_restart_new_stream=widget.active_stream != first_stream,
            stale_stream_removes_current_point=True, early_string_ice_tested=True,
            separate_receiver_ice_received=sender.remote_ice_received,
            bridge=widget.store.status(), limitations="No Jetson hardware, GStreamer 1.14 sender, Tailscale/mobile link, real target accuracy or capture latency tested.")
        if save:
            output = BASE/"test_results/direct_jetson_webrtc"
            output.mkdir(parents=True, exist_ok=True)
            widget.grab().save(str(output/"live_gui.png"))
            write_csv(output/"frames.csv", records)
            write_csv(output/"measurements.csv", measurements)
            (output/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
        return summary
    finally:
        if sender:
            sender.close()
        if receiver:
            receiver.close()
            receiver.thread.join(3)
        server.terminate()
        try:
            server.wait(timeout=3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        server.stdout.close()
