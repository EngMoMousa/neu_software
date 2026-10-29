"""Loopback-only, bounded browser-frame input. No sender capture clock is implied."""

import base64
from dataclasses import dataclass
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import re
import threading
import time
from collections import deque

import cv2
import numpy as np

ALLOWED_ORIGINS = {"http://127.0.0.1:8081", "http://localhost:8081"}
MAX_BODY = 600000


@dataclass
class LivePacket:
    frame: object
    stream_id: str
    frame_index: int
    media_time_seconds: float
    presented_frames: object
    received_monotonic: float
    jpeg_sha256: str
    encode_age_ms: float


class LatestFrames:
    def __init__(self):
        self.lock = threading.Lock()
        self.enabled = True
        self.latest = None
        self.stream_id = None
        self.retired = set()
        self.last_index = -1
        self.last_time = -1.
        self.accepted = self.overwritten = self.expired = 0
        self.last_received = None
        self.last_gap = None
        self.received_at = deque(maxlen=180)

    def accept(self, data):
        if not isinstance(data, dict):
            raise ValueError("Bildnachricht fehlt.")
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
                            hashlib.sha256(raw).hexdigest(), float(age))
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
            if index <= self.last_index or stamp <= self.last_time:
                raise ValueError("Bildzaehler und Browserzeit muessen streng ansteigen.")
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
                return None
            return packet

    def enable(self, value):
        with self.lock:
            self.enabled = value
            self.latest = None

    def status(self):
        with self.lock:
            now = time.monotonic()
            while self.received_at and now-self.received_at[0] > 2:
                self.received_at.popleft()
            rate = (len(self.received_at)-1)/(self.received_at[-1]-self.received_at[0]) if len(self.received_at) > 1 and now-self.received_at[-1] < .8 else 0.
            return dict(enabled=self.enabled, accepted=self.accepted, overwritten=self.overwritten,
                        expired=self.expired, pending=int(self.latest is not None),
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

        def do_OPTIONS(self):
            if self.headers.get("Origin") not in ALLOWED_ORIGINS or self.path != "/frame":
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
            if self.path != "/frame" or self.headers.get("Origin") not in ALLOWED_ORIGINS:
                self.reply(403, {"error": "Nur die lokale Empfangsseite darf Bilder senden."})
                return
            if self.headers.get_content_type() != "application/json":
                self.reply(415, {"error": "JSON erwartet."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    self.reply(413, {"error": "Bildnachricht ist zu gross oder leer."})
                    return
                self.connection.settimeout(3)
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ValueError("Unvollstaendige Bildnachricht.")
                packet = store.accept(json.loads(body))
                self.reply(202, {"accepted": True, "frame_index": packet.frame_index})
            except (ValueError, OSError) as exc:
                self.reply(400, {"error": str(exc)})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
