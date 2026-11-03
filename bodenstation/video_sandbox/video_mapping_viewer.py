"""Show automatic selection alongside the existing mosaic evidence."""

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication,QLabel
from stitching_viewer import StitchingViewer


class VideoMappingViewer(StitchingViewer):
    def __init__(self,directory):
        super().__init__(directory)
        self.setWindowTitle("Videokartierung · automatische Bildauswahl")
        counts = self.summary["selection"]
        label = QLabel(f"Automatische Auswahl: {counts['selected']} Schluesselbilder / {sum(counts.values())} Pruefbilder · "
                       f"{counts['redundant']} redundant · {counts['low_sharpness']} unscharf · "
                       f"{counts['registration_rejected']} Zuordnungen abgewiesen")
        label.setWordWrap(True)
        self.layout().insertWidget(3,label)
        if self.summary["warnings"]:
            warning = QLabel("\n".join(self.summary["warnings"]))
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #9a5700;")
            self.layout().insertWidget(4,warning)
        self.selector.addItem("Automatische Bildauswahl · alle Pruefbilder","selection_contact_sheet.png")


def show_mapping(directory,check=False):
    app = QApplication.instance() or QApplication([])
    viewer = VideoMappingViewer(directory)
    viewer.show()
    app.processEvents()
    if check:
        for index in range(viewer.selector.count()):
            viewer.selector.setCurrentIndex(index)
            app.processEvents()
        viewer.grab().save(str(Path(directory)/"viewer_selection.png"))
        viewer.selector.setCurrentIndex(0)
        app.processEvents()
        viewer.grab().save(str(Path(directory)/"viewer_gui.png"))
        (Path(directory)/"gui_check.json").write_text(json.dumps(dict(rendered=True,views_checked=viewer.selector.count(),
            display="offscreen",limitation="Software rendering check; not surveyed ground accuracy."),indent=2)+"\n")
        viewer.close()
        return 0
    return app.exec()
