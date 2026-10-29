"""Bounded structured diagnostics shared by HTTP threads and the Qt UI."""

from collections import deque
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading
import time
import zipfile
from zoneinfo import ZoneInfo


class LiveDiagnostics:
    def __init__(self, path=None):
        self.lock = threading.Lock()
        self.events = deque(maxlen=1000)
        self.sequence = 0
        self.throttles = {}
        self.path = Path(path) if path else None
        self.handler = None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.handler = RotatingFileHandler(self.path, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
            self.handler.setFormatter(logging.Formatter("%(message)s"))

    def record(self, code, message, level="INFO", throttle=None, interval=5., **details):
        now = time.monotonic()
        with self.lock:
            if throttle:
                if now-self.throttles.get(throttle, float("-inf")) < interval:
                    return
                if throttle not in self.throttles and len(self.throttles) >= 256:
                    self.throttles.pop(next(iter(self.throttles)))
                self.throttles[throttle] = now
            self.sequence += 1
            event = dict(sequence=self.sequence,
                time=datetime.now(ZoneInfo("Europe/Berlin")).isoformat(timespec="milliseconds"),
                monotonic=round(now, 6), level=level, code=code, message=message, details=details)
            self.events.append(event)
            if self.handler:
                self.handler.emit(logging.LogRecord("live_analysis", logging.INFO, "", 0,
                    json.dumps(event, ensure_ascii=False, allow_nan=False), (), None))
            return event

    def since(self, sequence):
        with self.lock:
            return [event for event in self.events if event["sequence"] > sequence]

    def export(self, filename, status):
        # Serialize under the same lock as rotation, so a diagnostic bundle
        # cannot mix a rotated filename with the content of a different run.
        with self.lock, zipfile.ZipFile(filename, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("status.json", json.dumps(status, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
            archive.writestr("recent_events.jsonl", "".join(json.dumps(event, ensure_ascii=False, allow_nan=False)+"\n" for event in self.events))
            if self.path:
                for suffix in (".2", ".1", ""):
                    path = Path(str(self.path)+suffix)
                    if path.is_file():
                        archive.write(path, "session/"+path.name)

    def close(self):
        with self.lock:
            if self.handler:
                self.handler.close()
                self.handler = None


def diagnostic_hint(status):
    """Explain reported evidence, without pretending to know an unreported cause."""
    if not status["enabled"]:
        return "Analyse wurde im Analysefenster angehalten."
    if status.get("input_mode") == "jetson-webrtc":
        state = status.get("camera", {})
        if state.get("error"):
            return "Direkter Jetson-Empfang: "+state["error"]
        if state.get("state") == "waiting":
            receiver_id = status.get("transport", {}).get("receiver_id", "pcB-direct")
            return "Signaling bereit. Jetson-Sender mit RECEIVER_ID="+receiver_id+" starten."
        return "Direkter Jetson-Empfang wartet auf Videobilder. Signaling, Tailscale und Sender pruefen; nach Empfangsneustart auch den Sender neu starten."
    if status.get("input_mode") == "mac-camera":
        camera = status.get("camera", {})
        if camera.get("error"):
            return "Direkte Kamera: "+camera["error"]
        if camera.get("state") == "opening":
            return "Direkte Kamera wird geoeffnet. macOS-Kamerafreigabe fuer die startende Anwendung pruefen."
        return "Direkte Kamera liefert keine aktuellen Bilder. Kamera/Freigabe pruefen oder Analyse neu starten."
    browser = status.get("browser")
    if not browser:
        return "Keine Browserdiagnose empfangen. Browserseite aktualisieren und Analyse einschalten."
    if browser["report_age_seconds"] > 3:
        return f"Auch die Browserdiagnose fehlt seit {browser['report_age_seconds']:.1f} s; Browserseite, Skript oder Verbindung pruefen."
    if browser.get("matches_active_stream") is False:
        return "Browserdiagnose und letzter Bildstream gehoeren zu verschiedenen Streams; mehrere Empfangsseiten pruefen."
    if not browser.get("enabled"):
        return "Browser meldet: Analyse ist ausgeschaltet."
    if browser.get("last_error"):
        return "Browser meldet: "+browser["last_error"]
    if browser.get("visibility") == "hidden":
        agent = browser.get("browser_user_agent") or ""
        if "Code/" in agent and "Electron/" in agent:
            return "VS-Code-Browser meldet 'hidden'. Sein eigenes Browserfenster neben der Analyse sichtbar halten und die Empfangsseite aktiv lassen."
        return "Browser meldet eine ausgeblendete Seite; Video-Abtastung kann gedrosselt sein."
    if browser.get("phase") == "encoding":
        return "Browser wartet in der JPEG-Vorbereitung; Dauer steht im Browserbericht."
    if browser.get("phase") == "sending":
        return "Browser wartet auf die HTTP-Antwort der lokalen Analyse."
    return "Browserdiagnose kommt an, Bildstream stockt. Framezaehler, uebersprungene Zeitwerte und HTTP-Fehler im Diagnosebericht vergleichen."
