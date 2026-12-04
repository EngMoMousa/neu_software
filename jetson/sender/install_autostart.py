"""Install the camera-only boot service on the Jetson; Python 3.6 compatible."""

import argparse
import grp
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile


SERVICE = "uav-camera-sender.service"


def quote(value, executable=False):
    text = str(value)
    if any(char in text for char in ("\n", "\r", "\x00")):
        raise ValueError("Unzulässiges Zeichen im Dienstpfad.")
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    if executable:
        text = text.replace("$", "$$")
    return '"' + text + '"'


def service_text(directory, username):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]*\$?", username) or username == "root":
        raise ValueError("Dienst muss unter einem regulären Jetson-Benutzer laufen, zum Beispiel mb.")
    scalar_directory = str(directory)
    if (not Path(scalar_directory).is_absolute() or scalar_directory != scalar_directory.strip()
            or scalar_directory.endswith("\\") or any(char in scalar_directory for char in ("\n", "\r", "\x00"))):
        raise ValueError("Ungültiger absoluter Senderordner für WorkingDirectory.")
    # systemd 237's WorkingDirectory parser takes one scalar path, not quoted argv.
    # ExecStart below has separate argument quoting and dollar expansion rules.
    scalar_directory = scalar_directory.replace("%", "%%")
    return """[Unit]
Description=UAV USB camera sender with automatic reconnect
Wants=network-online.target tailscaled.service
After=network-online.target tailscaled.service
StartLimitIntervalSec=0

[Service]
Type=simple
User={user}
SupplementaryGroups=video
WorkingDirectory={directory}
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONIOENCODING=utf-8
Environment=GROUND_IP=100.89.99.65
Environment=RECEIVER_ID=pcB-direct
EnvironmentFile=-/etc/default/uav-camera-sender
ExecStart=/usr/bin/python3 -u {script} --directory {argument}
Restart=always
RestartSec=5
KillMode=control-group
TimeoutStopSec=15
StandardOutput=journal
StandardError=journal
SyslogIdentifier=uav-camera-sender

[Install]
WantedBy=multi-user.target
""".format(user=username, directory=scalar_directory,
           script=quote(Path(directory) / "autostart_sender.py", True), argument=quote(directory, True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", default=os.environ.get("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name)
    parser.add_argument("--print-unit", action="store_true", help="Nur die Dienstdatei anzeigen, nichts installieren")
    options = parser.parse_args()
    directory = Path(__file__).resolve().parent
    try:
        unit = service_text(directory, options.user)
    except ValueError as exc:
        parser.error(str(exc))
    if options.print_unit:
        print(unit, end="")
        return 0
    if sys.platform != "linux" or not Path("/run/systemd/system").is_dir():
        parser.error("Installation auf dem Jetson unter Linux mit systemd ausführen.")
    if os.geteuid() != 0:
        return subprocess.call(["sudo", "/usr/bin/python3", str(Path(__file__).resolve()), "--user", options.user])
    account = pwd.getpwnam(options.user)
    grp.getgrnam("video")
    for name in ("autostart_sender.py", "start_browser_stream.sh", "jetson_sender.py", "jetson_pipeline.py"):
        if not (directory / name).is_file():
            parser.error("Aktuellen vollständigen Senderordner kopieren; Datei fehlt: " + name)
    target = Path("/etc/systemd/system") / SERVICE
    # Validate before changing the active service or the Tailscale boot setting.
    with tempfile.TemporaryDirectory(prefix="uav-autostart-") as temporary:
        candidate = Path(temporary) / SERVICE
        candidate.write_text(unit, encoding="utf-8")
        subprocess.check_call(["systemd-analyze", "verify", str(candidate)])
    if target.exists():
        subprocess.check_call(["systemctl", "stop", SERVICE])
    target.write_text(unit, encoding="utf-8")
    target.chmod(0o644)
    config = Path("/etc/default/uav-camera-sender")
    if not config.exists():
        config.write_text("# Eine oder mehrere Bodenstationen mit Komma getrennt: GROUND_IP=TABLET_IP,MAC_IP\n"
                          "GROUND_IP=100.89.99.65\nRECEIVER_ID=pcB-direct\n"
                          "SENDER_RETRY_SECONDS=5\nSENDER_CONNECT_TIMEOUT=60\n", encoding="utf-8")
        config.chmod(0o644)
    # The service uses the existing user's local Python packages; no login/autologin is needed.
    lock = directory / ".autostart.lock"
    lock.touch(exist_ok=True)
    os.chown(str(lock), account.pw_uid, account.pw_gid)
    subprocess.check_call(["systemctl", "daemon-reload"])
    if subprocess.call(["systemctl", "cat", "tailscaled.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
        subprocess.check_call(["systemctl", "enable", "--now", "tailscaled.service"])
    subprocess.check_call(["systemctl", "enable", "--now", SERVICE])
    subprocess.check_call(["systemctl", "is-active", SERVICE])
    print("Autostart installiert. Kamera-Sender wartet gegebenenfalls auf die Bodenstation.")
    print("Protokoll: journalctl -u " + SERVICE + " -f")
    print("Ein aktiver Dienst ist noch kein Nachweis eines erfolgreichen Livebilds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
