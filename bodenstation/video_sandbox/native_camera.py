"""Read a local camera independently of browser rendering and the Qt event loop."""

import sys
import threading
import time
import uuid

import cv2


def open_camera(index):
    return cv2.VideoCapture(index, cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY)


class NativeCamera:
    def __init__(self, store, index=0, target_fps=20, capture_factory=open_camera, clock=time.monotonic):
        if index < 0 or not 1 <= target_fps <= 30:
            raise ValueError("Kameraindex oder Zielbildrate ungueltig.")
        self.store, self.index, self.target_fps = store, index, target_fps
        self.capture_factory, self.clock = capture_factory, clock
        self.thread = None
        self.cancel = threading.Event()

    def start(self):
        if self.thread is not None and self.thread.is_alive():
            self.store.diagnostics.record("CAMERA_BUSY", "Voriger Kamerazugriff laeuft noch. Kurz warten und Analyse erneut starten.", "WARNING")
            return False
        self.cancel = threading.Event()
        self.store.camera_state("opening")
        self.thread = threading.Thread(target=self.run, name="mac-camera", daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self.cancel.set()
        # Only the reader thread may release the capture. Releasing it from the
        # UI while read() runs is unsafe. Never block Qt waiting for a driver.

    def close(self):
        self.stop()
        if self.thread is not None:
            self.thread.join(timeout=.2)

    def run(self):
        capture = None
        stream = "native-"+uuid.uuid4().hex
        failed = False
        self.store.diagnostics.record("CAMERA_OPENING", "Direkte Mac-Kamera wird geoeffnet; macOS-Kamerazugriff gegebenenfalls erlauben.", camera_index=self.index)
        try:
            capture = self.capture_factory(self.index)
            if self.cancel.is_set():
                return
            if not capture.isOpened():
                raise RuntimeError("Kamera nicht verfuegbar. Browserkamera und andere Kamera-Apps stoppen; macOS-Kamerafreigabe fuer die startende Anwendung pruefen. Bei externer Kamera einen anderen --camera-index versuchen.")
            for key, value in ((cv2.CAP_PROP_FRAME_WIDTH, 640), (cv2.CAP_PROP_FRAME_HEIGHT, 480), (cv2.CAP_PROP_FPS, 30)):
                capture.set(key, value)
            self.store.diagnostics.record("CAMERA_OPENED", "Direkter Kamerazugriff aktiv. Browser und Signaling werden nicht verwendet.", camera_index=self.index, target_fps=self.target_fps)
            self.store.camera_state("running")
            origin = None
            next_sample = float("-inf")
            last_read = self.clock()
            index = -1
            while not self.cancel.is_set():
                ok, frame = capture.read()
                read_at = self.clock()
                if self.cancel.is_set():
                    break
                if not ok or frame is None or frame.size == 0:
                    if read_at-last_read > 2:
                        raise RuntimeError("Kamera liefert seit ueber zwei Sekunden keine Bilder. Kamera/Freigabe pruefen und Analyse neu starten.")
                    self.cancel.wait(.02)
                    continue
                last_read = read_at
                index += 1
                if origin is None:
                    origin = read_at
                if read_at < next_sample:
                    continue
                interval = 1/self.target_fps
                next_sample = read_at+interval if read_at-next_sample > interval else next_sample+interval
                height, width = frame.shape[:2]
                scale = min(1, 640/width, 480/height)
                if scale < 1:
                    frame = cv2.resize(frame, (max(1, round(width*scale)), max(1, round(height*scale))), interpolation=cv2.INTER_AREA)
                if self.cancel.is_set():
                    break
                try:
                    self.store.accept_native(frame, stream, index, read_at, origin)
                except ValueError:
                    if self.cancel.is_set() or not self.store.status()["enabled"]:
                        break
                    raise
        except Exception as exc:
            failed = True
            message = str(exc)
            self.store.camera_state("error", message)
            self.store.diagnostics.record("CAMERA_ERROR", message, "ERROR", camera_index=self.index)
        finally:
            if capture is not None:
                capture.release()
            if not failed:
                self.store.camera_state("stopped")
            self.store.diagnostics.record("CAMERA_CLOSED", "Direkter Kamerazugriff beendet.", camera_index=self.index)
