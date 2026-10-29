"""Reuse sandbox processing on sampled browser frames, with explicit clock/source labels."""

import time

import cv2
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel

from video_file_receiver import VideoSandboxWidget, STATUS


class LiveAnalysisWidget(VideoSandboxWidget):
    def __init__(self, args, store):
        self.store = store
        self.packet = None
        self.active_stream = None
        self.last_received = None
        self.stream_stale = False
        super().__init__(args)
        self.setWindowTitle("Drohne · Liveanalyse und Pixelkarte")
        for label in self.findChildren(QLabel):
            if label.text() == "Video-Sandbox · klassische Bildverarbeitung":
                label.setText("Liveanalyse · klassische Bildverarbeitung")
        for button in (self.video_file_button, self.pause_button, self.manual_track_button,
                       self.record_button, self.stop_record_button, self.calibration_button,
                       self.calibration_load_button, self.calibration_clear_button, self.reference_button):
            button.setEnabled(False)
        self.calibration_status_label.setText("Live-Pixelkarte: keine Bodenkoordinaten; Kameraeigenbewegung ist enthalten.")
        self.map_title.setText("Livekarte · Bildkoordinaten (Pixel)")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_frames)
        self.timer.start(25)
        self.start_video()

    def start_video(self):
        self.store.enable(True)
        self.active_stream = None
        self.last_received = None
        self.start_measurement_segment()
        self.update_status(STATUS[2])
        self.status_value_label.setText("Wartet auf Browser")
        self.connect_button.setText("Analyse stoppen")
        self.connect_button.setEnabled(True)
        self.pause_button.setEnabled(False)
        self.add_log("Liveanalyse bereit. Im Browser 'Analyse einschalten' waehlen. Maximal 5 Stichproben/s.")

    def stop_video(self):
        self.store.enable(False)
        self.mark_stream_stale()
        self.update_status(STATUS[0])
        self.connect_button.setText("Analyse starten")
        self.connect_button.setEnabled(True)
        self.pause_button.setEnabled(False)

    def poll_frames(self):
        packet = self.store.take()
        if packet is not None:
            self.consume(packet)
        elif self.last_received is not None and time.monotonic()-self.last_received > .8:
            self.mark_stream_stale()

    def consume(self, packet):
        if packet.stream_id != self.active_stream:
            self.start_measurement_segment()
            self.active_stream = packet.stream_id
            self.add_log("Neuer Browserstream: neuer Messabschnitt und neue Zielbestaetigung.")
        self.packet = packet
        self.last_received = packet.received_monotonic
        self.stream_stale = False
        self.update_status(STATUS[1])
        self.connect_button.setText("Analyse stoppen")
        self.pause_button.setEnabled(False)
        self.update_frame(packet.frame, packet.frame_index, packet.media_time_seconds)

    def record_classic_measurement(self, diagnostics):
        count = len(self.classic_measurements)
        super().record_classic_measurement(diagnostics)
        packet = self.packet
        if packet is None:
            return
        metadata = dict(source_kind="live_browser_webrtc", stream_id=packet.stream_id,
            frame_index_kind="browser_sample_sequence", time_kind="browser_media_time",
            browser_presented_frames=packet.presented_frames, received_monotonic=packet.received_monotonic,
            browser_encode_age_ms=packet.encode_age_ms, received_jpeg_sha256=packet.jpeg_sha256,
            received_width=packet.frame.shape[1], received_height=packet.frame.shape[0],
            source_capture_time_available=0)
        self.classic_frame_records[-1].update(metadata)
        if len(self.classic_measurements) > count:
            self.classic_measurements[-1].update(metadata)

    def mark_stream_stale(self):
        if self.stream_stale:
            return
        self.stream_stale = True
        self.latest_measurement_status = "stream_missing"
        if self.trajectory_points and self.trajectory_points[-1] is not None:
            self.trajectory_points.append(None)
        self.update_map_view()
        self.tracking_status_label.setText("Kein aktuelles Browserbild — Messpfad unterbrochen")
        self.status_value_label.setText("Kein aktuelles Bild")
        self.status_value_label.setStyleSheet("color: #b26700")
        frame = np.zeros((self.args.display_height, self.args.display_width, 3), np.uint8)
        cv2.putText(frame, "KEIN AKTUELLES LIVEBILD", (25, 70), cv2.FONT_HERSHEY_SIMPLEX, .8, (230, 230, 230), 2)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1]*3, QImage.Format_RGB888).copy()
        self.pixmap_item.setPixmap(QPixmap.fromImage(image))
        self.add_log("Browserbilder ausgeblieben. Keine aktuellen Messpunkte; Quelle und Tracking pruefen.")

    def shutdown(self):
        if hasattr(self, "timer"):
            self.timer.stop()
        self.store.enable(False)
        super().shutdown()
