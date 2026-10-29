# Jetson-Liveanalyse ohne Browser

Stand: 29.10.2026. Der Mac kann den vorhandenen Jetson-WebRTC-Strom jetzt
direkt im Analyseprogramm empfangen. Der Browser ist an diesem Weg nicht
beteiligt. Damit entfaellt die Bilduebergabe, die bei ausgeblendetem
VS-Code-Browser im bisherigen Versuch auf etwa 1 bis 2 Bilder/s sank.
**Lokal mit echtem H.264 und WebRTC geprueft; der Test am Jetson steht noch aus.**

```text
Jetson-Kamera → H.264/WebRTC → direkter Mac-Empfaenger → klassische Analyse → Pixelkarte
                         ↕
                 Signaling auf Mac:8080
```

## Start am echten Aufbau

1. Den Mac-Kameratest und andere Analysefenster beenden; Daten bei Bedarf
   vorher exportieren. Alte Browser-Empfangsseiten trennen/schliessen.
2. Auf dem Mac den bekannten Signaling-Server starten oder die vorhandene
   laufende Instanz weiterverwenden:

   ```bash
   cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/signaling_server
   bash start_server.sh
   ```

3. In einem zweiten Mac-Terminal die neue direkte Analyse starten:

   ```bash
   cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
   bash start_jetson_analysis.sh
   ```

   Beim ersten Start werden zusaetzlich `aiortc`, PyAV und deren
   Abhaengigkeiten in der bestehenden `.venv` installiert. Das kann beim
   ersten Download etwas dauern. Auf dem Mac ist kein GStreamer erforderlich.
   Diese Pakete werden nicht auf dem Jetson benoetigt.

4. Im Analyseprotokoll auf **WEBRTC_SIGNALING_READY** warten. Im Fenster
   steht **Bereit · Jetson starten**. Dann auf dem Jetson den alten Sender
   beenden und im vorhandenen Senderordner starten:

   ```bash
   cd ~/Desktop/jetson/sender
   RECEIVER_ID=pcB-direct bash start_browser_stream.sh
   ```

   Der vorhandene aktuelle Sender liest `RECEIVER_ID` bereits aus der
   Umgebung. Seine Kamera-, Encoder- und WebRTC-Pipeline bleibt unveraendert.
   Der Jetson muss weiterhin den Mac ueber Tailscale erreichen; sein
   Signaling-Ziel bleibt standardmaessig `ws://100.89.99.65:8080`.

5. Sobald Bilder dekodiert werden, zeigt das Analysefenster **Live · Jetson
   direkt**. Erkennung, Zielverfolgung, Kartenansicht und CSV-Export werden
   im selben Fenster bedient. Ein zusaetzlicher Klick auf einer Browserseite
   ist nicht erforderlich. Fuer eine verlaessliche Zielerkennung muss das
   Profil an das reale Ziel angepasst werden.

Der direkte Empfaenger heisst standardmaessig `pcB-direct`, der Jetson
`pcA`. Die bisherige Browser-ID `pcB` bleibt getrennt. Nur eine direkte
Analyse mit derselben Empfaenger-ID gleichzeitig starten. Der Sender
adressiert jeweils einen Empfaenger; fuer den Browservergleich wieder
ohne `RECEIVER_ID=pcB-direct` starten und den alten Ablauf verwenden.

Der direkte Lauf benoetigt den Signaling-Dienst auf 8080. Browseroberflaeche
8081 und Browser-Bildbruecke 8082 werden nicht verwendet. Die Standalone-
Downloadvariante `/tmp/live.sh` braucht weiterhin 8081 fuer ihre Quelldateien;
der empfohlene Start oben verwendet den vollstaendigen lokalen Senderordner.

## Stoppen, Fehler und Wiederanlauf

- **Empfang stoppen** trennt Signaling und WebRTC. Zum Wiederanlauf **Analyse
  starten** beziehungsweise **Empfang starten** waehlen, Bereitschaft abwarten
  und anschliessend auch den Jetson-Sender neu starten. Der vorhandene Sender
  wiederholt ein altes SDP-Angebot nicht automatisch.
- Nach einem reinen Senderneustart kann der laufende Empfaenger ein neues
  Angebot annehmen. Es beginnt ein neuer Messabschnitt; alte CSV-Zeilen
  bleiben erhalten und die Zielbestaetigung startet neu.
- Bei nicht erreichbarem Signaling versucht der Empfaenger die Verbindung
  nach 1, 2 und maximal 5 Sekunden erneut. Nach Wiederverbindung den Sender
  neu starten. Das ist kein automatischer Neustart des Jetson-Senders.
- `WEBRTC_SIGNALING_READY` bedeutet nur, dass Signaling bereit ist.
  `WEBRTC_VIDEO` bestaetigt das erste direkt dekodierte Bild.
  `WEBRTC_STATE` und `WEBRTC_METRICS` protokollieren Verbindung, dekodierte
  Bilder und RTP-Paketzaehler. Bei Problemen **Diagnose speichern** verwenden.
- Nach mehr als 0,8 Sekunden ohne Bild bleibt die letzte Ansicht mit einem
  Veraltet-Hinweis sichtbar. Der aktuelle Kartenpunkt wird entfernt und
  die Spur unterbrochen. Es werden keine Positionen ergaenzt.

Eine andere lokale Signaling-Adresse ist moeglich:
`bash start_jetson_analysis.sh --signaling-url ws://127.0.0.1:8080`.
Eigene IDs mit `--receiver-id` und `--sender-id` muessen zu den Senderwerten
passen. Die Standardwerte reichen fuer den bestaetigten Projektaufbau.

## Daten und Zeitbezug

Die WebRTC-Dekodierung laeuft in einem eigenen Thread mit eigener
Ereignisschleife. Dekodierte Bilder werden fortlaufend gelesen; fuer die
Analyse werden standardmaessig bis zu 20 Bilder/s proportional auf maximal
640 × 480 verkleinert. Nur das neueste Bild wartet auf die Qt-Verarbeitung.
Browser-Sichtbarkeit und Browser-Timer spielen dabei keine Rolle. Netzwerk,
Sender, Rechenlast und Dekodierung koennen weiterhin Aussetzer verursachen.

Exporte kennzeichnen `source_kind=jetson_webrtc_direct`,
`frame_index_kind=decoded_frame_sequence` und
`time_kind=webrtc_rtp_presentation_time`. PTS und Zeitbasis des dekodierten
RTP-Bilds werden zusaetzlich gespeichert. Diese Zeit ist **kein bekannter
Hardware-Aufnahmezeitstempel**; `source_capture_time_available=0` bleibt
gesetzt. Die Pruefsumme bezieht sich auf das empfangene BGR8-Pixelbild,
das JPEG-Pruefsummenfeld bleibt leer. Die Karte zeigt weiterhin Pixel.

## Lokaler Nachweis

```bash
cd bodenstation/video_sandbox
bash start_jetson_analysis.sh --self-test
```

Dieser Test startet eine eigene lokale Instanz des vorhandenen
Node-Signaling-Servers und einen synthetischen H.264-WebRTC-Sender. Er prueft
frueh eintreffende ICE-Kandidaten im Jetson-Nachrichtenformat, echte
Videokodierung/-dekodierung, Analyse/Tracking, Verarbeitung bei ausgeblendetem
Qt-Fenster, Senderstopp, Bildausfall und Wiederanlauf mit neuem Stream.

Belege: [Zusammenfassung](video_sandbox/test_results/direct_jetson_webrtc/summary.json),
[Analysefenster](video_sandbox/test_results/direct_jetson_webrtc/live_gui.png),
[Frames](video_sandbox/test_results/direct_jetson_webrtc/frames.csv) und
[Messungen](video_sandbox/test_results/direct_jetson_webrtc/measurements.csv).
Die Ergebnisse stammen aus einem lokalen Softwaretest. Jetson-Hardware,
GStreamer 1.14.5 als Gegenstelle, Tailscale/LTE, Dauerbetrieb und echte
Zielgenauigkeit sind damit noch nicht abgenommen.

Grundlage: [aiortc-API](https://aiortc.readthedocs.io/en/latest/api.html)
und [Paketmetadaten von aiortc 1.13.0](https://pypi.org/project/aiortc/1.13.0/).
Version 1.13.0 wird fuer die bestehende Python-3.9-Umgebung verwendet.
