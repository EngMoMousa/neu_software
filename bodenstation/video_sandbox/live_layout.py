"""Live-only workspace, keeping the existing offline/evaluation UI unchanged."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)


def label(text, role=None):
    item = QLabel(text)
    if role:
        item.setProperty("role", role)
    return item


def card():
    item = QFrame()
    item.setObjectName("liveCard")
    layout = QVBoxLayout(item)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(10)
    return item, layout


def build_live_layout(w):
    # Transfer the inherited layout to an invisible owner, then move the live
    # controls into the new workspace. Offline-only controls stay hidden there.
    w.retired_layout_owner = QWidget(w)
    w.retired_layout_owner.setLayout(w.layout())
    w.retired_layout_owner.hide()
    w.setFont(QFont("Helvetica Neue", 11))
    w.setMinimumSize(960, 680)
    w.resize(1280, 800)
    w.setStyleSheet("""
        QWidget { background: #f2f5f9; color: #24344b; font-size: 13px; }
        QLabel { background: transparent; border: none; }
        QLabel[role="eyebrow"] { color: #677b91; font-size: 10px; font-weight: 600; }
        QLabel[role="title"] { color: #152c45; font-size: 25px; font-weight: 700; }
        QLabel[role="metric"] { color: #152c45; font-size: 20px; font-weight: 600; }
        QLabel[role="muted"] { color: #65798e; font-size: 12px; }
        QFrame#liveCard { background: white; border: 1px solid #dce4ed; border-radius: 10px; }
        QPushButton { background: white; color: #24344b; border: 1px solid #cbd7e3;
            border-radius: 6px; min-height: 34px; padding: 0 12px; }
        QPushButton:hover { background: #eaf4f4; border-color: #5d9fa4; }
        QPushButton:disabled { color: #9aa8b6; }
        QComboBox { background: white; border: 1px solid #cbd7e3; border-radius: 5px;
            min-height: 32px; padding: 0 8px; }
        QTabWidget::pane { border: 1px solid #dce4ed; background: white; border-radius: 8px; }
        QTabBar::tab { background: #e9eef4; padding: 10px 12px; color: #53687d; }
        QTabBar::tab:selected { background: white; color: #087d85; font-weight: 600; }
        QListWidget { background: #f8fafc; border: 1px solid #dce4ed; font-size: 11px; }
        QSplitter::handle { background: transparent; width: 12px; }
    """)
    root = QVBoxLayout(w)
    root.setContentsMargins(20, 16, 20, 16)
    root.setSpacing(12)

    header = QHBoxLayout()
    headings = QVBoxLayout()
    headings.setSpacing(3)
    headings.addWidget(label("BODENSTATION  /  KAMERA & KARTIERUNG", "eyebrow"))
    headings.addWidget(label("Liveanalyse", "title"))
    headings.addWidget(label("Klassische Erkennung · Objektverfolgung · Pixelkarte", "muted"))
    header.addLayout(headings, 1)
    w.status_value_label.setMinimumWidth(180)
    w.status_value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    header.addWidget(w.status_value_label)
    root.addLayout(header)

    actions = QHBoxLayout()
    actions.setSpacing(8)
    w.classic_settings_button.setText("Erkennung einstellen")
    w.restart_classic_tracking_button.setText("Ziel neu erfassen")
    for button in (w.connect_button, w.classic_settings_button, w.restart_classic_tracking_button):
        button.setMinimumHeight(36)
        button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        actions.addWidget(button)
    actions.addStretch(1)
    root.addLayout(actions)

    metrics = QHBoxLayout()
    metrics.setSpacing(10)
    w.rate_labels = {}
    for key, title, initial in (("input", "EMPFANG", "— Bilder/s"),
                                ("analysis", "ANALYSE", "— Bilder/s"),
                                ("processing", "VERARBEITUNG", "— ms"),
                                ("age", "LETZTES BILD", "wartet")):
        box, layout = card()
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(3)
        layout.addWidget(label(title, "eyebrow"))
        value = label(initial, "metric")
        w.rate_labels[key] = value
        layout.addWidget(value)
        metrics.addWidget(box, 1)
    root.addLayout(metrics)

    splitter = w.live_splitter = QSplitter(Qt.Horizontal)
    splitter.setChildrenCollapsible(False)
    video_card, video_layout = card()
    video_heading = QHBoxLayout()
    video_heading.addWidget(label("KAMERABILD", "eyebrow"))
    video_heading.addStretch(1)
    w.video_size_label = label("640 × 480 · Bild wird eingepasst", "muted")
    video_heading.addWidget(w.video_size_label)
    video_layout.addLayout(video_heading)
    w.video_view.setMinimumSize(380, 260)
    w.video_view.setStyleSheet("background: #0d1826; border: none;")
    video_layout.addWidget(w.video_view, 1)
    notices = {"mac-camera": "Direkte Kamera wird geöffnet. macOS-Kamerazugriff gegebenenfalls erlauben.",
               "jetson-webrtc": "Direkter Jetson-Empfang startet. Signaling-Bereitschaft im Protokoll abwarten, dann Sender starten."}
    w.frame_notice = label(notices.get(w.store.input_mode, "Wartet auf Browser. Dort Analyse einschalten."), "muted")
    w.frame_notice.setWordWrap(True)
    video_layout.addWidget(w.frame_notice)
    splitter.addWidget(video_card)

    tabs = w.live_tabs = QTabWidget()
    tabs.setMinimumWidth(300)
    tabs.setMaximumWidth(430)
    mapping = QWidget()
    mapping.setStyleSheet("background: white;")
    map_layout = QVBoxLayout(mapping)
    map_layout.setContentsMargins(14, 16, 14, 14)
    map_layout.setSpacing(12)
    w.map_title.setText("Zielpfad · Pixelkoordinaten")
    w.map_title.setStyleSheet("font-weight: 600; font-size: 15px;")
    map_layout.addWidget(w.map_title)
    w.tracking_status_label.setWordWrap(True)
    map_layout.addWidget(w.tracking_status_label)
    w.map_label.setMinimumHeight(120)
    w.map_label.setMaximumHeight(16777215)
    w.map_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
    w.map_label.setStyleSheet("background: #f5f5f5; border: none;")
    map_layout.addWidget(w.map_label, 1)
    w.position_label = label("Noch keine bestätigte Position", "muted")
    w.position_label.setWordWrap(True)
    map_layout.addWidget(w.position_label)
    note = label("Pixelkoordinaten inklusive Kamerabewegung. Keine Meter- oder GPS-Karte.", "muted")
    note.setWordWrap(True)
    map_layout.addWidget(note)
    exports = QHBoxLayout()
    w.save_measurements_button.setText("Messpunkte CSV")
    w.clear_measurements_button.setText("Leeren")
    exports.addWidget(w.save_measurements_button, 1)
    exports.addWidget(w.clear_measurements_button)
    map_layout.addLayout(exports)
    w.save_frame_records_button.setText("Frameprotokoll speichern")
    map_layout.addWidget(w.save_frame_records_button)
    tabs.addTab(mapping, "Karte / Ziel")

    settings = QWidget()
    settings.setStyleSheet("background: white;")
    settings_layout = QVBoxLayout(settings)
    settings_layout.setContentsMargins(16, 18, 16, 18)
    settings_layout.setSpacing(14)
    settings_layout.addWidget(label("Darstellung & Erkennung", "eyebrow"))
    settings_layout.addWidget(w.classic_checkbox)
    settings_layout.addWidget(label("Verarbeitungsansicht", "muted"))
    settings_layout.addWidget(w.classic_view_combo)
    settings_layout.addWidget(w.trajectory_checkbox)
    direct_instructions = {"mac-camera": "Direkte Mac-Kamera: Zielrate 20 Bilder/s. Kein Browser erforderlich. Analyse stoppen beendet den Kamerazugriff; Analyse starten öffnet die Kamera erneut.",
                           "jetson-webrtc": "Direkter Jetson-Empfang: Zielrate 20 Bilder/s. Kein Browser erforderlich. Analyse stoppen beendet den Empfang. Nach erneutem Start auch den Jetson-Sender neu starten."}
    instructions = label(direct_instructions[w.store.input_mode]+"\n\nDie Anzeige oben zeigt die tatsächlichen Raten. Bei Aussetzern werden keine Positionen ergänzt." if w.store.input_mode in direct_instructions else "Analyserate im Browser wählen: 10, 20 oder 30 Bilder/s. Die Anzeige oben zeigt die tatsächlich ankommenden und verarbeiteten Bilder.\n\nBrowser und Analysefenster nebeneinander sichtbar lassen. Bei Aussetzern werden keine Positionen ergänzt.", "muted")
    instructions.setWordWrap(True)
    settings_layout.addWidget(instructions)
    settings_layout.addStretch(1)
    tabs.addTab(settings, "Anzeige")

    logs = QWidget()
    logs.setStyleSheet("background: white;")
    log_layout = QVBoxLayout(logs)
    log_layout.setContentsMargins(12, 16, 12, 12)
    w.diagnostic_summary_label = label("Wartet auf Eingangsdiagnose.", "muted")
    w.diagnostic_summary_label.setTextFormat(Qt.PlainText)
    w.diagnostic_summary_label.setWordWrap(True)
    log_layout.addWidget(w.diagnostic_summary_label)
    w.export_diagnostics_button = QPushButton("Diagnose speichern")
    w.export_diagnostics_button.setToolTip("ZIP mit Browserstatus, HTTP-/Analyseereignissen und Sitzungslogs speichern")
    w.export_diagnostics_button.clicked.connect(w.export_diagnostics)
    log_layout.addWidget(w.export_diagnostics_button)
    log_layout.addWidget(w.logs_checkbox)
    w.logs_text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    log_layout.addWidget(w.logs_text, 1)
    log_actions = QHBoxLayout()
    for button in (w.copy_logs_button, w.save_logs_button, w.clear_logs_button):
        log_actions.addWidget(button)
    log_layout.addLayout(log_actions)
    tabs.addTab(logs, "Protokoll")
    splitter.addWidget(tabs)
    splitter.setStretchFactor(0, 3)
    splitter.setStretchFactor(1, 1)
    splitter.setSizes([850, 350])
    root.addWidget(splitter, 1)
    w.source_footer = label("Quelle: wartet auf Browserbilder. Bildalter ab lokalem Empfang; keine Messung der Kamera-Gesamtlatenz.", "muted")
    w.source_footer.setWordWrap(True)
    root.addWidget(w.source_footer)
