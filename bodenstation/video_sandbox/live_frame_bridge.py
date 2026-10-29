"""Bounded browser or direct-camera input; no hardware capture clock is implied."""

import base64
from dataclasses import dataclass
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import re
import threading
import time
from typing import Optional
from collections import deque

import cv2
import numpy as np
from live_logging import LiveDiagnostics

ALLOWED_ORIGINS = {"http://127.0.0.1:8081", "http://localhost:8081"}
MAX_BODY = 600000
MAX_DIAGNOSTIC_BODY = 12000
SUPPORTED_SOURCES = ("live_browser_webrtc", "browser_local_camera")


def validate_browser_report(data):
    if not isinstance(data, dict) or isinstance(data.get("schema_version"), bool) or data.get("schema_version") != 1:
        raise ValueError("Ungueltiges Browser-Diagnoseformat.")
    report = {"schema_version": 1}
    source = data.get("source_kind", "live_browser_webrtc")
    if not isinstance(source, str) or source not in SUPPORTED_SOURCES:
        raise ValueError("Ungueltige Diagnose-Bildquelle.")
    report["source_kind"] = source
    stream = data.get("stream_id")
    if stream is not None and (not isinstance(stream, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", stream)):
        raise ValueError("Ungueltige Diagnose-Streamkennung.")
    report["stream_id"] = stream
    for key in ("enabled", "video_paused"):
        if not isinstance(data.get(key), bool):
            raise ValueError("Ungueltiger Diagnose-Schalter: "+key)
        report[key] = data[key]
    for key, values in (("phase", {"off", "waiting", "encoding", "sending"}),
                        ("visibility", {"visible", "hidden", "unknown"}),
                        ("webrtc_state", {"new", "connecting", "connected", "disconnected", "failed", "closed", "unknown"})):
        if not isinstance(data.get(key), str) or data[key] not in values:
            raise ValueError("Ungueltiger Diagnose-Status: "+key)
        report[key] = data[key]
    numeric = ("target_fps", "sampled", "sent", "errors", "skipped_busy", "skipped_rate",
        "skipped_not_ready", "skipped_media_clock", "skipped_decoded_static", "skipped_no_counter",
        "presentation_callbacks", "watchdog_ticks", "decoded_frames", "webrtc_frames_decoded",
        "webrtc_bytes_received", "webrtc_packets_received", "webrtc_frames_received", "webrtc_frames_dropped",
        "webrtc_key_frames_decoded", "webrtc_nack_count", "webrtc_pli_count",
        "video_ready_state", "video_width", "video_height", "media_time_seconds",
        "last_sent_media_time_seconds", "last_sample_media_time_seconds", "last_presented_media_time_seconds",
        "last_success_age_ms", "in_flight_age_ms", "last_callback_age_ms", "encode_ms", "http_ms")
    for key in numeric:
        value = data.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 2**53-1):
            raise ValueError("Ungueltiger Diagnosewert: "+key)
        report[key] = value
    error = data.get("last_error")
    if error is not None and (not isinstance(error, str) or len(error) > 240):
        raise ValueError("Ungueltiger Diagnosefehler.")
    report["last_error"] = " ".join(error.split()) if error else None
    for key, values in (("frame_callback_api", {"rvfc", "raf"}), ("decode_counter_api", {"quality", "webkit", "none"})):
        value = data.get(key)
        if value is not None and (not isinstance(value, str) or value not in values):
            raise ValueError("Ungueltige Diagnose-API: "+key)
        report[key] = value
    browser = data.get("browser_user_agent")
    if browser is not None and (not isinstance(browser, str) or len(browser) > 240):
        raise ValueError("Ungueltige Browserkennung.")
    report["browser_user_agent"] = browser
    codec = data.get("webrtc_codec")
    if codec is not None and (not isinstance(codec, str) or not re.fullmatch(r"video/[A-Za-z0-9.+_-]{1,48}", codec)):
        raise ValueError("Ungueltige Codec-Diagnose.")
    report["webrtc_codec"] = codec
    return report


@dataclass
class LivePacket:
    frame: object
    stream_id: str
    frame_index: int
    media_time_seconds: float
    presented_frames: object
    received_monotonic: float
    jpeg_sha256: str
    encode_age_ms: Optional[float]
    source_kind: str = "live_browser_webrtc"
    frame_sha256: str = ""
    source_pts: Optional[int] = None
    source_time_base: Optional[str] = None


class LatestFrames:
    def __init__(self, diagnostics=None, input_mode="browser"):
        if input_mode not in {"browser", "mac-camera", "jetson-webrtc"}:
            raise ValueError("Unbekannter Kameraeingang.")
        self.input_mode = input_mode
        self.camera = {"state": "stopped", "error": None}
        self.transport = {}
        self.lock = threading.Lock()
        self.enabled = True
        self.latest = None
        self.stream_id = None
        self.source_kind = None
        self.retired = set()
        self.last_index = -1
        self.last_time = -1.
        self.accepted = self.overwritten = self.expired = 0
        self.last_received = None
        self.last_gap = None
        self.received_at = deque(maxlen=180)
        self.diagnostics = diagnostics or LiveDiagnostics()
        self.browser = None
        self.browser_report_at = None
        self.browser_state_key = None
        self.rejected = 0
        self.responses_aborted = 0
        self.ignored_browser_reports = 0

    def browser_report(self, data):
        report = validate_browser_report(data)
        state = tuple(report[key] for key in ("stream_id", "source_kind", "enabled", "visibility", "last_error", "webrtc_state", "video_paused", "video_ready_state"))
        with self.lock:
            ignored = self.input_mode != "browser" or (self.stream_id is not None and report["stream_id"] != self.stream_id)
            if ignored:
                self.ignored_browser_reports += 1
            else:
                changed = state != self.browser_state_key
                self.browser, self.browser_report_at = report, time.monotonic()
                self.browser_state_key = state
        if ignored:
            self.diagnostics.record("BROWSER_REPORT_IGNORED", "Diagnose einer anderen Empfangsseite ignoriert.",
                "WARNING", throttle="foreign_browser", stream_id=report["stream_id"], source_kind=report["source_kind"])
            return
        self.diagnostics.record("BROWSER_STATE" if changed else "BROWSER_METRICS",
            "Browserstatus geaendert" if changed else "Browser: Zaehler und Laufzeiten",
            level="WARNING" if report["last_error"] else "INFO",
            throttle=None if changed else "browser_metrics", **report)

    def reject(self, code, message, path="/frame"):
        with self.lock:
            self.rejected += 1
        self.diagnostics.record("HTTP_REJECT", message, "WARNING", throttle=("reject", code, message[:100]),
                                http_status=code, path=path[:100])

    def response_aborted(self):
        with self.lock:
            self.responses_aborted += 1
        self.diagnostics.record("HTTP_RESPONSE_ABORTED", "Client hat die Verbindung vor Ende der HTTP-Antwort geschlossen.",
                                "WARNING", throttle="response_aborted")

    def accept(self, data):
        if self.input_mode != "browser":
            name = "Direkte Mac-Kamera" if self.input_mode == "mac-camera" else "Direkter Jetson-Empfang"
            raise ValueError(name+" ist aktiv; Browserbilder werden nicht angenommen.")
        if not isinstance(data, dict):
            raise ValueError("Bildnachricht fehlt.")
        source = data.get("source_kind", "live_browser_webrtc")
        if not isinstance(source, str) or source not in SUPPORTED_SOURCES:
            raise ValueError("Unbekannte Bildquelle.")
        stream = data.get("stream_id")
        if not isinstance(stream, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", stream):
            raise ValueError("Ungueltige Streamkennung.")
        index = data.get("frame_index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 2**53-1:
            raise ValueError("Ungueltiger Browser-Bildzaehler.")
        stamp, age = data.get("media_time_seconds"), data.get("encode_age_ms", 0.)
        for value in (stamp, age):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError("Ungueltige Browserzeit.")
        if age > 1000:
            raise ValueError("Browserbild ist vor dem Versand zu alt.")
        presented = data.get("presented_frames")
        if presented is not None and (isinstance(presented, bool) or not isinstance(presented, int) or presented < 0):
            raise ValueError("Ungueltiger Praesentationszaehler.")
        encoded = data.get("jpeg")
        if not isinstance(encoded, str) or len(encoded) > MAX_BODY:
            raise ValueError("JPEG-Daten fehlen oder sind zu gross.")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("Ungueltige JPEG-Kodierung.") from exc
        if not raw.startswith(b"\xff\xd8"):
            raise ValueError("JPEG-Bild erwartet.")
        frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if frame is None or frame.shape[1] > 640 or frame.shape[0] > 480:
            raise ValueError("Bild unlesbar oder groesser als 640 x 480.")
        packet = LivePacket(frame, stream, index, float(stamp), presented, time.monotonic(),
                            hashlib.sha256(raw).hexdigest(), float(age), source)
        return self._accept_packet(packet)

    def camera_state(self, state, error=None):
        with self.lock:
            self.camera = dict(state=state, error=error)

    def transport_report(self, **values):
        with self.lock:
            self.transport.update(values)

    def accept_webrtc(self, frame, stream, index, media_time, received_at, pts, time_base):
        if self.input_mode != "jetson-webrtc":
            raise ValueError("Direkter Jetson-Empfang ist nicht aktiv.")
        if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim != 3
                or frame.shape[2] != 3 or not 0 < frame.shape[1] <= 640 or not 0 < frame.shape[0] <= 480):
            raise ValueError("Ungueltiges dekodiertes Videobild.")
        if (not isinstance(stream, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", stream)
                or isinstance(index, bool) or not isinstance(index, int) or index < 0
                or not math.isfinite(media_time) or media_time < 0 or not math.isfinite(received_at)):
            raise ValueError("Ungueltige WebRTC-Bildkennung oder Medienzeit.")
        frame = np.ascontiguousarray(frame).copy()
        return self._accept_packet(LivePacket(frame, stream, index, media_time, None, received_at, "", None,
            "jetson_webrtc_direct", hashlib.sha256(frame.tobytes()).hexdigest(), pts, time_base))

    def accept_native(self, frame, stream, index, read_at, started_at):
        if self.input_mode != "mac-camera":
            raise ValueError("Direkter Kameraeingang ist nicht aktiv.")
        if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim != 3
                or frame.shape[2] != 3 or not 0 < frame.shape[1] <= 640 or not 0 < frame.shape[0] <= 480):
            raise ValueError("Ungueltiges natives Kamerabild.")
        if not isinstance(stream, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", stream):
            raise ValueError("Ungueltige Kamera-Streamkennung.")
        if (isinstance(index, bool) or not isinstance(index, int) or index < 0
                or not all(math.isfinite(x) for x in (read_at, started_at)) or read_at < started_at):
            raise ValueError("Ungueltiger Kamera-Bildzaehler oder Lesezeitpunkt.")
        frame = np.ascontiguousarray(frame).copy()
        packet = LivePacket(frame, stream, index, read_at-started_at, None, read_at, "", None,
                            "mac_camera_native", hashlib.sha256(frame.tobytes()).hexdigest())
        return self._accept_packet(packet)

    def _accept_packet(self, packet):
        stream, source, index, stamp = packet.stream_id, packet.source_kind, packet.frame_index, packet.media_time_seconds
        with self.lock:
            if not self.enabled:
                raise ValueError("Analyse wurde angehalten.")
            if stream in self.retired:
                raise ValueError("Verspaetetes Bild eines beendeten Streams.")
            if stream != self.stream_id:
                if self.stream_id is not None:
                    if len(self.retired) >= 128:
                        raise ValueError("Zu viele Streamwechsel; Analyse neu starten.")
                    self.retired.add(self.stream_id)
                self.stream_id, self.last_index, self.last_time = stream, -1, -1.
                self.source_kind = source
                if self.browser and self.browser["stream_id"] != stream:
                    self.browser = self.browser_report_at = self.browser_state_key = None
            elif source != self.source_kind:
                raise ValueError("Bildquelle darf nur mit neuer Streamkennung gewechselt werden.")
            if index <= self.last_index or stamp <= self.last_time:
                raise ValueError("Bildzaehler und Quellzeit muessen streng ansteigen.")
            if self.latest is not None:
                self.overwritten += 1
            self.latest = packet
            self.last_index, self.last_time = index, float(stamp)
            self.accepted += 1
            if self.last_received is not None:
                self.last_gap = packet.received_monotonic-self.last_received
            self.last_received = packet.received_monotonic
            self.received_at.append(packet.received_monotonic)
        return packet

    def take(self, max_age=.8):
        with self.lock:
            packet, self.latest = self.latest, None
            if packet is not None and time.monotonic()-packet.received_monotonic > max_age:
                self.expired += 1
                self.diagnostics.record("FRAME_EXPIRED", "Empfangenes Bild war vor der GUI-Verarbeitung zu alt.",
                    "WARNING", throttle="expired", frame_index=packet.frame_index,
                    age_ms=round((time.monotonic()-packet.received_monotonic)*1000, 1))
                return None
            return packet

    def enable(self, value):
        with self.lock:
            self.enabled = value
            self.latest = None
        self.diagnostics.record("ANALYSIS_ENABLED" if value else "ANALYSIS_DISABLED",
                                "Analyse nimmt Kamerabilder an." if value else "Analyse wurde im Analysefenster angehalten.")

    def status(self):
        with self.lock:
            now = time.monotonic()
            while self.received_at and now-self.received_at[0] > 2:
                self.received_at.popleft()
            rate = (len(self.received_at)-1)/(self.received_at[-1]-self.received_at[0]) if len(self.received_at) > 1 and now-self.received_at[-1] < .8 else 0.
            browser = dict(self.browser, report_age_seconds=round(now-self.browser_report_at, 3),
                matches_active_stream=None if self.stream_id is None else self.browser["stream_id"] == self.stream_id) if self.browser else None
            return dict(enabled=self.enabled, accepted=self.accepted, overwritten=self.overwritten,
                        supported_sources=list(SUPPORTED_SOURCES) if self.input_mode == "browser" else [], source_kind=self.source_kind,
                        input_mode=self.input_mode, camera=dict(self.camera), transport=dict(self.transport), ignored_browser_reports=self.ignored_browser_reports,
                        expired=self.expired, pending=int(self.latest is not None),
                        rejected=self.rejected, responses_aborted=self.responses_aborted, browser=browser,
                        last_frame_index=self.last_index, stream_id=self.stream_id,
                        receive_fps=round(rate, 2),
                        last_frame_age_seconds=None if self.last_received is None else
                        round(time.monotonic()-self.last_received, 3),
                        last_frame_gap_seconds=None if self.last_gap is None else round(self.last_gap, 3))


def start_bridge(store, port=8082):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, data):
            body = json.dumps(data).encode()
            try:
                self.send_response(code)
                origin = self.headers.get("Origin")
                if origin in ALLOWED_ORIGINS:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                store.response_aborted()

        def do_OPTIONS(self):
            if self.headers.get("Origin") not in ALLOWED_ORIGINS or self.path not in {"/frame", "/diagnostics"}:
                store.reject(403, "Browser-Ursprung fuer Preflight nicht freigegeben.", self.path)
                self.reply(403, {"error": "Herkunft nicht freigegeben."})
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            self.reply(200 if self.path == "/health" else 404,
                       store.status() if self.path == "/health" else {"error": "Unbekannter Pfad."})

        def do_POST(self):
            if self.path not in {"/frame", "/diagnostics"} or self.headers.get("Origin") not in ALLOWED_ORIGINS:
                store.reject(403, "HTTP-Anfrage stammt nicht von der lokalen Empfangsseite.", self.path)
                self.reply(403, {"error": "Nur die lokale Empfangsseite darf Bilder senden."})
                return
            if self.headers.get_content_type() != "application/json":
                store.reject(415, "HTTP-Anfrage enthaelt kein JSON.", self.path)
                self.reply(415, {"error": "JSON erwartet."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= (MAX_BODY if self.path == "/frame" else MAX_DIAGNOSTIC_BODY):
                    store.reject(413, "HTTP-Nachricht ist zu gross oder leer.", self.path)
                    self.reply(413, {"error": "Bildnachricht ist zu gross oder leer."})
                    return
                self.connection.settimeout(3)
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ValueError("Unvollstaendige Bildnachricht.")
                data = json.loads(body)
                if self.path == "/diagnostics":
                    store.browser_report(data)
                    self.reply(202, {"accepted": True})
                else:
                    packet = store.accept(data)
                    self.reply(202, {"accepted": True, "frame_index": packet.frame_index})
            except (ValueError, OSError) as exc:
                store.reject(400, str(exc)[:240], self.path)
                self.reply(400, {"error": str(exc)})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    store.diagnostics.record("BRIDGE_STARTED", "Lokale HTTP-Bruecke gestartet.", host="127.0.0.1", port=server.server_port)
    return server
