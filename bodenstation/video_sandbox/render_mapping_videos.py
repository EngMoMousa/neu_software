"""Render explanatory videos from verified map artifacts and the controlled target scene."""

import argparse
from bisect import bisect_right
from fractions import Fraction
import hashlib
import json
from pathlib import Path

import av
import cv2
import numpy as np

from field_mapping import FieldMapEngine
from run_field_mapping_demo import make_scene, validate_result
from stitching import compose, corners, project_points

BASE = Path(__file__).resolve().parent
WIDTH, HEIGHT = 1600, 900
INK, TEAL, MUTED = (65, 46, 24), (128, 115, 0), (128, 110, 91)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def text(image, value, point, size=.7, color=INK, thickness=1):
    cv2.putText(image, value, point, cv2.FONT_HERSHEY_SIMPLEX, size, color, thickness, cv2.LINE_AA)


def fit(image, source, box):
    x, y, w, h = box
    cv2.rectangle(image, (x, y), (x+w, y+h), (31, 28, 20), -1)
    scale = min(w/source.shape[1], h/source.shape[0])
    nw, nh = round(source.shape[1]*scale), round(source.shape[0]*scale)
    resized = cv2.resize(source, (nw, nh), interpolation=cv2.INTER_AREA)
    ox, oy = x+(w-nw)//2, y+(h-nh)//2
    image[oy:oy+nh, ox:ox+nw] = resized


def panel(source, mosaic, title, subtitle, left_title, right_title, lines, progress):
    image = np.full((HEIGHT, WIDTH, 3), (249, 246, 241), np.uint8)
    text(image, "BODENSTATION / KAMERA & KARTIERUNG", (32, 32), .55, MUTED)
    text(image, title, (32, 81), 1.18, INK, 2)
    text(image, subtitle, (32, 118), .65, TEAL)
    for x in (28, 808):
        cv2.rectangle(image, (x, 151), (x+764, 729), (255, 255, 255), -1)
        cv2.rectangle(image, (x, 151), (x+764, 729), (228, 217, 203), 1)
    text(image, left_title, (48, 184), .68, INK, 2)
    text(image, right_title, (828, 184), .68, INK, 2)
    fit(image, source, (48, 205, 724, 504))
    fit(image, mosaic, (828, 205, 724, 504))
    for index, line in enumerate(lines):
        text(image, line, (32, 766+index*29), .64, INK if index == 0 else MUTED)
    cv2.rectangle(image, (32, 853), (1568, 860), (221, 214, 204), -1)
    cv2.rectangle(image, (32, 853), (32+round(1536*progress), 860), TEAL, -1)
    text(image, "Pixelkarte / kein GPS, kein vermessenes Orthofoto / keine Flugsteuerung", (32, 884), .53, MUTED)
    return image


class Movie:
    def __init__(self, path, rate):
        self.path = Path(path)
        self.container = av.open(str(path), "w")
        self.stream = self.container.add_stream("libx264", rate=rate)
        self.stream.width, self.stream.height = WIDTH, HEIGHT
        self.stream.pix_fmt = "yuv420p"
        self.stream.options = {"crf": "20", "preset": "fast"}
        self.count = 0

    def write(self, image):
        for packet in self.stream.encode(av.VideoFrame.from_ndarray(image, format="bgr24")):
            self.container.mux(packet)
        self.count += 1

    def close(self):
        for packet in self.stream.encode():
            self.container.mux(packet)
        self.container.close()


def field_video(output):
    bundle = BASE / "test_results/video_mapping_field_823"
    summary = json.loads((bundle / "summary.json").read_text())
    transforms = json.loads((bundle / "transforms.json").read_text())
    manifest = json.loads((bundle / "manifest.json").read_text())
    for name, expected in manifest.items():
        if Path(name).name != name or digest(bundle/name) != expected:
            raise ValueError("Gespeichertes Kartenbuendel veraendert: " + name)
    for name, expected in summary["provenance"]["code_sha256"].items():
        if digest(BASE/name) != expected:
            raise ValueError("Kartenverarbeitung hat sich veraendert: " + name)
    source = json.loads((BASE/"testdata/video_mapping_sources.json").read_text())["field_823"]
    video = BASE / "testdata/stitching" / source["filename"]
    if digest(video) != source["sha256"]:
        raise ValueError("Feldvideo stimmt nicht mit der dokumentierten Quelle ueberein.")
    final_shift = np.asarray(transforms["anchor_to_map"])
    final_size = tuple(transforms["canvas_size"])
    frames = transforms["frames"]
    images = [cv2.imread(str(bundle/f"frame_{i:02d}.png")) for i in range(len(frames))]
    anchors = [np.linalg.inv(final_shift) @ np.asarray(row["working_frame_to_map"]) for row in frames]
    states = []
    origin = project_points(final_shift, [[480., 270.]])[0]
    for count in range(1, len(images)+1):
        result = compose(images[:count], anchors[:count])
        shift = final_shift @ np.linalg.inv(result.anchor_to_map)
        mosaic = cv2.warpPerspective(result.image, shift, final_size)
        polygon = project_points(np.asarray(frames[count-1]["working_frame_to_map"]), corners(images[count-1].shape))
        cv2.polylines(mosaic, [np.rint(polygon).astype(np.int32)], True, (255, 225, 40), 3)
        center = tuple(np.rint(origin).astype(int))
        cv2.drawMarker(mosaic, center, (0, 220, 255), cv2.MARKER_CROSS, 32, 3)
        cv2.putText(mosaic, "(0,0)", (center[0]+18, center[1]-12), cv2.FONT_HERSHEY_SIMPLEX,
                    .8, (0, 220, 255), 2, cv2.LINE_AA)
        states.append(mosaic)
        print("Feldkarte: {}/{} Ansichten nachgespielt".format(count, len(images)), flush=True)
    capture = cv2.VideoCapture(str(video))
    rate = Fraction(24000, 1001)
    movie = Movie(output/"feld_kartierung.mp4", rate)
    indices = summary["selected_frame_indices"]
    index = 0
    try:
        while True:
            ok, source_image = capture.read()
            if not ok:
                break
            state = bisect_right(indices, index)-1
            screen = panel(source_image, states[state], "Aus einem Luftvideo entsteht eine Feldkarte",
                "ECHTES FELDVIDEO / nachgespielter Kartenaufbau aus vorhandenen Transformationen",
                "Aufnahme / {:.1f} s".format(index/float(rate)),
                "Gemeinsame Karte / {} von {} Kartenbildern".format(state+1, len(images)),
                ["Gelb: Beispielursprung (0,0) / Cyan: zuletzt registrierter Bildbereich",
                 "Schwarz: bisher nicht kartiert / hier keine bestaetigten Eimer markiert",
                 "Quelle: Mixkit 823 / Replay der gespeicherten Verarbeitung, keine Echtzeitmessung"],
                index/(summary["video_info"]["total_frames"]-1))
            movie.write(screen)
            index += 1
        for _ in range(72):
            movie.write(screen)
        cv2.imwrite(str(output/"feld_vorschau.png"), screen)
    finally:
        capture.release()
        movie.close()
    return dict(kind="real_field_video_replay", source=source, source_frames=index,
                keyframes=len(images), output_frames=movie.count, fps=float(rate),
                limitations="Existing offline transforms replayed; no new live timing, bucket or real ground accuracy proof.")


def target_video(output):
    images, truth = make_scene()
    engine = FieldMapEngine(json.loads((BASE/"profiles/field_blue.json").read_text()))
    states = []
    for index, image in enumerate(images):
        engine.process(image, "synthetic-field-scene", index*30, float(index), "synthetic_field_scene")
        if index == 0:
            engine.set_origin(truth["origin_first_image"])
        states.append(engine.snapshot())
    validation = validate_result(engine, truth)
    final = states[-1]
    final_size = (final["image"].shape[1], final["image"].shape[0])
    final_shift = np.linalg.inv(final["canvas_to_anchor"])
    movie = Movie(output/"objekte_und_ursprung.mp4", 24)
    try:
        for index, (image, state) in enumerate(zip(images, states)):
            aligned = cv2.warpPerspective(state["image"], final_shift @ state["canvas_to_anchor"], final_size)
            objects = " / ".join("{}: ({:.0f}, {:.0f}) px".format(obj["object_id"], *obj["relative_point"])
                                 for obj in state["objects"])
            note = ("Spaetes Ziel entdeckt: T002 wird in die gemeinsame Karte eingetragen" if index in (3, 4)
                    else "Rueckkehr: T002 ist nicht mehr im Kamerabild, bleibt aber auf der Karte" if index == 5
                    else "Die Kameraansicht aendert sich, der gewaehlte Ursprung bleibt fest")
            screen = panel(image, aligned, "Fester Ursprung und dauerhaft gespeicherte Objektpositionen",
                "SYNTHETISCHER KONTROLLVERSUCH / blaue Marker, keine echten Eimer oder Flugbilder",
                "Kontrollansicht {} von 6".format(index+1), "Karte mit Ursprung und Objekt-IDs",
                [objects, note, "Sechs bekannte Bodenansichten / Positionen in Pixeln / keine Meter oder GPS"],
                (index+1)/len(images))
            for _ in range(72):
                movie.write(screen)
        for _ in range(48):
            movie.write(screen)
        cv2.imwrite(str(output/"objekte_vorschau.png"), screen)
    finally:
        movie.close()
    return dict(kind="synthetic_late_target_replay", output_frames=movie.count, fps=24,
                controlled_validation=validation, limitations=truth["kind"])


def verify_movie(path, expected):
    count = 0
    with av.open(str(path)) as container:
        for frame in container.decode(video=0):
            if (frame.width, frame.height) != (WIDTH, HEIGHT):
                raise ValueError("Unerwartete Videogroesse.")
            count += 1
    if count != expected:
        raise ValueError("Videodekodierung unvollstaendig.")
    return dict(decoded_frames=count, size=[WIDTH, HEIGHT], sha256=digest(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=BASE/"demo_videos/kartierung_20261113")
    args = parser.parse_args()
    output = args.output_dir.expanduser().resolve()
    if output.exists() and any(output.iterdir()):
        parser.error("Bestehende Videos erhalten; neuen --output-dir waehlen.")
    output.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)
    reports = {"feld_kartierung.mp4": field_video(output), "objekte_und_ursprung.mp4": target_video(output)}
    for name, report in reports.items():
        report["verification"] = verify_movie(output/name, report["output_frames"])
    (output/"video_nachweis.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2)+"\n")
    print("Videos erstellt und vollstaendig dekodiert: " + str(output), flush=True)


if __name__ == "__main__":
    main()
