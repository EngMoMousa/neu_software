"""Reuse sandbox processing on sampled browser frames, with explicit clock/source labels."""

import time
import traceback
from collections import deque

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QListWidgetItem

from video_file_receiver import VideoSandboxWidget, STATUS
from live_logging import diagnostic_hint


class LiveAnalysisWidget(VideoSandboxWidget):
    def __init__(self, args, store):
        self.store = store
        self.native_camera = None
        self.packet = None
        self.active_stream = None
        self.last_received = None
        self.stream_stale = False
        self.last_display_image = None
        self.live_ready = False
        self.process_times = deque(maxlen=120)
        self.processed_at = deque(maxlen=120)
        self.last_map_refresh = 0.
        self.last_metrics_refresh = 0.
        self.map_dirty = False
        self.last_log_sequence = 0
        self.last_summary_at = 0.
        self.last_poll_at = None
        self.processed_total = 0
        self.closed = False
        self.logged_tracking_status = None
        super().__init__(args)
        self.setWindowTitle("Drohne · Liveanalyse und Pixelkarte")
        for button in (self.video_file_button, self.pause_button, self.manual_track_button,
                       self.record_button, self.stop_record_button, self.calibration_button,
                       self.calibration_load_button, self.calibration_clear_button, self.reference_button):
            button.setEnabled(False)
        self.calibration_status_label.setText("Live-Pixelkarte: keine Bodenkoordinaten; Kameraeigenbewegung ist enthalten.")
        from live_layout import build_live_layout
        build_live_layout(self)
        self.live_ready = True
        self.live_tabs.currentChanged.connect(self.on_live_tab_changed)
        self.live_splitter.splitterMoved.connect(lambda *_: self.fit_video())
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.poll_frames)
        self.timer.start(10)
        self.start_video()
        QTimer.singleShot(0, self.fit_video)

    def start_video(self):
        self.store.enable(True)
        self.active_stream = None
        self.last_received = None
        self.start_measurement_segment()
        self.update_status(STATUS[2])
        self.status_value_label.setText({"mac-camera": "Kamera wird geöffnet", "jetson-webrtc": "Jetson wird verbunden"}.get(self.store.input_mode, "Wartet auf Browser"))
        self.connect_button.setText("Analyse stoppen")
        self.connect_button.setEnabled(True)
        self.pause_button.setEnabled(False)
        messages = {"mac-camera": "Direkte Kameraanalyse bereit. Erkennung einstellen; zum Beenden Analyse stoppen waehlen.",
                    "jetson-webrtc": "Direkte Jetson-Analyse startet. Auf Signaling-Bereitschaft warten, dann Jetson-Sender starten. Kein Browser erforderlich."}
        self.add_log(messages.get(self.store.input_mode, "Liveanalyse bereit. Im Browser 'Analyse einschalten' waehlen. Zielrate dort einstellbar, Standard 20 Bilder/s."))
        if self.native_camera:
            self.native_camera.start()

    def attach_camera(self, camera):
        self.native_camera = camera
        camera.start()

    def toggle_video(self):
        if (self.store.input_mode == "jetson-webrtc" and self.native_camera and self.store.status()["enabled"]
                and self.store.status()["camera"]["state"] == "error"
                and self.native_camera.thread and self.native_camera.thread.is_alive()):
            self.stop_video()
            return
        if not self.store.status()["enabled"] or (self.native_camera and self.store.status()["camera"]["state"] == "error"):
            self.start_video()
        else:
            self.stop_video()

    def stop_video(self):
        self.store.enable(False)
        if self.native_camera:
            self.native_camera.stop()
        self.mark_stream_stale()
        self.update_status(STATUS[0])
        self.connect_button.setText("Analyse starten")
        self.connect_button.setEnabled(True)
        self.pause_button.setEnabled(False)

    def poll_frames(self):
        tick = time.monotonic()
        if self.last_poll_at is not None and tick-self.last_poll_at > .25:
            self.store.diagnostics.record("GUI_EVENT_LOOP_DELAY", "Oberflaeche hat laenger als 250 ms keinen Verarbeitungstakt ausgefuehrt.",
                "WARNING", throttle="gui_delay", gap_ms=round((tick-self.last_poll_at)*1000, 1))
        self.last_poll_at = tick
        packet = self.store.take()
        if packet is not None:
            try:
                self.consume(packet)
            except Exception as exc:
                self.store.diagnostics.record("PROCESSING_ERROR", f"Bildverarbeitung fehlgeschlagen: {type(exc).__name__}: {exc}",
                    "ERROR", frame_index=packet.frame_index, traceback=traceback.format_exc()[-6000:])
                self.stop_video()
                self.status_value_label.setText("Analysefehler · Protokoll")
        elif self.last_received is not None and time.monotonic()-self.last_received > .8:
            self.mark_stream_stale()
        now = time.monotonic()
        if self.map_dirty and now-self.last_map_refresh >= .1:
            self.update_map_view()
        if now-self.last_metrics_refresh >= .25:
            self.refresh_metrics(now)
        if now-self.last_summary_at >= 5:
            self.last_summary_at = now
            self.store.diagnostics.record("PIPELINE_METRICS", "Empfang und Verarbeitung: 5-Sekunden-Status.",
                processed_total=self.processed_total, processing_ms_mean=round(sum(self.process_times)/len(self.process_times), 2) if self.process_times else None,
                processing_ms_max=round(max(self.process_times), 2) if self.process_times else None,
                measurements=len(self.classic_measurements), tracking=self.latest_measurement_status, **self.store.status())
        self.drain_diagnostics()

    def add_log(self, text):
        self.store.diagnostics.record("ANALYSIS_NOTE", text)
        if self.live_ready:
            self.drain_diagnostics()

    def drain_diagnostics(self):
        events = self.store.diagnostics.since(self.last_log_sequence)
        if not events:
            return
        for event in events:
            self.last_log_sequence = event["sequence"]
            details = event["details"]
            keys = ("frame_index", "gap_seconds", "gap_ms", "processing_ms", "processed_total", "accepted",
                    "receive_fps", "overwritten", "expired", "rejected", "responses_aborted", "http_status",
                    "source_kind", "stream_id", "phase", "visibility", "sent", "errors", "decoded_frames", "webrtc_frames_decoded",
                    "encode_ms", "http_ms", "skipped_media_clock", "packets_received", "packets_lost", "webrtc_bytes_received",
                    "webrtc_packets_received", "webrtc_frames_received", "webrtc_key_frames_decoded", "webrtc_codec")
            suffix = "; ".join(f"{key}={details[key]}" for key in keys if key in details and details[key] is not None)
            line = f"[{event['time'][11:23]}] [{event['level']}] [{event['code']}] {event['message']}"
            if suffix:
                line += " | "+suffix
            self.log_lines.append(line)
            item = QListWidgetItem(line)
            if event["level"] == "WARNING":
                item.setForeground(QColor("#9b5700"))
            elif event["level"] == "ERROR":
                item.setForeground(QColor("#b52b35"))
            self.logs_text.addItem(item)
        while len(self.log_lines) > 500:
            self.log_lines.pop(0)
            self.logs_text.takeItem(0)
        if self.logs_text.count():
            self.logs_text.scrollToBottom()

    def export_diagnostics(self, filename=None):
        if not filename:
            filename, _ = QFileDialog.getSaveFileName(self, "Diagnosebericht speichern",
                "live_diagnose.zip", "Diagnosebericht (*.zip)")
        if not filename:
            return
        try:
            self.store.diagnostics.export(str(filename), dict(bridge=self.store.status(),
                processed_total=self.processed_total, tracking=self.latest_measurement_status,
                hint=diagnostic_hint(self.store.status()),
                limitations="Browser reports describe observed states; no source capture latency or guaranteed root cause."))
            self.add_log(f"Diagnosebericht gespeichert: {filename}")
        except OSError as exc:
            self.add_log(f"Diagnosebericht konnte nicht gespeichert werden: {exc}")

    def update_status(self, text):
        super().update_status(text)
        self.connect_button.setStyleSheet("background: #087e86; color: white; border: none; font-weight: 600;")

    def update_map_view(self, force=False):
        if not self.live_ready:
            return super().update_map_view()
        self.map_dirty = True
        if not force and (time.monotonic()-self.last_map_refresh < .1 or self.live_tabs.currentIndex() != 0):
            return
        self.last_map_refresh = time.monotonic()
        self.map_dirty = False
        super().update_map_view()

    def fit_video(self):
        if self.live_ready:
            self.video_view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def on_live_tab_changed(self, index):
        self.update_map_view(force=True)
        if index == 2:
            QTimer.singleShot(0, self.logs_text.scrollToBottom)

    def eventFilter(self, watched, event):
        if self.live_ready and watched is self.video_view.viewport() and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self.fit_video)
        return super().eventFilter(watched, event)

    def refresh_metrics(self, now):
        self.last_metrics_refresh = now
        status = self.store.status()
        native = self.store.input_mode != "browser"
        jetson = self.store.input_mode == "jetson-webrtc"
        if native and status["camera"]["state"] == "error":
            self.status_value_label.setText("Empfangsfehler · Protokoll" if jetson else "Kamerafehler · Protokoll")
            self.frame_notice.setText(status["camera"]["error"])
            self.connect_button.setText(("Empfang stoppen" if status["enabled"] else "Empfang starten") if jetson else "Kamera neu starten")
        elif jetson and status["enabled"]:
            self.connect_button.setText("Empfang stoppen")
            if status["camera"]["state"] == "waiting":
                self.status_value_label.setText("Bereit · Jetson starten")
                self.frame_notice.setText(diagnostic_hint(status))
        if hasattr(self, "diagnostic_summary_label"):
            age = status["last_frame_age_seconds"]
            self.diagnostic_summary_label.setText(diagnostic_hint(status) if self.stream_stale or age is None or age > .8 else
                "Bildempfang aktiv. Details und Warnungen stehen unten im Protokoll.")
        self.rate_labels["input"].setText(f"{status['receive_fps']:.1f} Bilder/s")
        while self.processed_at and now-self.processed_at[0] > 2:
            self.processed_at.popleft()
        rate = (len(self.processed_at)-1)/(self.processed_at[-1]-self.processed_at[0]) if len(self.processed_at) > 1 and not self.stream_stale else 0.
        self.rate_labels["analysis"].setText(f"{rate:.1f} Bilder/s")
        ms = sum(self.process_times)/len(self.process_times) if self.process_times else 0.
        self.rate_labels["processing"].setText(f"{ms:.1f} ms")
        age = now-self.last_received if self.last_received is not None else None
        self.rate_labels["age"].setText("wartet" if age is None else f"{age:.1f} s alt" if age >= 1 else f"{age*1000:.0f} ms")
        if self.last_received is not None and not self.stream_stale and not (native and status["camera"]["state"] == "error"):
            self.frame_notice.setText("Direkte Videobilder · unabhängig vom Browser · überholte Bilder werden übersprungen." if native else
                                      "Aktuelle Browserbilder · überholte Bilder werden übersprungen, ohne Rückstau.")
        if not self.args.use_classic:
            self.tracking_status_label.setText("Erkennung ausgeschaltet")
            self.position_label.setText("Keine aktuelle Analyseposition")
        elif self.classic_frame_records and not self.stream_stale:
            row = self.classic_frame_records[-1]
            states = {"searching": "Ziel suchen", "acquiring": "Ziel bestätigen", "tracking": "Ziel wird verfolgt", "lost": "Ziel verloren · neu erfassen"}
            self.tracking_status_label.setText(states.get(row["track_status"], row["track_status"]))
            self.position_label.setText(f"Position: ({row['measurement_x']}, {row['measurement_y']}) px\n{len(self.classic_measurements)} bestätigte Messpunkte" if row["measured"] else "Keine aktuelle bestätigte Position")

    def consume(self, packet):
        started = time.monotonic()
        if self.stream_stale and self.last_received is not None:
            self.store.diagnostics.record("STREAM_RESUMED", "Nach der Bildluecke werden wieder Bilder verarbeitet.",
                frame_index=packet.frame_index, gap_seconds=round(packet.received_monotonic-self.last_received, 3))
        if packet.stream_id != self.active_stream:
            self.start_measurement_segment()
            self.active_stream = packet.stream_id
            self.store.diagnostics.record("STREAM_STARTED", "Neuer Bildstream: Tracking wird neu bestaetigt.",
                stream_id=packet.stream_id, source_kind=packet.source_kind, frame_index=packet.frame_index)
            self.add_log("Neuer Kamerastream: neuer Messabschnitt und neue Zielbestaetigung.")
        self.packet = packet
        self.last_received = packet.received_monotonic
        self.stream_stale = False
        if self.current_status != STATUS[1]:
            self.update_status(STATUS[1])
            self.pause_button.setEnabled(False)
        self.connect_button.setText("Empfang stoppen" if packet.source_kind == "jetson_webrtc_direct" else "Analyse stoppen")
        native = packet.source_kind == "mac_camera_native"
        direct_jetson = packet.source_kind == "jetson_webrtc_direct"
        source_label = "Jetson direkt" if direct_jetson else "Mac-Kamera direkt" if native else "Mac-Kamera" if packet.source_kind == "browser_local_camera" else "Jetson-WebRTC"
        self.status_value_label.setText("Live · "+source_label)
        self.video_size_label.setText(f"{source_label} · {packet.frame.shape[1]} × {packet.frame.shape[0]}")
        source_path = "Jetson → WebRTC → direkte Verarbeitung" if direct_jetson else "Mac-Kamera → direkte Verarbeitung" if native else "Mac-Kamera → lokaler Browser" if packet.source_kind == "browser_local_camera" else "Jetson → WebRTC → lokaler Browser"
        self.source_footer.setText("Quelle: "+source_path+". Bildalter ab lokalem Empfang; keine Messung der Kamera-Gesamtlatenz.")
        self.status_value_label.setStyleSheet("color: #087e86; font-weight: 600;")
        self.update_frame(packet.frame, packet.frame_index, packet.media_time_seconds)
        self.last_display_image = self.pixmap_item.pixmap().toImage()
        duration = (time.monotonic()-started)*1000
        self.process_times.append(duration)
        self.processed_total += 1
        if duration > 50:
            self.store.diagnostics.record("PROCESSING_SLOW", "Verarbeitung eines Bildes dauerte laenger als das 20-FPS-Zeitbudget.",
                "WARNING", throttle="processing_slow", processing_ms=round(duration, 2), frame_index=packet.frame_index)
        self.processed_at.append(time.monotonic())

    def record_classic_measurement(self, diagnostics):
        count = len(self.classic_measurements)
        super().record_classic_measurement(diagnostics)
        status = diagnostics.get("track_status")
        if status != self.logged_tracking_status:
            self.logged_tracking_status = status
            self.store.diagnostics.record("TRACKING_CHANGED", f"Zielverfolgung: {status}",
                "WARNING" if status == "lost" else "INFO", tracking=status,
                track_reason=diagnostics.get("track_reason"), track_id=diagnostics.get("track_id"),
                candidate_count=diagnostics.get("candidate_count"), frame_index=diagnostics.get("frame_index"))
        packet = self.packet
        if packet is None:
            return
        native = packet.source_kind == "mac_camera_native"
        direct_jetson = packet.source_kind == "jetson_webrtc_direct"
        metadata = dict(source_kind=packet.source_kind, stream_id=packet.stream_id,
            frame_index_kind="decoded_frame_sequence" if direct_jetson else "camera_read_sequence" if native else "browser_sample_sequence",
            time_kind="webrtc_rtp_presentation_time" if direct_jetson else "local_monotonic_camera_read" if native else "browser_media_time",
            browser_presented_frames=packet.presented_frames, received_monotonic=packet.received_monotonic,
            browser_encode_age_ms=packet.encode_age_ms, received_jpeg_sha256=packet.jpeg_sha256,
            received_width=packet.frame.shape[1], received_height=packet.frame.shape[0],
            source_capture_time_available=0)
        if native or direct_jetson:
            metadata.update(received_bgr_sha256=packet.frame_sha256, received_pixel_format="BGR8")
        if direct_jetson:
            metadata.update(rtp_presentation_pts=packet.source_pts, rtp_presentation_time_base=packet.source_time_base)
        self.classic_frame_records[-1].update(metadata)
        if len(self.classic_measurements) > count:
            self.classic_measurements[-1].update(metadata)

    def mark_stream_stale(self):
        if self.stream_stale:
            return
        self.stream_stale = True
        snapshot = self.store.status()
        self.store.diagnostics.record("FRAME_GAP", diagnostic_hint(snapshot), "WARNING",
            frame_index=self.packet.frame_index if self.packet else None,
            gap_seconds=round(time.monotonic()-self.last_received, 3) if self.last_received is not None else None,
            **snapshot)
        self.latest_measurement_status = "stream_missing"
        if self.trajectory_points and self.trajectory_points[-1] is not None:
            self.trajectory_points.append(None)
        self.update_map_view(force=True)
        self.tracking_status_label.setText("Bilduebergabe pausiert — letztes Bild veraltet, Messpfad unterbrochen")
        self.status_value_label.setText("Bilduebergabe pausiert")
        self.status_value_label.setStyleSheet("color: #b26700")
        self.frame_notice.setText("Letztes Bild veraltet. Im Register Protokoll stehen Diagnosehinweise.")
        self.position_label.setText("Keine aktuelle Position · Bildübergabe pausiert")
        image = self.last_display_image.copy() if self.last_display_image is not None else QImage(
            self.args.display_width, self.args.display_height, QImage.Format_RGB888)
        if self.last_display_image is None:
            image.fill(0)
        painter = QPainter(image)
        painter.fillRect(0, 0, image.width(), 64, QColor(35, 25, 0, 235))
        painter.setPen(QColor(255, 210, 70))
        painter.drawText(14, 26, "LETZTES BILD VERALTET - KEINE AKTUELLEN MESSUNGEN")
        painter.drawText(14, 49, "Register Protokoll: Ursache eingrenzen und Diagnose speichern.")
        painter.end()
        self.pixmap_item.setPixmap(QPixmap.fromImage(image))
        self.add_log("Kamerabilder ausgeblieben. Keine aktuellen Messpunkte; Quelle und Tracking pruefen.")

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        if self.native_camera:
            self.native_camera.close()
        if hasattr(self, "timer"):
            self.timer.stop()
        self.store.enable(False)
        self.store.diagnostics.record("ANALYSIS_CLOSED", "Analysefenster beendet.", processed_total=self.processed_total)
        super().shutdown()
