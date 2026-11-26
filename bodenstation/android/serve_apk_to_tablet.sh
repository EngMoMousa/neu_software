#!/usr/bin/env bash
# Serves a downloaded bodenstation-android.apk over local WLAN/Tailscale so the
# Android tablet can install it via browser without a USB cable and without logging into GitHub.
set -euo pipefail

PORT="${PORT:-8090}"
APK_PATH="${1:-}"

if [ -z "$APK_PATH" ]; then
  for candidate in \
    "$HOME/Downloads/bodenstation-android.apk" \
    "$HOME/Downloads/app-release.apk" \
    "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/app/build/outputs/apk/release/app-release.apk"; do
    if [ -f "$candidate" ]; then
      APK_PATH="$candidate"
      break
    fi
  done
fi

if [ -z "$APK_PATH" ] || [ ! -f "$APK_PATH" ]; then
  echo "Keine APK-Datei gefunden." >&2
  echo "Aufruf: bash bodenstation/android/serve_apk_to_tablet.sh ~/Downloads/bodenstation-android.apk" >&2
  exit 1
fi

python3 - "$APK_PATH" "$PORT" <<'PY'
import http.server
import os
import pathlib
import socket
import socketserver
import sys

apk = pathlib.Path(sys.argv[1]).resolve()
port = int(sys.argv[2])
apk_bytes = apk.read_bytes()

def discover_ips():
    ips = []
    # Try routing probe for default LAN interface
    for target in ("100.100.100.100", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((target, 80))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
        except OSError:
            pass
    return ips or ["127.0.0.1"]

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            html = f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>UAV Bodenstation APK</title>
<style>
body{{font-family:system-ui,sans-serif;background:#0b1220;color:#f1f5f9;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:20px}}
.card{{background:#141e30;border:1px solid #2b3b58;border-radius:16px;padding:28px;max-width:420px;width:100%;text-align:center}}
a.btn{{display:inline-block;margin-top:18px;padding:16px 26px;background:#38bdf8;color:#0b1220;font-weight:700;font-size:18px;text-decoration:none;border-radius:12px}}
p{{color:#94a3b8;font-size:14px;line-height:1.5}}
</style></head><body><div class="card">
<h2>UAV Bodenstation (Android)</h2>
<p>Datei: <b>{apk.name}</b> ({len(apk_bytes)/1048576:.1f} MB)</p>
<a class="btn" href="/bodenstation-android.apk">APK jetzt herunterladen</a>
<p>Danach Datei antippen und „Installieren“ waehlen (kein Kabel, kein GitHub-Login noetig).</p>
</div></body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif self.path.startswith("/bodenstation-android.apk"):
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Disposition", 'attachment; filename="bodenstation-android.apk"')
            self.send_header("Content-Length", str(len(apk_bytes)))
            self.end_headers()
            self.wfile.write(apk_bytes)
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        print(f"[Tablet-Download] {self.address_string()} - {fmt % args}", flush=True)

socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("0.0.0.0", port), Handler) as httpd:
    print("\n=== APK-Download fuer das Android-Tablet bereit (kein Kabel, kein GitHub-Login) ===")
    print(f"Datei: {apk} ({len(apk_bytes)/1048576:.1f} MB)\n")
    print("Auf dem Android-Tablet im Browser eine dieser Adressen oeffnen:")
    for ip in discover_ips():
        print(f"  ->  http://{ip}:{port}")
    print("\nZum Beenden Strg+C druecken.\n", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer beendet.")
PY
