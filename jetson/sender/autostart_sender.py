"""Boot supervisor for the existing camera sender; compatible with Python 3.6."""

import argparse
from datetime import datetime
import fcntl
import math
import os
from pathlib import Path
import selectors
import signal
import socket
import subprocess
import threading
import time


def log(message):
    print("{} AUTOSTART: {}".format(datetime.now().isoformat(timespec="seconds"), message), flush=True)


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Wert muss positiv und endlich sein.")
    return number


class ConnectionState:
    def __init__(self, started, timeout):
        self.deadline = started + timeout
        self.connected = False
        self.failure = None

    def line(self, text):
        upper = text.upper()
        if "GSTREAMER ERROR:" in upper:
            self.failure = "Kamera-/GStreamer-Fehler"
        elif text.startswith(("ICE state:", "Peer connection state:")):
            if any(word in upper for word in ("DISCONNECTED", "FAILED", "CLOSED")):
                self.failure = "WebRTC-Verbindung unterbrochen"
            elif text.startswith("ICE state:") and any(word in upper for word in ("CONNECTED", "COMPLETED")):
                self.connected = True

    def retry_reason(self, now):
        if self.failure:
            return self.failure
        if not self.connected and now >= self.deadline:
            return "Empfänger fehlt oder Verbindungsaufbau überschreitet das Zeitlimit"
        return None


class SenderSupervisor:
    def __init__(self, directory, ground_ip="100.89.99.65", receiver_id="pcB-direct",
                 retry_seconds=5., connect_timeout=60., stop=None, command=None,
                 probe=None, camera_ready=None):
        self.directory = Path(directory).resolve()
        self.ground_ip = ground_ip
        self.receiver_id = receiver_id
        self.retry_seconds = retry_seconds
        self.connect_timeout = connect_timeout
        self.stop = stop or threading.Event()
        self.command = command or ["/bin/bash", str(self.directory / "start_browser_stream.sh")]
        self.probe = probe or self.probe_signaling
        self.camera_ready = camera_ready or (lambda: Path("/dev/video0").exists())
        self.child = None
        self.attempts = 0

    def probe_signaling(self):
        try:
            with socket.create_connection((self.ground_ip, 8080), timeout=3):
                return True
        except OSError:
            return False

    def run(self):
        while not self.stop.is_set():
            if not self.camera_ready():
                log("Warte auf USB-Kamera /dev/video0.")
            elif not self.probe():
                log("Warte auf Bodenstation {}:8080 über Netzwerk/Tailscale.".format(self.ground_ip))
            else:
                try:
                    reason = self.run_once()
                    if not self.stop.is_set():
                        log("{}; neuer Versuch in {} s.".format(reason, self.retry_seconds))
                except OSError as exc:
                    log("Senderstart fehlgeschlagen: {}".format(exc))
            self.stop.wait(self.retry_seconds)

    def run_once(self):
        self.attempts += 1
        log("Starte Kamera-Sender, Versuch {}, Ziel {}.".format(self.attempts, self.receiver_id))
        environment = dict(os.environ, GROUND_IP=self.ground_ip, RECEIVER_ID=self.receiver_id,
                           PYTHONUNBUFFERED="1")
        self.child = subprocess.Popen(self.command, cwd=str(self.directory), env=environment,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        state = ConnectionState(time.monotonic(), self.connect_timeout)
        buffer = b""
        selector = selectors.DefaultSelector()
        try:
            selector.register(self.child.stdout, selectors.EVENT_READ)
            while not self.stop.is_set():
                for key, _ in selector.select(.2):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    buffer += chunk
                    lines = buffer.split(b"\n")
                    buffer = lines.pop()[-65536:]
                    for raw in lines:
                        text = raw.decode("utf-8", errors="replace")
                        print(text, flush=True)
                        state.line(text)
                reason = state.retry_reason(time.monotonic())
                if reason:
                    return reason
                if self.child.poll() is not None:
                    return "Senderprozess beendet (Code {})".format(self.child.returncode)
            return "Dienst wird angehalten"
        finally:
            selector.close()
            self.stop_child()

    def stop_child(self):
        child = self.child
        if child is None:
            return
        # Stop the complete shell/preflight/native sender group before reopening the camera.
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)
        # The shell may exit before a native descendant that ignored SIGTERM.
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.stdout.close()
        self.child = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--ground-ip", default=os.environ.get("GROUND_IP", "100.89.99.65"))
    parser.add_argument("--receiver-id", default=os.environ.get("RECEIVER_ID", "pcB-direct"))
    parser.add_argument("--retry-seconds", type=positive, default=os.environ.get("SENDER_RETRY_SECONDS", "5"))
    parser.add_argument("--connect-timeout", type=positive, default=os.environ.get("SENDER_CONNECT_TIMEOUT", "60"))
    args = parser.parse_args()
    directory = Path(args.directory).resolve()
    for name in ("start_browser_stream.sh", "jetson_sender.py", "jetson_pipeline.py"):
        if not (directory / name).is_file():
            parser.error("Senderdatei fehlt: " + str(directory / name))
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    # A second supervisor must not contend for the USB camera or the signaling ID.
    with (directory / ".autostart.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Der automatische Sender läuft bereits.")
        supervisor = SenderSupervisor(directory, args.ground_ip, args.receiver_id,
            args.retry_seconds, args.connect_timeout, stop)
        supervisor.run()


if __name__ == "__main__":
    main()
