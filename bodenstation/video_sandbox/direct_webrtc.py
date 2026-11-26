"""Receive the existing Jetson WebRTC protocol without any browser or Qt work in the reader."""

import asyncio
import json
import logging
import math
import re
import threading
import time
import uuid
from urllib.parse import urlsplit

import cv2
from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError
from aiortc.sdp import candidate_from_sdp
from websockets.asyncio.client import connect


def parse_candidate(data):
    text, index = data.get("candidate"), data.get("sdpMLineIndex")
    if not isinstance(text, str) or not text:
        return None
    if len(text) > 4096 or isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 32:
        raise ValueError("Ungueltiger ICE-Kandidat.")
    candidate = candidate_from_sdp(text.removeprefix("candidate:"))
    candidate.sdpMLineIndex = index
    return candidate


def split_answer_ice(sdp):
    """GStreamer 1.14 needs explicit ICE messages instead of candidates inside SDP."""
    lines, candidates = [], []
    mline = -1
    for line in sdp.splitlines():
        if line.startswith("m="):
            mline += 1
        if line.startswith("a=candidate:"):
            if mline < 0:
                raise ValueError("ICE-Kandidat ohne Medienabschnitt.")
            data = dict(candidate=line[2:],sdpMLineIndex=mline)
            parse_candidate(data)
            candidates.append(data)
        elif line != "a=end-of-candidates":
            lines.append(line)
    return "\r\n".join(lines)+"\r\n", candidates


def prefer_dtls_server(answer, offer_sdp):
    """Answer actpass offers as DTLS server using our existing ECDSA certificate.

    Old GStreamer uses an RSA certificate when acting as DTLS server, while
    aiortc 1.13's client cipher list only offers ECDSA authentication.
    Role negotiation avoids changing cipher/security policy or fingerprints.
    """
    offer_sections = offer_sdp.split("\nm=")
    answer_sections = answer.sdp.split("\nm=")
    for index in range(1,min(len(offer_sections),len(answer_sections))):
        if "a=setup:actpass" in offer_sections[index]:
            answer_sections[index] = answer_sections[index].replace("a=setup:active", "a=setup:passive")
    return RTCSessionDescription(sdp="\nm=".join(answer_sections), type=answer.type)


class DTLSDiagnostics(logging.Handler):
    def __init__(self, diagnostics):
        super().__init__()
        self.diagnostics = diagnostics

    def emit(self, record):
        message = record.getMessage()
        if "DTLS handshake" in message:
            self.diagnostics.record("WEBRTC_DTLS", message,
                                    "ERROR" if "failed" in message else "INFO")


class WebRTCSession:
    def __init__(self, store, send, sender_id="pcA", target_fps=20, peer_factory=None):
        self.store, self.send, self.sender_id, self.target_fps = store, send, sender_id, target_fps
        self.peer_factory = peer_factory or (lambda: RTCPeerConnection(RTCConfiguration(iceServers=[])))
        self.peer = None
        self.pending_ice = []
        self.readers = set()
        self.dtls_handler = None
        self.dtls_log_level = None

    async def accept(self, data):
        if not isinstance(data, dict):
            raise ValueError("Ungueltige Signaling-Nachricht.")
        kind = data.get("type")
        if kind == "offer":
            sdp = data.get("sdp")
            if not isinstance(sdp, str) or not sdp or len(sdp) > 262144:
                raise ValueError("Videobeschreibung fehlt oder ist zu gross.")
            early = self.pending_ice if self.peer is None else []
            await self.close()
            self.pending_ice = []
            peer = self.peer_factory()
            self.peer = peer
            logger = logging.getLogger("aiortc.rtcdtlstransport")
            self.dtls_log_level = logger.level
            self.dtls_handler = DTLSDiagnostics(self.store.diagnostics)
            logger.addHandler(self.dtls_handler)
            logger.setLevel(logging.DEBUG)
            self.store.camera_state("connecting")
            self.store.transport_report(connection_state="new", decoded_frames=0, skipped_media_clock=0,
                                        last_media_time_seconds=None, packets_received=None, packets_lost=None)
            self.store.diagnostics.record("WEBRTC_OFFER", "Jetson-Angebot empfangen; direkte Videoverbindung wird ausgehandelt.")

            @peer.on("track")
            def track_received(track):
                if track.kind != "video" or self.peer is not peer:
                    track.stop()
                    return
                if self.readers:
                    track.stop()
                    self.store.diagnostics.record("WEBRTC_EXTRA_TRACK", "Zusaetzlichen Videotrack ignoriert.", "WARNING")
                    return
                task = asyncio.create_task(self.read_video(peer, track))
                self.readers.add(task)
                task.add_done_callback(self.readers.discard)

            @peer.on("connectionstatechange")
            async def connection_changed():
                if self.peer is not peer:
                    return
                state = peer.connectionState
                self.store.transport_report(connection_state=state)
                self.store.diagnostics.record("WEBRTC_STATE", "Direkte WebRTC-Verbindung: "+state, connection_state=state)
                if state == "failed":
                    self.store.camera_state("error", "WebRTC-Verbindung fehlgeschlagen. Tailscale pruefen; Empfang und danach Jetson-Sender neu starten.")

            @peer.on("iceconnectionstatechange")
            async def ice_changed():
                if self.peer is peer:
                    state = peer.iceConnectionState
                    self.store.transport_report(ice_connection_state=state)
                    self.store.diagnostics.record("WEBRTC_ICE_STATE", "Direkte ICE-Verbindung: "+state, ice_connection_state=state)

            await peer.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="offer"))
            for candidate in early:
                await peer.addIceCandidate(candidate)
            answer = await peer.createAnswer()
            answer = prefer_dtls_server(answer,sdp)
            await peer.setLocalDescription(answer)
            answer_sdp, candidates = split_answer_ice(peer.localDescription.sdp)
            await self.send(dict(to=self.sender_id, type="answer", sdp=answer_sdp))
            for candidate in candidates:
                await self.send(dict(to=self.sender_id, type="ice", **candidate))
            self.store.diagnostics.record("WEBRTC_ANSWER", "Videoantwort an Jetson gesendet. Warte auf dekodierte Bilder.")
            self.store.diagnostics.record("WEBRTC_LOCAL_ICE", "Verbindungsadressen separat an Jetson gesendet (GStreamer-1.14-Kompatibilitaet).",
                                          candidates_sent=len(candidates))
            self.store.diagnostics.record("WEBRTC_DTLS_ROLE", "DTLS-Antwortrolle fuer Jetson ausgehandelt.",
                                          setup_roles=[line for line in answer_sdp.splitlines() if line.startswith("a=setup:")])
        elif kind == "ice":
            candidate = parse_candidate(data)
            if candidate is None:
                return
            if self.peer and self.peer.remoteDescription:
                await self.peer.addIceCandidate(candidate)
                self.store.diagnostics.record("WEBRTC_REMOTE_ICE", "Jetson-Verbindungsadresse angewendet.",
                                              candidate_type=candidate.type, address=candidate.ip, port=candidate.port)
            elif len(self.pending_ice) < 128:
                self.pending_ice.append(candidate)
            else:
                raise ValueError("Zu viele ICE-Kandidaten vor dem Videoangebot.")
        elif kind == "error":
            raise ValueError("Signaling-Server meldet einen Fehler: "+str(data.get("error", "unbekannt"))[:240])

    async def read_video(self, peer, track):
        stream = "webrtc-"+uuid.uuid4().hex
        index, decoded, dropped_clock = -1, 0, 0
        next_sample, last_media = float("-inf"), -1.
        last_metrics = time.monotonic()
        try:
            while self.peer is peer and self.store.status()["enabled"]:
                frame = await track.recv()
                received_at = time.monotonic()
                if self.peer is not peer or not self.store.status()["enabled"]:
                    break
                index += 1
                decoded += 1
                recorder = getattr(self.store, "flight_recorder", None)
                if recorder is not None:
                    recorder.submit(frame, stream, index, received_at)
                media_time = frame.time
                if media_time is None or not math.isfinite(media_time) or media_time < 0 or media_time <= last_media:
                    dropped_clock += 1
                    self.store.diagnostics.record("WEBRTC_CLOCK_SKIPPED", "Videobild ohne neue gueltige RTP-Praesentationszeit ausgelassen.",
                        "WARNING", throttle="webrtc_clock", frame_index=index)
                    continue
                self.store.transport_report(decoded_frames=decoded, skipped_media_clock=dropped_clock, last_media_time_seconds=media_time)
                if received_at < next_sample:
                    continue
                interval = 1/self.target_fps
                next_sample = received_at+interval if received_at-next_sample > interval else next_sample+interval
                # Drain decoded frames continuously; convert only samples selected for analysis.
                # Serialize PyAV VideoFrame.to_ndarray with FlightImageArchive's writer thread
                # because concurrent reformatting on the same AVFrame can crash libswscale.
                frame_lock = getattr(recorder, "frame_lock", None)
                if frame_lock is not None:
                    with frame_lock:
                        image = frame.to_ndarray(format="bgr24")
                else:
                    image = frame.to_ndarray(format="bgr24")
                height, width = image.shape[:2]
                scale = min(1, 640/width, 480/height)
                if scale < 1:
                    image = cv2.resize(image, (max(1, round(width*scale)), max(1, round(height*scale))), interpolation=cv2.INTER_AREA)
                self.store.accept_webrtc(image, stream, index, media_time, received_at, frame.pts, str(frame.time_base))
                last_media = media_time
                self.store.camera_state("running")
                if decoded == 1:
                    self.store.diagnostics.record("WEBRTC_VIDEO", "Erstes Videobild direkt dekodiert. Browser ist nicht beteiligt.",
                        source_kind="jetson_webrtc_direct", width=width, height=height)
                if received_at-last_metrics >= 5:
                    last_metrics = received_at
                    stats = await peer.getStats()
                    inbound = [s for s in stats.values() if s.type == "inbound-rtp" and s.kind == "video"]
                    values = dict(decoded_frames=decoded, packets_received=sum(s.packetsReceived for s in inbound),
                                  packets_lost=sum(s.packetsLost for s in inbound))
                    self.store.transport_report(**values)
                    self.store.diagnostics.record("WEBRTC_METRICS", "Direkter Videoempfang: Dekodierung und RTP-Zaehler.", **values)
        except asyncio.CancelledError:
            raise
        except MediaStreamError:
            if self.peer is peer and self.store.status()["enabled"]:
                self.store.camera_state("error", "Videotrack beendet. Jetson-Sender pruefen und neu starten.")
                self.store.diagnostics.record("WEBRTC_TRACK_ENDED", "Videotrack beendet; warte auf ein neues Senderangebot.", "WARNING")
        except Exception as exc:
            if self.peer is peer and self.store.status()["enabled"]:
                self.store.camera_state("error", str(exc))
                self.store.diagnostics.record("WEBRTC_VIDEO_ERROR", "Direkte Videodekodierung: "+str(exc), "ERROR")

    async def close(self):
        peer, self.peer = self.peer, None
        tasks, self.readers = list(self.readers), set()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if peer:
            await peer.close()
        if self.dtls_handler:
            logger = logging.getLogger("aiortc.rtcdtlstransport")
            logger.removeHandler(self.dtls_handler)
            logger.setLevel(self.dtls_log_level)
            self.dtls_handler = None
        self.pending_ice = []


class DirectWebRTCReceiver:
    def __init__(self, store, signaling_url="ws://127.0.0.1:8080", receiver_id="pcB-direct", sender_id="pcA", target_fps=20):
        address = urlsplit(signaling_url)
        if address.scheme not in {"ws", "wss"} or not address.hostname or address.username or address.password:
            raise ValueError("Ungueltige Signaling-Adresse.")
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in (receiver_id, sender_id)) or receiver_id == sender_id:
            raise ValueError("Zwei unterschiedliche gueltige Geraete-IDs erforderlich.")
        if store.input_mode != "jetson-webrtc" or not 1 <= target_fps <= 30:
            raise ValueError("Ungueltiger Eingang oder Zielbildrate fuer direkten Empfang.")
        self.store, self.signaling_url, self.receiver_id, self.sender_id = store, signaling_url, receiver_id, sender_id
        self.target_fps = target_fps
        self.store.transport_report(receiver_id=receiver_id, sender_id=sender_id, target_fps=target_fps)
        self.thread = self.loop = self.task = None
        self.cancel = threading.Event()
        self.lock = threading.Lock()

    def start(self):
        if self.thread and self.thread.is_alive():
            self.store.diagnostics.record("WEBRTC_BUSY", "Voriger Empfang wird noch beendet. Kurz warten und erneut starten.", "WARNING")
            return False
        self.cancel = threading.Event()
        self.store.camera_state("opening")
        self.thread = threading.Thread(target=self.run, name="jetson-webrtc", daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self.cancel.set()
        with self.lock:
            loop, task = self.loop, self.task
        if loop and task:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass

    def close(self):
        self.stop()
        if self.thread:
            self.thread.join(timeout=.2)

    def run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        with self.lock:
            self.loop, self.task = loop, loop.create_task(self.receive())
        if self.cancel.is_set():
            self.task.cancel()
        try:
            loop.run_until_complete(self.task)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.store.camera_state("error", str(exc))
            self.store.diagnostics.record("WEBRTC_ERROR", str(exc), "ERROR")
        finally:
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.close()
            with self.lock:
                self.loop = self.task = None
            if self.cancel.is_set():
                self.store.camera_state("stopped")
            self.store.diagnostics.record("WEBRTC_CLOSED", "Direkter Jetson-Empfang beendet.")

    async def receive(self):
        retry = 1
        while not self.cancel.is_set():
            session = None
            try:
                self.store.camera_state("opening")
                async with connect(self.signaling_url, open_timeout=5, max_size=300000, max_queue=32) as ws:
                    await ws.send(json.dumps(dict(type="register", id=self.receiver_id)))
                    pong = await ws.ping()
                    await asyncio.wait_for(pong, 3)
                    session = WebRTCSession(self.store, lambda data: ws.send(json.dumps(data)), self.sender_id, self.target_fps)
                    retry = 1
                    self.store.camera_state("waiting")
                    self.store.diagnostics.record("WEBRTC_SIGNALING_READY", "Direkter Empfang bereit. Jetzt Jetson-Sender mit RECEIVER_ID="+self.receiver_id+" starten.", receiver_id=self.receiver_id)
                    async for raw in ws:
                        try:
                            await session.accept(json.loads(raw))
                        except (ValueError, KeyError, TypeError, AssertionError) as exc:
                            self.store.diagnostics.record("WEBRTC_SIGNALING_INVALID", str(exc), "WARNING", throttle="invalid_signaling")
                    raise ConnectionError("Signaling-Server hat die Verbindung beendet.")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.store.camera_state("error", "Signaling unterbrochen/nicht erreichbar. Server auf Port 8080 pruefen. Nach Wiederverbindung Jetson-Sender neu starten.")
                self.store.diagnostics.record("WEBRTC_SIGNALING_RETRY", "Signaling: "+str(exc)+"; neuer Versuch folgt.", "WARNING", retry_seconds=retry)
            finally:
                if session:
                    await session.close()
            if not self.cancel.is_set():
                await asyncio.sleep(retry)
                retry = min(5, retry*2)
