# USB-Kamera des Jetson im Mac-Browser anzeigen

**Neuer Entwicklungsmodus: [Live-Feldkarte mit festem Nullpunkt](video_sandbox/FIELD_MAPPING.md).**
Mac-Start im Sandboxordner: `bash start_field_mapping.sh`. Danach im
Fenster Kartierung starten und einen Bodenpunkt als `(0,0)` waehlen.
Hintergrund-Stitching und mehrere relative Farbzielpositionen sind
synthetisch geprueft; reale Feld-/Eimerabnahme und Meter/GPS stehen noch aus.

**05.11.2026: Echter Jetson-Empfang direkt in der Analyse bestaetigt.**
Der [direkte Weg](JETSON_DIREKT.md) funktioniert nach Anpassung der ICE-
Nachrichten und DTLS-Rolle mit GStreamer 1.14: 1.407 Bilder dekodiert,
914 analysiert; Benutzer bestaetigt Livebild und anschliessenden Senderstopp.
Mac: `bash start_jetson_analysis.sh`; Jetson:
`RECEIVER_ID=pcB-direct bash start_browser_stream.sh`. Dauerlauf noch offen.

**Kartenqualitaet offline pruefen:** [Separate Bildreferenzen fuer Boden und Lampen](video_sandbox/MAP_QUALITY.md).
Start im Sandboxordner: `bash run_map_quality.sh --show`. Die Ansicht zeigt
Rohbilder und Kartenabweichungen, ohne einen Liveempfang oder Flug zu benoetigen.

**Weiterarbeit ohne Drohnenflug (03.11.2026):** [Videokartierung mit Probevideos](video_sandbox/VIDEO_MAPPING.md).
Start im Sandboxordner: `bash run_video_mapping.sh --show`. Die neue
Feld-Demo mit automatischer Bildauswahl laeuft offline ohne Jetson und
ohne Browser; Liveempfang und dessen Konfiguration bleiben erhalten.

**Objektkartierung (30.10.2026):** [Farbziele auf der gemeinsamen Karte](video_sandbox/OBJECT_MAP.md).
Start im Sandboxordner: `bash run_object_map.sh --show`. Die Offline-Kontrolldemo
zeigt fuenf bekannte synthetische Ziele mit IDs, Quellbildern und Farbmasken.
Sie benoetigt keinen Jetson und veraendert den Liveempfang nicht.
Echte Eimererkennung und GPS-Bezug sind noch offen.

**Projektkern Umgebungskarte:** Der [Stitching-Prototyp](video_sandbox/STITCHING.md)
fuegt sieben Luftaufnahmen zu einer gemeinsamen Pixelkarte zusammen.
Start im Sandboxordner: `bash run_stitching.sh --show`.
Die vollstaendige Aufgabenstellung und die weiteren Schritte stehen im
[Arbeitsplan](../PROJEKTPLAN.md).

**Neuer Analyseweg ohne Browser:** [Jetson direkt empfangen](JETSON_DIREKT.md).
Start auf dem Mac mit `bash start_jetson_analysis.sh` in `video_sandbox`,
danach auf dem Jetson mit `RECEIVER_ID=pcB-direct bash start_browser_stream.sh`.
H.264/WebRTC und ausgeblendetes Analysefenster sind lokal geprueft;
der kurze echte Jetson-Lauf ist seit 05.11. ebenfalls bestaetigt. Der folgende Browserweg bleibt
als Vergleich erhalten.

**Zu Hause ohne Jetson:** [Mac-Kamera mit derselben Liveanalyse testen](MAC_KAMERA_TEST.md).
Wegen nachgewiesener Bildluecken bei `hidden` wird jetzt der direkte Start
`bash start_mac_camera.sh` in `bodenstation/video_sandbox` verwendet. Dieser
Heimtest benoetigt keinen Browser oder Netzwerkdienst. Die lokale Kameraseite
`http://127.0.0.1:8081/mac-camera` bleibt als optionaler Vergleichsweg erhalten.
Der Benutzer bestaetigt nach dem direkten Kamerastart, dass das Bild nicht
mehr haengt. Diese Rueckmeldung betrifft den lokalen Mac-Kameratest.

Stand: 29.10.2026. **Erfolgreicher Wiederanlauf vom Benutzer bestaetigt:**
Nach dem Wechsel von Safari zurueck zum integrierten VS-Code-Browser
funktionieren Liveempfang und Bilduebergabe wieder. Safari ist fuer diesen
Aufbau derzeit nicht der funktionierende Empfangsweg.

Dies ist ein zusaetzlicher WebRTC-Empfaenger fuer die Liveanzeige. Er benoetigt auf dem Mac Node.js und einen WebRTC-faehigen Browser,
aber kein GStreamer/PyGObject. Der native Qt-Empfaenger und die lokale
Bildverarbeitungs-Sandbox bleiben getrennte Anwendungen.

## Bestaetigter Ablauf: VS-Code-Browser im eigenen Fenster

Nach dem Safari-Gegenversuch wird auf Wunsch des Benutzers wieder der
integrierte VS-Code-Browser verwendet. Im Safari-Protokoll steigen Bytes,
Pakete und empfangene H.264-Frames, aber es werden keine darstellbaren
Videobilder an die Liveanalyse uebergeben. Die konkrete Ursache dieses
Safari-Verhaltens ist noch offen. Der Benutzer bestaetigt anschliessend:
„okay hat funktioniert fehler lag im saFARI“. Fuer die Bedienung ist damit
der VS-Code-Browser der bestaetigte Weg; ein bestimmter Safari-/WebKit- oder
H.264-Fehler ist technisch noch nicht isoliert.

Die drei Mac-Dienste vorher wie im Abschnitt [Mac starten](#mac-starten)
starten beziehungsweise bereits laufende Instanzen weiterverwenden.

1. In der bisherigen Safari-Empfangsseite **Trennen** waehlen und diese
   Empfangsseite schliessen, damit nur ein Empfaenger als `pcB` aktiv ist.
2. In VS Code **Cmd+Shift+P** druecken und **Browser: Open Integrated Browser**
   ausfuehren. Die Projekt-Einstellungen oeffnen neue Browserseiten in einem
   eigenen Fenster. Dort `http://127.0.0.1:8081` eingeben.
3. **Empfang verbinden** waehlen. Danach den Jetson-Sender neu starten:

   ```bash
   cd ~/Desktop/jetson/sender
   bash start_browser_stream.sh
   ```

   Falls noch ein Sender laeuft: auf dem Jetson in einem zweiten Terminal
   `pkill -TERM -f '[j]etson_sender.py'` ausfuehren, danach im Senderordner starten.
4. Sobald das Kamerabild laeuft, **Analyse einschalten** waehlen. Browserfenster
   und Analysefenster nebeneinander sichtbar halten. Bei Bedarf **Bild starten**
   waehlen.

`.vscode/settings.json` setzt fuer dieses Projekt
`workbench.browser.newTabPlacement=window`, aktiviert integrierte
localhost-Links und verwendet den integrierten Browser auch fuer Simple Browser.
Bereits geoeffnete Browser-Tabs werden dadurch nicht automatisch umgezogen.
Ein eigener Browserdialog soll verhindern, dass die Empfangsseite beim
Wechsel auf einen Code-Tab ausgeblendet wird. Er garantiert keine ausgeschaltete
Electron-Drosselung bei Minimieren oder vollstaendigem Verdecken. Der
Wiederanlauf ist bestaetigt; ein unterbrechungsfreier Dauerlauf ist noch
nicht nachgewiesen.
Befehle und Fenstermodus: [offizielle VS-Code-Dokumentation](https://code.visualstudio.com/docs/debugtest/integrated-browser).

## Adressen und Ports

| Aufgabe | Adresse |
|---|---|
| Empfangsseite im VS-Code-Browser auf dem Mac | `http://127.0.0.1:8081` |
| Signaling-Adresse innerhalb dieser Empfangsseite | `ws://127.0.0.1:8080` |
| Signaling-Ziel des Jetson ueber Tailscale | `ws://100.89.99.65:8080` |
| Lokale HTTP-Bruecke zur Liveanalyse | `http://127.0.0.1:8082/health` |
| Jetson im Tailnet | `100.64.225.27` |

`127.0.0.1` bezeichnet immer das jeweilige Geraet selbst. Auf dem Mac ist
es richtig, den eigenen Signaling-Server so anzusprechen. Der Jetson muss
dafuer die Tailscale-IP des Mac verwenden. Die Ports 8080 und 8081 werden
nicht gegeneinander ausgetauscht.

```mermaid
flowchart LR
  J[Jetson · USB-Kamera] -->|SDP / ICE · Mac:8080| S[Signaling-Server]
  B[VS-Code-Browser · Seite:8081] -->|SDP / ICE · localhost:8080| S
  J -->|H.264-Video · WebRTC ueber Tailscale| B
  B -->|JPEG-Bilder · localhost:8082| A[Liveanalyse · Erkennung und Pixelkarte]
```

Signaling uebermittelt die Aushandlung. Die Videobilder laufen ueber WebRTC;
die klassische Verarbeitung erhaelt ausgewaehlte Browserbilder ueber 8082.

## Ergebnis und Belege vom 29.10.2026

- Benutzer bestaetigt das funktionierende Bild nach Rueckwechsel zu VS Code.
- Im nachfolgenden kurzen Protokollausschnitt: **45 Bilder angenommen,
  44 verarbeitet, ein Zwischenbild ersetzt**, keine abgewiesenen oder
  abgelaufenen Bilder. Die begrenzte Warteschlange ersetzt bei Bedarf ein
  aelteres Zwischenbild, statt einen Rueckstau anzulegen.
- Eine Empfangsraten-Momentaufnahme liegt bei **20,2 Bilder/s**. Das ist keine
  garantierte Dauerbildrate und keine Messung der Kamera-Gesamtlatenz.
- Im Safari-Versuch stiegen Videobytes und Paketzaehler weiter. Es fehlten
  darstellbare Bilder; die Portadressen waren dabei richtig.
- Die fruehere `hidden`-Drosselung im VS-Code-Browser ist getrennt zu beachten.
  Im kurzen Wiederanlauf wurden bei `hidden` erneut Luecken beobachtet.
- Im Ausschnitt nach dem Rueckwechsel sind noch keine bestaetigten
  Ziel-Messpunkte erfasst. Ein geeignetes Erkennungsprofil und ein gezielter
  Zielversuch sind der naechste fachliche Schritt.

Ausfuehrlicher Verlauf: [Live-Diagnose](video_sandbox/LIVE_DIAGNOSE_2026-10-29.md).
Dauerhaft gespeicherte technische Zusammenfassung:
[Browservergleich](video_sandbox/test_results/live_analysis/browser_comparison_2026-10-29.json).
Die urspruenglichen Laufzeitlogs und Diagnose-ZIPs bleiben lokal.

## Bereits nachgewiesen

- Mac `100.89.99.65` und Jetson `100.64.225.27` sind im selben Tailnet.
- Ping Mac → Jetson und TCP Jetson → Mac:8080 sind erfolgreich.
- Der Jetson erkennt die C922 Pro Stream Webcam unter `/dev/video0`.
- YUYV/YUY2 mit 640 × 480 bei 30 fps ist als Aufnahmeformat bestaetigt.
- Der Aufnahmetest mit 30 Puffern endet mit `Got EOS`; der Benutzer bestaetigt
  das lokale Kamerabild mit `videoconvert ! ximagesink`.
- `jpegdec` fehlt auf dem Jetson. Der hier vorbereitete Start verwendet deshalb
  das bestaetigte Rohformat und keinen JPEG-Decoder.

**Liveuebertragung vom Jetson auf den Mac vom Benutzer bestaetigt.** Nach dem
Download des aktualisierten Senderordners und `bash start_browser_stream.sh`
meldet der Benutzer, dass die USB-Kamera auf den Mac uebertragen wird. Damit
ist der grundlegende reale Empfangsweg bestaetigt, zusaetzlich zu den lokalen
Softwaretests. Der Nachweis beruht auf der Rueckmeldung, nicht auf einer hier
aufgezeichneten Video- oder Statistikdatei.

Die Startkonfiguration betraegt 640 × 480 bei 30 fps. Ein Wiederanlauf und
kurze lokale Raten-Stichproben sind inzwischen dokumentiert. Durchgaengige
Empfangsrate, Bitrate, Ende-zu-Ende-Verzoegerung und Dauerstabilitaet sind
noch nicht systematisch gemessen. Ob Tailscale direkt oder ueber Relay
transportiert, wurde fuer diesen erfolgreichen Lauf ebenfalls nicht festgehalten.

Beim ersten Benutzerlauf erreicht der Jetson den Server, registriert sich als
`pcA` und meldet `GST_STATE_CHANGE_SUCCESS`. Danach endet der native Sender
mit `Segmentation fault (core dumped)`. Die Ursache ist ohne nativen Stacktrace
nicht bewiesen. Im Code wurden zwei Risiken korrigiert: Das SDP wird innerhalb
des Promise-Callbacks in einen Python-String umgewandelt, statt ein natives
SDP-Objekt spaeter im asyncio-Thread auszulesen. Ausserdem entfaellt die manuell
erzwungene Aushandlung vor der Bereitschaftsmeldung von `webrtcbin`.
Die Promise-Verwendung folgt dem
[offiziellen GStreamer-Python-Beispiel](https://github.com/GStreamer/gst-examples/blob/master/webrtc/sendrecv/gst/webrtc_sendrecv.py).
Der anschliessend gemeldete erfolgreiche Benutzerlauf belegt, dass der aktuelle
Sender in dieser Konfiguration Livebilder liefern kann. Die genaue Ursache des
vorherigen nativen Absturzes und allgemeine Absturzfreiheit sind damit nicht bewiesen.

## Mac starten

Alle drei Dienste laufen auf dem Mac. Die Terminalfenster geoeffnet lassen.

**Terminal 1: Signaling auf 8080**

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/signaling_server
bash start_server.sh
```

**Terminal 2: Empfangsseite auf 8081**

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/signaling_server
bash start_browser_receiver.sh
```

**Terminal 3: Liveanalyse auf 8082**

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash start_live_analysis.sh
```

`EADDRINUSE` beziehungsweise „Port is already in use“ bedeutet, dass dieser
Port bereits belegt ist. Wenn die zugehoerige Seite beziehungsweise der
bekannte Server schon laeuft, diese Instanz weiterverwenden. Pruefung:

```bash
lsof -nP -iTCP:8080 -iTCP:8081 -iTCP:8082 -sTCP:LISTEN
```

Danach den VS-Code-Browser oeffnen, `http://127.0.0.1:8081` aufrufen und
**Empfang verbinden** klicken. Der Empfang registriert sich als `pcB` beim
Signaling-Server auf `ws://127.0.0.1:8080`; der Jetson sendet als `pcA`.
Die Meldung „Signaling verbunden“ belegt noch keine Videouebertragung.
Erst neue darstellbare Videobilder bestaetigen den Empfang. Danach
**Analyse einschalten** waehlen, standardmaessig mit Zielrate 20 Bilder/s.

## Jetson

Den lokalen Kameratest zuerst mit **Strg+C** beenden, damit das Geraet frei ist.

### Aktuellen GitHub-Projektstand verwenden

Das aktualisierte Repository beziehungsweise GitHub-ZIP auf den Jetson laden.
Im entpackten Projektordner `jetson/sender` starten:

```bash
bash start_browser_stream.sh
```

Wenn `jetson_sender.py` und `jetson_pipeline.py` neben dem Startskript liegen,
werden ausschliesslich diese lokalen Dateien verwendet. Die Ausgabe lautet
`Senderquellen: lokaler Projektstand ...`. So ersetzt eine moeglicherweise
aeltere Senderkopie auf dem Mac nicht den heruntergeladenen GitHub-Stand.

### Alternativ: eigenstaendiges Startskript vom Mac

Im Jetson-Terminal:

```bash
curl -f http://100.89.99.65:8081/jetson-start.sh -o /tmp/live.sh
bash /tmp/live.sh
```

Der Start prueft Python-Module und GStreamer-Bausteine. Bei fehlenden
Abhaengigkeiten stoppt er mit einer konkreten Meldung, statt eine Installation
mit unbekannten Administratorrechten auszufuehren. Diese Meldung weitergeben.
Das eigenstaendig als `/tmp/live.sh` geladene Skript laedt nur `jetson_sender.py`
und `jetson_pipeline.py` vom Mac in einen temporaeren Ordner. Der Projektstart
verwendet dagegen die lokalen Dateien. Beide starten:

- USB-Rohbild YUY2, `/dev/video0`, 640 × 480, 30 fps;
- `x264enc`, falls vorhanden, sonst vorhandenen NVIDIA-H.264-Encoder;
- 1200 kbit/s Zielbitrate; WebRTC zum Mac-Signaling auf Port 8080.

Der aktualisierte Start verarbeitet zuerst 30 Bilder durch Kamera, Encoder und
RTP-Ausgabe ohne WebRTC. Nur bei einem regulaeren Ende beginnt der eigentliche
Stream. Er zeigt die GStreamer-Version an und aktiviert Python-Faulthandler,
damit ein erneuter nativer Absturz den Python-Stack ausgibt. Bei einer neuen
Version beide Jetson-Befehle erneut ausfuehren, damit auch `/tmp/live.sh` frisch
geladen wird. Ein vorlaeufig erfolgreicher Encoder-Test bestaetigt noch kein WebRTC.

`x264enc` erhaelt ein eingeschraenktes H.264-Profil fuer Browser. Rohbildformat
und Aufnahmegroesse werden vor der Farbkonvertierung gesetzt. Ein vorhandener
NVIDIA-Encoder ist noch kein Nachweis, dass dessen Pipeline auf dem jeweiligen
Jetson funktioniert. Der Senderstart zeigt entsprechende GStreamer-Fehler an.

Die Mac-IP kann fuer andere Netze mit `GROUND_IP=... bash /tmp/live.sh`
angepasst werden. Der HTTP-Server auf 8081 liefert ausschliesslich die explizit
freigegebenen Oberflaechen- und Senderdateien, kein beliebiges Projektverzeichnis.
Die Benutzeroberflaeche ist auf dem Mac ueber localhost zu verwenden.

## Fehler eingrenzen

- Download nicht moeglich: Server auf 8081 und Jetson-Zugriff auf diesen Port pruefen.
- „Python-Modul websockets fehlt“: den ausgegebenen pip-Befehl auf dem Jetson ausfuehren.
- „GStreamer-Python-Bindings fehlen“: benoetigte Systempakete mit einem
  Administrator einrichten; `gi` wird nicht durch die Mac-Sandbox bereitgestellt.
- Ein GStreamer-Baustein fehlt: exakten Elementnamen weitergeben.
- Empfang wartet auf Jetson: Sender erst nach dem Verbinden des Empfaengers starten.
  Nach einem Neuladen oder Neuverbinden der Empfangsseite den Sender neu starten;
  der bisherige Signaling-Server speichert keine Angebote fuer spaetere Empfaenger.
- WebRTC verbunden, keine dekodierten Bilder: SDP, H.264 und ICE-Protokolle pruefen.
- „Bild steht“: Die letzten Bilder sind sichtbar, aber seit mindestens drei Sekunden
  sind keine neuen dekodierten Frames angekommen.

Dieser Empfaenger zeigt Bilder an und speichert keine Videoaufnahme. Ueber
**Analyse einschalten** koennen Browser-Stichproben an die lokale klassische
Verarbeitung mit Pixelkarte uebergeben werden. Dafuer zuerst auf dem Mac
`bash start_live_analysis.sh` im Ordner `bodenstation/video_sandbox` starten.
Bedienung, Diagnose-Export und Grenzen: [Liveanalyse](LIVE_ANALYSE.md).

## Besondere Fehler dieses Aufbaus

| Beobachtung | Einordnung und Vorgehen |
|---|---|
| `Signaling nicht erreichbar` | Mac-Server auf 8080 pruefen/starten; Browserseite allein auf 8081 reicht nicht. |
| `EADDRINUSE ... 8081` | Bereits laufende Empfangsseite weiterverwenden; keinen zweiten HTTP-Server starten. |
| Safari empfaengt Pakete, zeigt aber kein Livebild | Im bestaetigten Aufbau zu VS Code im eigenen Browserfenster wechseln; Safari-Empfang vorher trennen. |
| `Bilduebergabe pausiert` | Seit 0,8 s kein aktuelles Bild in der Analyse. Das ist keine Pause wegen einer neuen Erkennung. Protokoll und `visibility` pruefen. |
| `visibility=hidden` | Empfangsseite aktiv und eigenes Browserfenster neben der Analyse sichtbar halten. Der Fenstermodus schaltet die Drosselung nicht pauschal ab. |
| Jetson meldet `Answer accepted` / `ICE ... CONNECTED` | Aushandlung ist erfolgt. Das ist noch kein Nachweis fortlaufend dekodierter oder angezeigter Bilder. |
| Jetson meldet WebSocket-Fehler `1006` | Signaling-Verbindung wurde unregulaer geschlossen. Die genaue Ursache ist daraus nicht ablesbar. Server/Tailscale pruefen, Empfaenger verbinden, dann Sender neu starten. Automatische Wiederverbindung ist im aktuellen Sender nicht implementiert. |
| Strg+C beendet den Sender nicht | Zweites Jetson-Terminal: `pkill -TERM -f '[j]etson_sender.py'`. Danach im Senderordner neu starten. |
| Bild laeuft, aber keine Zielpunkte | Erkennung einschalten, ROI und Profil fuer das reale Ziel einstellen. Videoempfang und Zielerkennung sind getrennte Nachweise. |

Im Jetson-Terminal Netzwerk und Mac-Server pruefen:

```bash
tailscale status
tailscale ip -4
tailscale ping 100.89.99.65
nc -vz -w 5 100.89.99.65 8080
```

Ein erfolgreicher TCP-Test bestaetigt die Erreichbarkeit des Signaling-Ports,
noch keine laufende Videodekodierung. Fuer die Fehlersuche im Analysefenster
**Protokoll → Diagnose speichern** verwenden. Automatische JSONL-Sitzungslogs
liegen in `bodenstation/video_sandbox/logs/` und werden nicht hochgeladen.

## Lokale Pruefung

- `node --test` im Signaling-Ordner prueft realen SDP/ICE-Relay, Browser-Empfangslogik
  mit Test-Peers, vorzeitige ICE-Nachrichten, Abbruch waehrend der Aushandlung,
  Nachrichtenfehler sowie die HTTP-Dateifreigabe.
- `python3 -m unittest discover -s jetson/sender -p 'test_*.py' -v` prueft die
  Pipelinebeschreibung und Callback-Lebensdauer ohne plattformspezifische
  GStreamer-Imports. Zehn Tests sind lokal bestanden; die Callback-Tests benutzen
  GI-Testobjekte und beweisen nicht, dass ein nativer Segmentation Fault beseitigt ist.
  Ein Shell-Test prueft, dass der Projektstart die lokalen Dateien verwendet,
  keinen Remote-Sender herunterlaedt und die Projektdateien erhalten bleiben.
- Ein synthetischer Browser-Test ist unter `/self-test` nur von localhost
  verfuegbar. Dafuer die Empfangsseite mit `?receiver=qa-pcB&sender=qa-pcA`
  oeffnen, verbinden und danach das klar beschriftete Testbild starten. Das
  verwendet eigene IDs und belegt keine reale Jetson-Kamerauebertragung.

In dieser Sitzung war keine Browseroberflaeche ueber das Automatisierungswerkzeug
verfuegbar. Deshalb ist der synthetische Browser-End-to-End-Test hier nicht als
bestanden ausgewiesen.
