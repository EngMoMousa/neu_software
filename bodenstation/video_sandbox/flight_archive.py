"""Bounded, asynchronous archive of every decoded receiver frame, not GUI samples."""

from collections import deque
import csv
from datetime import datetime
import hashlib
import json
import logging
from pathlib import Path
import shutil
import threading
import time
import uuid
from zoneinfo import ZoneInfo

import cv2

from live_logging import LiveDiagnostics


def wall_time():
    return datetime.now(ZoneInfo("Europe/Berlin")).isoformat(timespec="milliseconds")


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


class FlightDiagnostics(LiveDiagnostics):
    """Keep the entire flight log; the normal UI ring buffer remains bounded."""
    def __init__(self, path):
        super().__init__(path)
        self.handler.close()
        self.handler = logging.FileHandler(self.path, encoding="utf-8")
        self.handler.setFormatter(logging.Formatter("%(message)s"))


class FlightSession:
    def __init__(self, root, queue_size=120, min_free_bytes=512 * 1024**2):
        root = Path(root).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%Y%m%d_%H%M%S")
        self.path = root / (stamp + "_" + uuid.uuid4().hex[:8])
        self.path.mkdir()
        for name in ("frames", "videos", "karten", "logs", "konfiguration"):
            (self.path / name).mkdir()
        self.lock = threading.RLock()
        self.started = wall_time()
        self.ended = None
        self.errors = []
        self.maps = []
        self.closed = False
        self.diagnostics = FlightDiagnostics(self.path / "logs/live_analysis.jsonl")
        self.recorder = FrameArchive(self, queue_size, min_free_bytes)
        (self.path / "NICHT_ABGESCHLOSSEN.txt").write_text(
            "Sitzung läuft oder wurde nicht vollständig beendet. Bereits geschriebene PNGs bleiben lesbar.\n", encoding="utf-8")
        (self.path / "LESEN.txt").write_text(
            "PNG-Dateien: alle hier gespeicherten, am Mac dekodierten Bilder ohne Overlay und ohne Größenänderung.\n"
            "frames.csv: Quellindex, RTP-Zeit, Empfangszeit, Abmessungen und SHA-256 je PNG.\n"
            "AVI-Dateien: zusätzliche MJPEG-Ansicht in Abschnitten, nominell 30 Bilder/s; keine exakte Echtzeitwiedergabe.\n"
            "Für zeitliche Auswertung gelten frames.csv und RTP-Zeiten, nicht die AVI-Abspieldauer.\n"
            "Kartenstände: eigene Exportordner in karten/. Jeder neue Start erzeugt einen neuen Sitzungsordner.\n"
            "Nicht am Mac angekommene Bilder, Original-Sensordaten und Jetson-/Flugsteuerungslogs sind nicht enthalten.\n"
            "Bei Absturz bleiben fertige PNGs und frühere Kartenstände; jüngste Warteschlangenbilder können fehlen.\n"
            "session.json nennt Zähler, Speicherfehler und Abschlusszustand.\n", encoding="utf-8")
        self.checkpoint()
        self.recorder.start()
        self.diagnostics.record("FLIGHT_ARCHIVE_STARTED", "Flugaufzeichnung bereit: " + str(self.path))

    def provenance(self, options, profile_path):
        base = Path(__file__).parent
        profile_path = Path(profile_path)
        shutil.copyfile(profile_path, self.path / "konfiguration/field_profile.json")
        names = ("flight_archive.py", "flight_mapping.py", "direct_webrtc.py", "field_mapping.py",
                 "live_field_mapping.py", "run_live_analysis.py")
        atomic_json(self.path / "konfiguration/version.json", dict(
            options=options, code_sha256={name: hashlib.sha256((base / name).read_bytes()).hexdigest() for name in names},
            profile_sha256=hashlib.sha256(profile_path.read_bytes()).hexdigest()))

    def error(self, message):
        with self.lock:
            if message not in self.errors:
                self.errors.append(message)
        self.diagnostics.record("FLIGHT_ARCHIVE_ERROR", message, "ERROR", throttle="flight_error")

    def map_saved(self, path, reason):
        with self.lock:
            self.maps.append(dict(path=str(Path(path).relative_to(self.path)), reason=reason, time=wall_time()))
        self.diagnostics.record("FLIGHT_MAP_SAVED", "Kartenstand gespeichert: " + str(path), reason=reason)
        self.checkpoint()

    def status(self):
        with self.lock:
            capture = self.recorder.status()
            return dict(schema_version=1, directory=str(self.path), started=self.started, ended=self.ended,
                        finalized=self.closed, capture=capture, maps=list(self.maps), errors=list(self.errors),
                        all_decoded_frames_saved=(self.closed and capture["received"] > 0 and
                            capture["received"] == capture["written"] and not capture["dropped"] and not capture["failed"]),
                        scope="Mac decoded WebRTC frames; not guaranteed sensor frames, link delivery or Jetson logs.")

    def checkpoint(self):
        with self.lock:
            atomic_json(self.path / "session.json", self.status())

    def close(self, receiver_status=None):
        if self.closed:
            return
        self.recorder.close()
        if self.recorder.thread.is_alive():
            self.error("Bildarchiv konnte noch nicht vollständig beendet werden; Sitzung bleibt unvollständig.")
            self.checkpoint()
            return
        self.ended = wall_time()
        self.closed = True
        self.diagnostics.record("FLIGHT_ARCHIVE_CLOSED", "Flugarchiv beendet.", **self.recorder.status())
        try:
            self.diagnostics.export(self.path / "logs/diagnose.zip", dict(archive=self.status(), receiver=receiver_status))
            self.checkpoint()
            (self.path / "NICHT_ABGESCHLOSSEN.txt").unlink(missing_ok=True)
        except OSError as exc:
            self.error("Abschlussdateien: " + str(exc))
            self.closed = False
            self.checkpoint()


class FrameArchive:
    def __init__(self, session, queue_size, min_free_bytes):
        if queue_size < 1:
            raise ValueError("Bildwarteschlange muss mindestens ein Bild erlauben.")
        self.session = session
        self.limit = queue_size
        self.min_free_bytes = min_free_bytes
        self.condition = threading.Condition()
        self.frame_lock = threading.Lock()
        self.pending = deque()
        self.stopping = False
        self.received = self.written = self.dropped = self.failed = 0
        self.video = None
        self.video_key = None
        self.video_count = 0
        self.segment = 0
        self.last_checkpoint = 0.
        self.last_disk_check = 0.
        self.disk_ok = True
        self.thread = threading.Thread(target=self.run, name="flight-image-archive", daemon=True)

    def start(self):
        self.thread.start()

    def status(self):
        with self.condition:
            return dict(received=self.received, written=self.written, dropped=self.dropped,
                        failed=self.failed, queued=len(self.pending), writer_alive=self.thread.is_alive())

    def submit(self, frame, stream, index, received_at):
        # Keep AVFrame references; conversion/compression/disk work happens in the writer.
        # The network reader never waits for disk or an unbounded queue.
        with self.condition:
            number = self.received
            self.received += 1
            accepted = not self.stopping and len(self.pending) < self.limit
            if accepted:
                self.pending.append((number, frame, stream, index, received_at, wall_time()))
                self.condition.notify()
            else:
                self.dropped += 1
        if not accepted:
            self.session.error("Aufzeichnungswarteschlange voll oder beendet: Bilder fehlen im Archiv; Zähler in session.json prüfen.")
        return accepted

    def write_frame(self, item, writer, output):
        number, frame, stream, index, received_at, received_wall = item
        now = time.monotonic()
        if now - self.last_disk_check >= 1:
            self.last_disk_check = now
            self.disk_ok = shutil.disk_usage(self.session.path).free >= self.min_free_bytes
        if not self.disk_ok:
            raise OSError("Zu wenig freier Speicher für die Flugaufzeichnung (Reserve 512 MiB).")
        with self.frame_lock:
            image = frame.to_ndarray(format="bgr24")
        height, width = image.shape[:2]
        # Prefer throughput over size during flight; PNG remains lossless.
        ok, encoded = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 0])
        if not ok:
            raise OSError("PNG-Kodierung fehlgeschlagen.")
        relative = f"frames/{number:09d}.png"
        path = self.session.path / relative
        temporary = path.with_suffix(".png.tmp")
        temporary.write_bytes(encoded.tobytes())
        temporary.replace(path)
        media_time = frame.time
        writer.writerow(dict(number=number, stream_id=stream, source_frame_index=index,
            source_pts=frame.pts, source_time_base=str(frame.time_base), media_time_seconds=media_time,
            received_monotonic=received_at, received_wall=received_wall, width=width, height=height,
            path=relative, sha256=hashlib.sha256(encoded).hexdigest()))
        output.flush()
        with self.condition:
            self.written += 1
        # PNGs are the authoritative lossless record; AVI is a convenience copy.
        try:
            key = (stream, width, height)
            if key != self.video_key or self.video_count >= 300:
                if self.video:
                    self.video.release()
                self.segment += 1
                self.video_key, self.video_count = key, 0
                self.video = cv2.VideoWriter(str(self.session.path / f"videos/empfang_{self.segment:04d}.avi"),
                    cv2.VideoWriter_fourcc(*"MJPG"), 30., (width, height))
                if not self.video.isOpened():
                    raise OSError("MJPEG-AVI konnte nicht geöffnet werden; PNG-Bilder werden weiter gespeichert.")
            self.video.write(image)
            self.video_count += 1
        except Exception as exc:
            self.session.error("Zusätzliches Vorschauvideo: " + str(exc))

    def run(self):
        fields = ("number", "stream_id", "source_frame_index", "source_pts", "source_time_base",
                  "media_time_seconds", "received_monotonic", "received_wall", "width", "height", "path", "sha256")
        try:
            with (self.session.path / "frames.csv").open("x", newline="", encoding="utf-8") as output:
                writer = csv.DictWriter(output, fieldnames=fields)
                writer.writeheader()
                output.flush()
                while True:
                    with self.condition:
                        self.condition.wait_for(lambda: self.pending or self.stopping)
                        if not self.pending:
                            break
                        item = self.pending.popleft()
                    try:
                        self.write_frame(item, writer, output)
                    except Exception as exc:
                        with self.condition:
                            self.failed += 1
                        self.session.error("Bildspeicherung fehlgeschlagen: " + str(exc))
                    if time.monotonic() - self.last_checkpoint >= 1:
                        self.last_checkpoint = time.monotonic()
                        try:
                            self.session.checkpoint()
                        except OSError as exc:
                            self.session.error("Sitzungsstatus konnte nicht gesichert werden: " + str(exc))
        except Exception as exc:
            self.session.error("Bildarchiv-Thread: " + str(exc))
            with self.condition:
                self.stopping = True
                self.failed += len(self.pending)
                self.pending.clear()
        finally:
            if self.video:
                self.video.release()

    def close(self):
        with self.condition:
            self.stopping = True
            self.condition.notify_all()
        self.thread.join(timeout=30)
