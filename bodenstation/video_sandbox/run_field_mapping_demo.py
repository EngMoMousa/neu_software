"""Controlled late-target/return-flight scene; synthetic input, no drone or real camera."""

import argparse
import json
import os
from pathlib import Path
import time

import cv2
import numpy as np

from field_mapping import FieldMapEngine
from run_stitching import BASE,digest,write_manifest


def make_scene():
    rng=np.random.default_rng(20261105)
    gray=cv2.GaussianBlur(rng.integers(30,200,(620,1100),dtype=np.uint8),(3,3),0)
    ground=cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)
    for y in range(40,600,65):
        for x in range(20,1050,90):cv2.putText(ground,f"{x}:{y}",(x,y),cv2.FONT_HERSHEY_SIMPLEX,.35,(230,230,230),1)
    targets=[dict(id="near",world_point=[250.,180.]),dict(id="late",world_point=[760.,300.])]
    for target in targets:cv2.circle(ground,tuple(map(int,target["world_point"])),12,(220,65,20),-1)
    images=[];known=[]
    for x in [160,0,160,320,480,160]:
        matrix=np.array([[1.,0,-x],[0,1.,-80],[0,0,1.]])
        images.append(cv2.warpPerspective(ground,matrix,(500,360)));known.append(matrix)
    truth=dict(kind="synthetic textured ground and colored circles, not real buckets",targets=targets,
               world_to_source=[m.tolist() for m in known],origin_first_image=[100.,100.],
               expected_relative_points=dict(near=[-10.,0.],late=[500.,-120.]),
               late_first_visible_view=3,late_not_visible_in_final_view=True)
    return images,truth


def validate_result(engine,truth):
    objects=engine.snapshot()["objects"]
    confirmed=[o for o in objects if o["status"]=="confirmed"]
    if len(confirmed)!=2:raise ValueError("Kontrollversuch erwartet genau zwei mehrfach gesehene Farbziele.")
    rows=[];used=set()
    for name,expected in truth["expected_relative_points"].items():
        choices=sorted((float(np.linalg.norm(np.asarray(o["relative_point"])-expected)),i) for i,o in enumerate(confirmed))
        error,index=choices[0]
        if error>2. or index in used:raise ValueError("Kontrollziel falsch kartiert: "+name)
        used.add(index);obj=confirmed[index]
        rows.append(dict(truth_id=name,object_id=obj["object_id"],error_px=error,views=obj["views"],relative_point=obj["relative_point"]))
    return dict(passed=True,targets=rows,max_error_px=max(r["error_px"] for r in rows),
                scope="Known synthetic geometry only; not real bucket, field boundary or GPS accuracy.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show",action="store_true")
    parser.add_argument("--gui-check",action="store_true")
    parser.add_argument("--output-dir",type=Path,default=BASE/"test_results/live_field_map_synthetic")
    options=parser.parse_args()
    if options.gui_check:os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    cv2.setNumThreads(1)
    output=options.output_dir.expanduser().resolve()
    existing=output.exists() and any(output.iterdir())
    images,truth=make_scene()
    profile_path=BASE/"profiles/field_blue.json"
    provenance=dict(profile_sha256=digest(profile_path),
        code_sha256={name:digest(BASE/name) for name in ("field_mapping.py","live_field_mapping.py","run_field_mapping_demo.py")})
    if existing:
        saved=json.loads((output/"validation.json").read_text())
        manifest=json.loads((output/"manifest.json").read_text())
        required={"summary.json","objects.json","objects.csv","transforms.json","coverage_contours.json", "validation.json",
                  "ground_truth.json","object_map.png","mosaic.png","valid_mask.png","coverage_count.png","decisions.json"}
        if not required.issubset(manifest) or any(saved.get(key)!=value for key,value in provenance.items()):
            raise ValueError("Gespeicherter Kontrollversuch passt nicht; neuen --output-dir waehlen.")
        for name,expected in manifest.items():
            if Path(name).name!=name or digest(output/name)!=expected:
                raise ValueError("Kontrollversuch wurde veraendert: "+name)
    engine=FieldMapEngine(json.loads(profile_path.read_text()))
    for index,image in enumerate(images):
        engine.process(image,"synthetic-field-scene",index*30,float(index),"synthetic_field_scene")
        if index==0:engine.set_origin(truth["origin_first_image"])
    validation=validate_result(engine,truth)
    if not existing:
        engine.export(output)
        (output/"ground_truth.json").write_text(json.dumps(truth,indent=2)+"\n")
        (output/"validation.json").write_text(json.dumps(dict(**validation,**provenance),indent=2)+"\n")
    print(json.dumps(validation,indent=2),flush=True)
    if options.show or options.gui_check:
        from PySide6.QtWidgets import QApplication,QLabel
        from live_field_mapping import FieldMappingLiveWidget
        from live_frame_bridge import LatestFrames,LivePacket
        from run_live_analysis import sandbox_args
        app=QApplication.instance() or QApplication([])
        widget=FieldMappingLiveWidget(sandbox_args(BASE/"profiles/live_white.json"),LatestFrames(input_mode="jetson-webrtc"))
        banner=QLabel("SYNTHETISCHER KONTROLLVERSUCH · zwei blaue Marker · kein echter Jetson/Flug")
        banner.setStyleSheet("color: #9a5700; font-weight: bold;")
        widget.layout().insertWidget(0,banner);widget.show();app.processEvents()
        widget.field_worker.enabled=True
        for index,image in enumerate(images):
            packet=LivePacket(frame=image,stream_id="synthetic-field-scene",frame_index=index*30,media_time_seconds=float(index),
                presented_frames=None,received_monotonic=time.monotonic(),jpeg_sha256="",encode_age_ms=None,source_kind="synthetic_field_scene")
            widget.consume(packet)
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                app.processEvents();widget.poll_field()
                snap=widget.field_worker.snapshot()
                if snap and snap["source_frame_index"]==index*30:break
                time.sleep(.005)
            else:raise ValueError("Feldkarten-GUI: Hintergrundverarbeitung lief ins Zeitlimit.")
            if index==0:
                widget.field_worker.command("origin",truth["origin_first_image"])
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            app.processEvents();widget.poll_field()
            if widget.field_snapshot and widget.field_snapshot["origin_anchor"] is not None:break
            time.sleep(.005)
        widget.field_status.setText("Kontrollversuch abgeschlossen: spaetes Ziel bleibt nach Rueckkehr kartiert.")
        widget.status_value_label.setText("Synthetischer Kontrollversuch")
        widget.video_size_label.setText("Synthetische Kontrollbilder · 500 × 360")
        widget.source_footer.setText("Quelle: synthetische Bodenebene und Farbmarker · keine Kamera, kein echter WebRTC-Empfang und keine Hardware-Latenzmessung.")
        widget.frame_notice.setText("Letztes Kontrollbild · der spaet entdeckte Marker liegt ausserhalb dieses Bilds und bleibt auf der Karte.")
        widget.rate_labels["input"].setText("synthetisch")
        widget.rate_labels["analysis"].setText("Kontrollbilder")
        widget.rate_labels["age"].setText("Replay beendet")
        widget.timer.stop();widget.field_worker.enabled=False
        from PySide6.QtCore import QTimer
        demo_timer=QTimer(widget);demo_timer.timeout.connect(widget.poll_field);demo_timer.start(50)
        widget.field_start_button.setText("Replay abgeschlossen");widget.field_start_button.setEnabled(False)
        if options.gui_check:
            assert widget.field_table.rowCount()==2
            widget.field_table.selectRow(1);widget.resize(1510,960);app.processEvents()
            widget.grab().save(str(output/"viewer_gui.png"))
            widget.resize(1152,720);app.processEvents()
            widget.grab().save(str(output/"viewer_small.png"))
            (output/"gui_check.json").write_text(json.dumps(dict(rendered=True,objects=2,source_kind="synthetic_field_scene",asynchronous_mapping=True),indent=2)+"\n")
            widget.close();app.processEvents()
        else:
            app.exec()
    if not existing or options.gui_check:write_manifest(output)
    return 0


if __name__=="__main__":
    try:raise SystemExit(main())
    except (OSError,ValueError) as exc:raise SystemExit(str(exc))
