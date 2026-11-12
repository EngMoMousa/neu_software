"""Flight-specific checkpoints without changing the frozen field-map demo engine."""

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from field_mapping import FieldMapEngine, FieldMapWorker
from live_field_mapping import FieldMappingLiveWidget


class FlightMapEngine(FieldMapEngine):
    def __init__(self, profile, config, session, part):
        super().__init__(profile, config)
        self.session = session
        self.part = part
        self.saves = 0
        self.last_save = float("-inf")

    def save(self, reason):
        if self.result is None:
            return
        self.saves += 1
        path = self.session.path / f"karten/teilkarte_{self.part:03d}/stand_{self.saves:04d}"
        try:
            super().export(path)
            self.session.map_saved(path, reason)
            self.last_save = time.monotonic()
        except Exception as exc:
            self.session.error("Kartensicherung fehlgeschlagen: " + str(exc))
            raise

    def process(self, *args, **kwargs):
        result = super().process(*args, **kwargs)
        if self.result is not None and time.monotonic() - self.last_save >= 30:
            self.save("periodisch")
        return result

    def set_origin(self, point):
        super().set_origin(point)
        self.save("ursprung")


class FlightMapWorker(FieldMapWorker):
    def __init__(self, profile, session, diagnostics=None):
        self.flight_session = session
        self.flight_engine = None
        self.part = 0
        self.flight_closed = False

        def factory():
            if self.flight_engine is not None:
                self.flight_engine.save("vor_neuer_teilkarte")
            self.part += 1
            self.flight_engine = FlightMapEngine(profile, None, session, self.part)
            return self.flight_engine

        super().__init__(profile, diagnostics=diagnostics, engine_factory=factory)

    def close(self):
        if self.flight_closed:
            return
        super().close()
        if self.thread.is_alive():
            self.flight_session.error("Kartenworker noch aktiv: letzter Kartenstand möglicherweise nur als frühere Sicherung vorhanden.")
            return
        self.flight_closed = True
        if self.flight_engine is not None:
            try:
                self.flight_engine.save("abschluss")
            except Exception:
                pass  # Error was persisted by save(); camera/archive still have to close.


class FlightMappingWidget(FieldMappingLiveWidget):
    def __init__(self, args, store, profile_path, session):
        self.flight_session = session
        super().__init__(args, store, profile_path,
            worker_factory=lambda profile, diagnostics: FlightMapWorker(profile, session, diagnostics))
        self.flight_label = QLabel()
        self.flight_label.setWordWrap(True)
        self.flight_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        actions = QHBoxLayout()
        actions.addWidget(self.flight_label, 1)
        self.flight_finish_button = QPushButton("Flug beenden und sichern")
        self.flight_finish_button.clicked.connect(self.close)
        actions.addWidget(self.flight_finish_button)
        self.layout().insertLayout(0, actions)
        self.field_status.setMinimumHeight(72)
        self.setWindowTitle("Erste Flug · Aufzeichnung und Feldkarte")

    def poll_field(self):
        super().poll_field()
        if hasattr(self, "flight_label"):
            status = self.flight_session.status()
            capture = status["capture"]
            warning = " · FEHLER: " + status["errors"][-1] if status["errors"] else ""
            self.flight_label.setText(f"AUFZEICHNUNG: {capture['written']}/{capture['received']} Bilder gespeichert"
                f" · Wartend {capture['queued']} · Fehlend {capture['dropped'] + capture['failed']}{warning}\n"
                + str(self.flight_session.path))
            self.flight_label.setStyleSheet("color: #b52b35; font-weight: 600;" if status["errors"] else "color: #087e86;")
