"""Package the exact replay sources; source videos are downloaded by checksum."""

import hashlib
import json
from pathlib import Path
import zipfile


def create_snapshot(base, target):
    base = Path(base)
    names = {path.name for path in base.glob("*.py")}
    names.update({"requirements.txt", "run_demo.sh", "run_transfer_evaluation.sh",
                  "testdata/sources.json", "testdata/transfer_protocol.json"})
    for pattern in ("profiles/*.json", "testdata/annotations/*.json"):
        names.update(str(path.relative_to(base)) for path in base.glob(pattern))
    entries = {name: (base / name).read_bytes() for name in sorted(names)}
    entries["REPLAY.txt"] = (
        "Frozen first-transfer check. Extract this archive into a new folder.\n"
        "Create a Python virtual environment, install requirements.txt, then run:\n"
        "python run_transfer_evaluation.py --refresh --gui-check\n"
        "Alternatively: bash run_transfer_evaluation.sh --refresh --gui-check\n"
        "The source video is downloaded and verified by SHA-256.\n"
        "No source video or virtual environment is included. Dependencies must be available.\n"
        "This is the original experiment snapshot, not the current development version.\n"
    ).encode()
    manifest = {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()}
    entries["SNAPSHOT_SHA256.json"] = (json.dumps(manifest, indent=2)+"\n").encode()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return manifest
