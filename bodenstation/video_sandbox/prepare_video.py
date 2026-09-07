import argparse
from pathlib import Path

import cv2


def even(value):
    value = int(round(value))
    return value if value % 2 == 0 else value - 1


def output_size(width, height, max_width, max_height):
    scale = min(max_width / width, max_height / height, 1.0)
    return max(2, even(width * scale)), max(2, even(height * scale))


def parse_args():
    parser = argparse.ArgumentParser(description="Prepare a smaller video copy for the local sandbox.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default="")
    parser.add_argument("--max-width", type=int, default=1280)
    parser.add_argument("--max-height", type=int, default=720)
    parser.add_argument("--target-fps", type=float, default=30.0)
    return parser.parse_args()


def main():
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    output_path = Path(args.output) if args.output else Path(__file__).resolve().parent / f"prepared_{input_path.stem}.mp4"
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(input_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open {input_path}")

    source_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    source_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    source_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    target_width, target_height = output_size(source_width, source_height, args.max_width, args.max_height)
    target_fps = min(args.target_fps, source_fps)

    writer = cv2.VideoWriter(
        str(output_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        target_fps,
        (target_width, target_height),
    )
    if not writer.isOpened():
        cap.release()
        raise RuntimeError(f"OpenCV could not create {output_path}")

    written = 0
    frame_index = 0
    next_output_time = 0.0
    output_step = 1.0 / target_fps

    print(f"Input:  {input_path}")
    print(f"Output: {output_path}")
    print(f"Size:   {source_width}x{source_height} -> {target_width}x{target_height}")
    print(f"FPS:    {source_fps:.2f} -> {target_fps:.2f}")

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        source_time = frame_index / source_fps
        frame_index += 1
        if source_time + 1e-6 < next_output_time:
            continue

        resized = cv2.resize(frame, (target_width, target_height), interpolation=cv2.INTER_AREA)
        writer.write(resized)
        written += 1
        next_output_time += output_step

        if written % 100 == 0:
            print(f"Written frames: {written}")

    cap.release()
    writer.release()

    print(f"Done. Written frames: {written}/{total_frames}")


if __name__ == "__main__":
    main()
