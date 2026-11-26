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

## Aktueller Schwerpunkt (05.11.2026)

**Live-Feldkarte mit festem Ursprung:** Der neue [Entwicklungsmodus](bodenstation/video_sandbox/FIELD_MAPPING.md)
baut die Karte im Hintergrund auf, ordnet mehrere blaue Farbziele zu IDs
und zeigt ihre Positionen relativ zu einem gewaehlten Bodenpunkt `(0,0)`.
Start: `bash start_field_mapping.sh` im Sandboxordner. Ein synthetischer
Kontrolllauf prueft ein spaet auftauchendes Ziel und seine erhaltene Position
nach Rueckkehr der Kamera. Echter Feld-/Eimertest, Meter/GPS und eine
verifizierte Feldgrenze stehen noch aus. Arbeitsgrenzen: begrenzte Teilkarten.

**Echter Jetson-Liveempfang direkt in der Analyse bestaetigt:** Nach zwei
Kompatibilitaetskorrekturen am Mac (separate ICE-Nachrichten und passive
DTLS-Antwortrolle fuer GStreamer 1.14) funktioniert der Hardwareaufbau ueber
Tailscale. Benutzer bestaetigt das Livebild; Protokoll: 1.407 dekodierte und
914 analysierte Bilder, danach bewusster Senderstopp. Dauerlauf und echte
Zielgenauigkeit bleiben offen. Startablauf und Befunde:
[Jetson direkt](bodenstation/JETSON_DIREKT.md).

**Kartenqualitaet getrennt nach Boden und erhoehten Objekten:** Der neue
[Bildreferenzvergleich](bodenstation/video_sandbox/MAP_QUALITY.md) zeigt
sieben separat in Rohbildern markierte Entwicklungsstellen. Bodenmarkierungen
weichen im Median um 1,10 Kartenpixel ab, Lampenkoepfe um bis zu 39,48 Pixel.
Start: `bash run_map_quality.sh --show` im Sandboxordner. Rohbilder und
Kartenabweichungen sind gemeinsam pruefbar; keine vermessene Boden-/GPS-Genauigkeit.

**Videokartierung ohne eigenen Drohnenflug:** Der neue [Offline-Ablauf](bodenstation/video_sandbox/VIDEO_MAPPING.md)
waehlt Schluesselbilder automatisch aus, dokumentiert ausgelassene Bilder
und erzeugt Karten aus Probevideos. Start: `bash run_video_mapping.sh --show`
in `bodenstation/video_sandbox`. Neue Feld-Demo, Parkplatzvergleich und
Gewaechshaus-Gegenversuche mit/ohne Beschnitt sind ausgefuehrt; ein
Wasserclip wird abgewiesen. Schraegblick und Hoehenparallaxe bleiben sichtbar
problematisch. GPS und reale Bodengenauigkeit sind noch nicht nachgewiesen.

**Objekte auf der gemeinsamen Karte:** Der neue [Objektkarten-Prototyp](bodenstation/video_sandbox/OBJECT_MAP.md)
erkennt blaue und rote Farbflaechen in Quellbildern, uebertraegt deren Messpunkte
auf die Karte und fuehrt Mehrfachsichtungen zu anwaehlbaren IDs zusammen.
Start: `bash run_object_map.sh --show` in `bodenstation/video_sandbox`.
Die Standarddemo zeigt fuenf bekannte synthetische Ziele mit Masken, Quellbildern
und CSV-/JSON-Exporten. Echte Eimererkennung und GPS-Genauigkeit sind noch
nicht nachgewiesen; der separate Parkplatzlauf zeigt ungepruefte Farbkandidaten.

**Aufgabenstellung und erster Stitching-Prototyp:** Ziel ist eine Umgebungskarte
aus Luftaufnahmen mit Objektpositionen und spaeterer Anwahl zum Anflug.
Der [Arbeitsplan](PROJEKTPLAN.md) ist entsprechend ausgerichtet. Der erste
[Stitching-Lauf](bodenstation/video_sandbox/STITCHING.md) fuegt sieben echte
Parkplatzaufnahmen zu einer 1332 × 563 Pixel grossen Karte zusammen.
Start: `bash run_stitching.sh --show` in `bodenstation/video_sandbox`.
Noch keine GPS-Karte oder Flugsteuerung;
erhoehte Lampen zeigen Parallaxe-Doppelkonturen.

**Jetson-Analyse ohne Browser:** Der [direkte WebRTC-Empfaenger](bodenstation/JETSON_DIREKT.md)
verarbeitet den H.264-Strom im Analyseprogramm. Start auf dem Mac mit
`bash start_jetson_analysis.sh`; den vorhandenen Sender mit
`RECEIVER_ID=pcB-direct bash start_browser_stream.sh` starten. Lokal sind echte
H.264-/WebRTC-Uebertragung, Weiterverarbeitung bei ausgeblendetem Fenster und
Senderneustart geprueft. Der kurze echte Jetson-Lauf ist inzwischen ebenfalls
bestaetigt; ein kontrollierter Dauerlauf steht noch aus.

**Heimtest ohne Jetson:** Die [Mac-Kamera](bodenstation/MAC_KAMERA_TEST.md)
speist dieselbe Liveanalyse jetzt ohne Browser: `bash start_mac_camera.sh`
in `bodenstation/video_sandbox`. Das umgeht die im Benutzerprotokoll
nachgewiesenen Bildluecken bei ausgeblendetem VS-Code-Browser. Der direkte
Kameraleser und die GUI sind mit einem synthetischen Treiber geprueft;
der Benutzer bestaetigt anschliessend fuer den echten direkten Kameralauf:
„okay jtzt hängt nichts“. Eine gemessene Dauerbildrate und die Zielerkennung
sind damit noch nicht abgenommen.

**Erfolgreicher Liveempfang und Bilduebergabe nach Browserwechsel bestaetigt.**
Der Benutzer bestaetigt am 29.10.2026 das funktionierende Bild nach dem Wechsel
von Safari zurueck zum integrierten VS-Code-Browser in einem eigenen Fenster.
Safari empfaengt in diesem Aufbau Videodaten, liefert aber kein nutzbares
Livebild. Die genaue interne Safari-Ursache bleibt offen.

Der [bestaetigte Startablauf](bodenstation/BROWSER_LIVE.md) dokumentiert
Tailscale, alle drei Mac-Dienste, Ports 8080/8081/8082, Senderneustart und
Diagnose-Export. Die [vollstaendige Live-Diagnose](bodenstation/video_sandbox/LIVE_DIAGNOSE_2026-10-29.md)
haelt beide Browserversuche und die Benutzerbestaetigung fest.
Der kurze reale Kontrollstand zeigt 45 angenommene und 44 verarbeitete Bilder
bei einem ersetzten Zwischenbild; eine Raten-Momentaufnahme betraegt
20,2 Bilder/s. Die [Liveanalyse mit Pixelkarte](bodenstation/LIVE_ANALYSE.md)
verwendet standardmaessig 20 Bilder/s als einstellbare Zielrate.
Ein kontrollierter Dauerlauf, reale Zielerkennung und Kamera-Gesamtlatenz
sind weiterhin zu pruefen. Der lokale HTTP-/Qt-Test verarbeitet 80/80
synthetische Bilder.

Neu ist ein erster Transfercheck mit einer zuvor unbenutzten dritten Aufnahme:
Die vorhandenen Profile erreichen dort 11 von 12 Referenztreffern mit Tracking.
Die Rumpfschaetzung ist in diesem Clip weniger genau als der reine Farbfilter;
sie bleibt optional. Protokoll, Ergebnisse und eingefrorener Replay-Quellstand:
[Transfercheck](bodenstation/video_sandbox/TRANSFER_TEST.md).

Die Referenzauswertung ist hinzugekommen: Rohbild-Markierungen in der GUI,
sieben getrennte Verarbeitungsvarianten und ein reproduzierbarer Vergleich von
Positionsfehlern, Ausfaellen und falschen Treffern. Der Vergleich zeigt auch
den Versatz des Farbkontur-Messpunkts gegenueber dem ganzen sichtbaren Rumpf.
Eine zuschaltbare lokale Rumpfschaetzung verringert diesen Fehler im Entwicklungsclip;
der Vergleich behaelt die bisherigen Varianten und unveraenderten Referenzen bei. Bedienung und Befunde: [Auswertung](bodenstation/video_sandbox/AUSWERTUNG.md).

Neu ist eine gepruefte Kalibrierung fuer eine feste Kamera und eine lokale
Bodenebene: Referenzpunkte im Standbild, unabhaengige Kontrollpunkte,
speicherbare Profile und Bodenkoordinaten im Export. Ein kompletter
synthetischer Durchlauf mit bekanntem Massstab ist ausgefuehrt; fuer die
Internetvideos bleiben die Werte ohne vermessene Referenzen in Pixeln.
Bedienung und Nachweis: [Kalibrierung](bodenstation/video_sandbox/KALIBRIERUNG.md).
Video-Sandbox: 174 automatische Tests einschliesslich Live-Feldkartierung, Bildreferenzvergleich, automatischer Bildauswahl, Objektkartierung, Stitching und direktem WebRTC-Empfang
(mit installierten Empfangsabhaengigkeiten) und 38 Signaling-/Browser-Tests aktuell
bestanden. Vollstaendiger Sandboxlauf mit getrennten Prozessen fuer alle 17 Testmodule und geordnetem Qt-Testabbau:
`.venv/bin/python -X faulthandler run_tests.py`. Die zehn Tests fuer Jetson-Pipeline und Sender-Callbacks waren
zuvor bestanden; der Sender bleibt bei der Mac-Kamera-Erweiterung unveraendert.

Die Sandbox verfolgt Ziele inzwischen zeitlich, protokolliert Quellframe und
Videozeit und unterbricht Kartenlinien bei Messausfaellen. Ein HSV-Farbfenster
erfasst jetzt auch den gelblichen Bootsrumpf in der Aufnahme mit Wellen.
Fuer die Trackingstufe geprueft: komplette Offline- und GUI-Laeufe beider
Videos. Aktuelle Ergebnisse: [Tracking-Test](bodenstation/video_sandbox/TRACKING_TEST.md).

Wir entwickeln die lokale Video-Sandbox mit klassischer Bildverarbeitung und
Kartierung weiter. Der [Arbeitsplan bis zur Abgabe](PROJEKTPLAN.md) beschreibt
Reihenfolge, Abnahmekriterien und offene Nachweise. Die Sandbox bietet jetzt
Videoauswahl, einen Einstelldialog mit Vorschau und speicherbare Parameterprofile.

Start auf macOS/Linux:

```bash
cd bodenstation/video_sandbox
bash start_video_sandbox.sh
```

Danach `Video auswaehlen`, `Verbinden` und `Erkennung einstellen / Profile` nutzen.
Details: [Video-Sandbox](bodenstation/VIDEO_SANDBOX.md).
Das urspruengliche Testvideo ist nicht im Repository enthalten.

Ein erster [Realvideotest ohne zeitliche Zuordnung](bodenstation/video_sandbox/REALVIDEO_TEST.md) ist
vollstaendig ausgefuehrt: Segelbootaufnahme mit 240/240 Frames und 240 Messpunkten,
zusaetzlicher GUI-Durchlauf sowie eine schwierige Gegenprobe mit dokumentierten
Fehlzuordnungen. Videos werden bei Bedarf mit Pruefsummen nachgeladen:

```bash
cd bodenstation/video_sandbox
bash run_demo.sh --gui
```

## Zurueckgestellter Liveverbindungsstand (15.10.2026)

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

Ein Versions-Tag startet die gleichen Pruefungen (inkl. Android-Unit-Tests und APK-Build) und veroeffentlicht erst bei Erfolg
ein GitHub-Release mit `bodenstation.zip`, `jetson.tar.gz`, `bodenstation-android.apk` und `SHA256SUMS.txt`:

```powershell
git push origin main
git tag v0.2.0
git push origin v0.2.0
```

Die fertige Android-App (`bodenstation-android.apk`) kann direkt vom GitHub-Release auf das Android-Tablet geladen und installiert werden; Anleitung: [bodenstation/android/README.md](bodenstation/android/README.md).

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
