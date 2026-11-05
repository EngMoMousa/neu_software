"""Live video plus a bounded asynchronous field mosaic and origin-relative object list."""

import json
from pathlib import Path
import time

import cv2
import numpy as np
from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QImage,QPixmap
from PySide6.QtWidgets import (QAbstractItemView,QApplication,QComboBox,QFileDialog,QHBoxLayout,QHeaderView,
    QLabel,QMessageBox,QPushButton,QScrollArea,QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget)

from field_mapping import FieldMapWorker
from live_analysis import LiveAnalysisWidget
from object_mapping import detect_color_targets
from stitching import project_points
from stitching_viewer import ImageView


def pixmap(image):
    rgb=np.ascontiguousarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
    return QPixmap.fromImage(QImage(rgb.data,rgb.shape[1],rgb.shape[0],rgb.strides[0],QImage.Format_RGB888).copy())


class OriginMapView(ImageView):
    point_clicked=Signal(float,float)

    def mousePressEvent(self,event):
        self.press_point=event.position() if event.button()==Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self,event):
        start=getattr(self,"press_point",None)
        point=self.mapToScene(event.position().toPoint())
        super().mouseReleaseEvent(event)
        if event.button()==Qt.LeftButton and start is not None and (event.position()-start).manhattanLength()<=4:
            self.point_clicked.emit(point.x(),point.y())
        self.press_point=None

    def show_image(self,image):
        self.scene().clear();item=self.scene().addPixmap(pixmap(image))
        self.scene().setSceneRect(item.boundingRect());self.fit()


class FieldMappingLiveWidget(LiveAnalysisWidget):
    def __init__(self,args,store,profile_path=None,worker_factory=None):
        self.field_profile_path=Path(profile_path or Path(__file__).with_name("profiles")/"field_blue.json")
        self.field_profile=json.loads(self.field_profile_path.read_text())
        self.field_ready=False;self.field_worker=None;self.field_snapshot=None;self.preview_mode="overlay"
        # The inherited image-only single-target tracker is a different mode.
        args.use_classic=False
        super().__init__(args,store)
        self.field_worker=(worker_factory or FieldMapWorker)(self.field_profile,diagnostics=store.diagnostics)
        self.setWindowTitle("Bodenstation · Live-Feldkarte und Objektpositionen")
        screen=QApplication.primaryScreen()
        if screen:
            available=screen.availableGeometry()
            self.resize(min(1510,available.width()),min(960,available.height()))
        else:self.resize(1280,850)
        self.classic_settings_button.hide();self.restart_classic_tracking_button.hide()
        self.live_tabs.setTabVisible(0,False);self.live_tabs.setTabVisible(1,False)
        self.live_tabs.setMaximumWidth(750);self.live_tabs.setMinimumWidth(470)
        page=QWidget();layout=QVBoxLayout(page)
        title=QLabel("Feldkarte · fester Ursprung und Farbziele")
        title.setStyleSheet("font-size: 17px; font-weight: 600;");layout.addWidget(title)
        self.field_status=QLabel("Kartierung starten und eine strukturierte Bodenflaeche aufnehmen.")
        self.field_status.setWordWrap(True);layout.addWidget(self.field_status)
        actions=QHBoxLayout()
        self.field_start_button=QPushButton("Kartierung starten")
        self.field_start_button.clicked.connect(self.toggle_mapping);actions.addWidget(self.field_start_button)
        self.field_origin_button=QPushButton("Ursprung waehlen")
        self.field_origin_button.setCheckable(True);actions.addWidget(self.field_origin_button)
        self.field_export_button=QPushButton("Karte exportieren")
        self.field_export_button.clicked.connect(self.export_field);actions.addWidget(self.field_export_button)
        layout.addLayout(actions)
        options=QHBoxLayout()
        self.field_new_button=QPushButton("Neue Teilkarte")
        self.field_new_button.clicked.connect(self.new_mapping);options.addWidget(self.field_new_button)
        self.field_preview=QComboBox()
        for text,value in [("Farbziel-Overlay","overlay"),("Farbmaske","mask"),("Rohbild","raw")]:self.field_preview.addItem(text,value)
        self.field_preview.currentIndexChanged.connect(self.change_preview)
        options.addWidget(self.field_preview,1);layout.addLayout(options)
        self.field_map_view=OriginMapView();self.field_map_view.setMinimumHeight(230)
        self.field_map_view.point_clicked.connect(self.choose_origin);layout.addWidget(self.field_map_view,3)
        self.field_origin_label=QLabel("Ursprung noch nicht gesetzt. Bodenpunkt in der ersten Aufnahme auf der Karte waehlen.")
        self.field_origin_label.setWordWrap(True);layout.addWidget(self.field_origin_label)
        self.field_table=QTableWidget(0,5)
        self.field_table.setHorizontalHeaderLabels(["ID","Status","x [px]","y [px]","Sichtungen"])
        self.field_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.field_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.field_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.field_table.verticalHeader().hide();self.field_table.setMaximumHeight(175)
        self.field_table.itemSelectionChanged.connect(self.show_field_object)
        layout.addWidget(self.field_table,1)
        self.field_details=QLabel("Farbziele sind noch keine verifizierten Eimerklassen.")
        self.field_details.setWordWrap(True);layout.addWidget(self.field_details)
        note=QLabel("x nach rechts, y nach oben · Ausrichtung der ersten Aufnahme · Pixel, noch keine Meter/GPS.\nGruene Kontur: aufgenommene Bildflaeche, keine bestaetigte Feldgrenze. Cyan: zuletzt registrierte Aufnahme.")
        note.setWordWrap(True);note.setStyleSheet("color: #65798e; font-size: 11px;");layout.addWidget(note)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page)
        scroll.setStyleSheet("QScrollArea {border: none;}")
        self.field_tab_index=self.live_tabs.addTab(scroll,"Feldkarte")
        self.live_tabs.setCurrentIndex(self.field_tab_index)
        self.live_splitter.setSizes([780,680]);self.field_ready=True

    def update_frame(self,frame,frame_index=None,video_time=None):
        self.current_frame_index=frame_index;self.current_video_time=video_time
        self.current_canvas_frame=frame.copy()
        detections,masks,_=detect_color_targets(frame,self.field_profile)
        display=frame.copy()
        if self.preview_mode=="mask":
            mask=np.zeros(frame.shape[:2],np.uint8)
            for value in masks.values():mask|=value
            display=cv2.cvtColor(mask,cv2.COLOR_GRAY2BGR)
        elif self.preview_mode=="overlay":
            for detection in detections:
                x,y,w,h=detection["bbox"]
                cv2.rectangle(display,(x,y),(x+w,y+h),(225,150,30),2)
                cv2.putText(display,detection["class_label"],(x,max(16,y-7)),cv2.FONT_HERSHEY_SIMPLEX,.48,(0,0,0),3,cv2.LINE_AA)
                cv2.putText(display,detection["class_label"],(x,max(16,y-7)),cv2.FONT_HERSHEY_SIMPLEX,.48,(255,200,40),1,cv2.LINE_AA)
        self.scene.setSceneRect(0,0,frame.shape[1],frame.shape[0])
        self.pixmap_item.setPixmap(pixmap(display))

    def change_preview(self):
        self.preview_mode=self.field_preview.currentData()
        if self.packet:self.update_frame(self.packet.frame,self.packet.frame_index,self.packet.media_time_seconds)

    def consume(self,packet):
        super().consume(packet)
        if self.field_worker:self.field_worker.submit(packet)

    def poll_frames(self):
        super().poll_frames()
        if self.field_ready:self.poll_field()

    def poll_field(self):
        worker=self.field_worker
        for event in worker.take_events():
            if event["code"]=="FIELD_MAP_ERROR":self.field_status.setText(event["message"])
            elif event["code"]=="FIELD_MAP_EXPORT":self.field_status.setText("Karte exportiert: "+event["message"])
        snapshot=worker.snapshot()
        if snapshot is None or snapshot is self.field_snapshot:return
        self.field_snapshot=snapshot
        self.field_status.setText(f"{snapshot['message']}\n{snapshot['keyframes']} Kartenbilder · {snapshot['samples']} Pruefbilder · "
                                 f"{snapshot['covered_pixels']} belegte Kartenpixel · Hintergrund: {snapshot.get('work_ms',0):.0f} ms")
        if snapshot["image"] is not None:self.field_map_view.show_image(snapshot["image"])
        else:self.field_map_view.scene().clear()
        if snapshot["origin_anchor"] is None:
            self.field_origin_label.setText("Ursprung fehlt: 'Ursprung waehlen', dann Bodenstelle im ersten Sichtbereich anklicken.")
        else:
            self.field_origin_label.setText("Fester Ursprung (0,0) gewaehlt · Objektpositionen relativ dazu · Pixel")
        self.field_table.blockSignals(True);self.field_table.setRowCount(len(snapshot["objects"]))
        for row,obj in enumerate(snapshot["objects"]):
            point=obj["relative_point"]
            values=[obj["object_id"],"mehrfach" if obj["status"]=="confirmed" else "vorlaeufig",
                    f"{point[0]:.1f}" if point else "—",f"{point[1]:.1f}" if point else "—",str(obj["views"])]
            for column,value in enumerate(values):self.field_table.setItem(row,column,QTableWidgetItem(value))
        self.field_table.blockSignals(False)

    def toggle_mapping(self):
        self.field_worker.enabled=not self.field_worker.enabled
        self.field_start_button.setText("Kartierung pausieren" if self.field_worker.enabled else "Kartierung fortsetzen")
        self.field_status.setText("Kartierung im Hintergrund aktiv." if self.field_worker.enabled else "Kartierung pausiert; Karte und Objektliste bleiben erhalten.")
        if self.field_worker.enabled and self.packet:self.field_worker.submit(self.packet)

    def choose_origin(self,x,y):
        if not self.field_origin_button.isChecked() or self.field_snapshot is None:return
        try:
            point=project_points(self.field_snapshot["canvas_to_anchor"],[[x,y]])[0]
            width,height=self.field_snapshot["anchor_size"]
            if not (0<=point[0]<width and 0<=point[1]<height):raise ValueError("Bodenstelle innerhalb der ersten Aufnahme waehlen.")
            self.field_worker.command("origin",point.tolist());self.field_origin_button.setChecked(False)
        except (ValueError,TypeError) as exc:self.field_status.setText(str(exc))

    def show_field_object(self):
        row=self.field_table.currentRow()
        if self.field_snapshot is None or not 0<=row<len(self.field_snapshot["objects"]):return
        obj=self.field_snapshot["objects"][row];point=obj["relative_point"]
        position=f"({point[0]:.1f}, {point[1]:.1f}) px relativ zu (0,0)" if point else "Ursprung zuerst waehlen"
        self.field_details.setText(f"{obj['object_id']} · {obj['class_label']}: {position}\n{obj['views']} registrierte Quellbilder; zuletzt bei Quellzeit {obj['last_seen_source_time']:.2f} s. Farbkontur-Schwerpunkt, kein verifizierter Bodenkontaktpunkt.")

    def export_field(self,filename=None):
        if not filename:
            filename=QFileDialog.getExistingDirectory(self,"Leeren Ordner fuer Kartenexport waehlen")
        if filename:self.field_worker.command("export",str(filename))

    def new_mapping(self):
        if self.field_snapshot and self.field_snapshot["keyframes"]:
            reply=QMessageBox.question(self,"Neue Teilkarte","Aktuelle Karte zuerst exportieren. Jetzt eine neue Teilkarte beginnen?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
            if reply!=QMessageBox.Yes:return
        self.field_worker.command("reset")

    def shutdown(self):
        if self.field_worker:self.field_worker.close()
        super().shutdown()
