# Neu-Software fuer UAV Videoverbindung

Diese Struktur trennt sauber zwischen Bodenstation und Jetson.

```text
neu_software/
  bodenstation/
    empfaenger/
    signaling_server/
  jetson/
    sender/
```

## Aktueller Wiedereinstieg (15.10.2026)

Tailscale ist auf dem Mac eingerichtet (zuletzt `100.89.99.65`). Der Jetson ist
noch nicht verfuegbar; Netzwerk- und Livevideotest mit ihm stehen aus.
Den dokumentierten Stand und die naechsten Mac-/Linux-Schritte zuerst in
[bodenstation/ANLEITUNG_TAILSCALE_TEST.md](bodenstation/ANLEITUNG_TAILSCALE_TEST.md) lesen.

## Ablauf

1. Auf der Bodenstation den Signaling-Server starten.
2. Auf der Bodenstation den Empfaenger starten und in der GUI `Verbinden` klicken.
3. Auf dem Jetson den Sender starten.

Der Signaling-Server uebertraegt nur SDP- und ICE-Nachrichten. Das Videobild wird danach per WebRTC direkt zwischen Jetson und Bodenstation uebertragen.

## Erster Test

Fuer den ersten Test muessen Bodenstation und Jetson im gleichen WLAN oder Ethernet-Netz sein.

Auf der Bodenstation die IP-Adresse ermitteln:

```powershell
ipconfig
```

Beispiel:

```text
192.168.1.50
```

Dann auf dem Jetson diese Adresse verwenden:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
```

Wenn Bodenstation und Jetson spaeter ueber Mobilfunk, verschiedene Router oder Internet verbunden sind, wird wahrscheinlich ein TURN-Server benoetigt.

## CI/CD mit GitHub Actions

Bei Push auf `main` und bei Pull Requests prueft CI alle versionierten Python-Dateien
mit Python 3.10 und 3.12 sowie die Bash-Skripte auf Syntaxfehler. Der Signaling-Server
wird unter Windows und Linux mit Node.js 22 installiert und per WebSocket getestet:
Registrierung, SDP/ICE, ungueltige Nachrichten und Wiederverbindung.

Lokaler Signaling-Test:

```powershell
cd bodenstation/signaling_server
npm ci
npm test
```

Ein Versions-Tag startet die gleichen Pruefungen und veroeffentlicht erst bei Erfolg
ein GitHub-Release mit `bodenstation.zip`, `jetson.tar.gz` und `SHA256SUMS.txt`:

```powershell
git push origin main
git tag v0.1.0
git push origin v0.1.0
```

Fuer weitere Releases eine neue Versionsnummer verwenden. Die Pakete enthalten
Quellcode, keine vorinstallierten Abhaengigkeiten oder Modellgewichte. Die Installation
erfolgt nach den Anleitungen in den jeweiligen Ordnern. Es werden keine Geraete
automatisch aktualisiert. Der Release-Workflow verwendet das eingebaute `GITHUB_TOKEN`;
zusaetzliche Zugangsdaten sind nicht erforderlich.

CI ersetzt keinen Hardwaretest: Kamera, NVIDIA/GStreamer, GUI, echte Videouebertragung
und die optionale DJI-OSDK-Bridge werden auf GitHub nicht funktional getestet.
Dependabot prueft monatlich GitHub Actions und npm-Abhaengigkeiten auf Updates.

Workflows: [CI](https://github.com/EngMoMousa/neu_software/actions/workflows/ci.yml),
[Release](https://github.com/EngMoMousa/neu_software/actions/workflows/release.yml).
Referenzen: [checkout](https://github.com/actions/checkout),
[setup-python](https://github.com/actions/setup-python),
[setup-node](https://github.com/actions/setup-node).
