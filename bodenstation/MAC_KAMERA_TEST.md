# Liveanalyse mit der Mac-Kamera testen

Stand: 29.10.2026. Fuer den Heimtest gibt es einen lokalen Kameramodus.
Er verwendet dieselben klassischen Filter, denselben Tracker, dieselbe
Pixelkarte und dieselbe Bilduebergabe wie die Jetson-Liveanalyse.
Jetson, Tailscale und der Signaling-Server auf Port 8080 werden dafuer nicht
benoetigt. Die Kamerafreigabe und der echte Kameraversuch stehen noch aus;
die Softwaretests sind unten getrennt dokumentiert.

## Start

1. Ein bereits geoeffnetes **Liveanalyse-Fenster** nach einem Update einmal
   schliessen. Bisherige Daten bei Bedarf vorher mit **Frameprotokoll speichern**,
   **Messpunkte CSV** und **Diagnose speichern** sichern. Dann neu starten:

   ```bash
   cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
   bash start_live_analysis.sh
   ```

2. Die Browseroberflaeche muss auf Port 8081 laufen. Wenn sie bereits mit der
   aktuellen Version laeuft, weiterverwenden. Andernfalls im zweiten Terminal:

   ```bash
   cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/signaling_server
   bash start_browser_receiver.sh
   ```

   Bei `EADDRINUSE` nicht erneut starten: vorhandenes Serverterminal verwenden.
   Liefert `/mac-camera` noch `Not found`, den alten Browserdienst in seinem
   Terminal beenden und mit obigem Befehl neu starten.

3. In VS Code **Cmd+Shift+P → Browser: Open Integrated Browser** waehlen und
   [http://127.0.0.1:8081/mac-camera](http://127.0.0.1:8081/mac-camera) oeffnen.
   Browser und Analysefenster nebeneinander sichtbar lassen.
4. **Mac-Kamera starten** klicken und Kamerazugriff erlauben. Das Mikrofon wird
   nicht angefordert. Die Vorschau kann auch ohne laufende Analyse starten.
5. Sobald das Kamerabild erscheint, **Analyse einschalten** klicken. Die Seite
   prueft zuerst, ob die laufende Analyse den lokalen Kameramodus unterstuetzt.
   Ein alter Analysedienst wird mit einem Hinweis zum Neustart erkannt.

Der tatsaechliche Kamerazugriff braucht deine Freigabe im Browser und
gegebenenfalls in macOS. Wurde er abgelehnt, unter **Systemeinstellungen →
Datenschutz & Sicherheit → Kamera** die Browser-Anwendung freigeben und
die Kameraseite erneut starten. Bei gesperrter Kamera andere Kamera-Apps
schliessen. Bleibt eine Freigabe unbeantwortet, kann **Kamera stoppen** den
laufenden Start abbrechen; eine spaetere Freigabe wird dann wieder beendet.

## Kontrollierter Versuch

Eine kleine weisse Karte vor dunklem Hintergrund langsam bewegen. Helle
Waende, Kleidung oder Lampen aus dem Erkennungsbereich halten. Im Analysefenster
**Erkennung einstellen** oeffnen und den ROI auf diesen Bereich einschraenken.
Das Startprofil `profiles/live_white.json` sucht helle, wenig gesaettigte
Flaechen mit 60 bis 12000 Pixeln Flaeche. Bei Bedarf anhand der Vorschau anpassen.

- Im Browser muss die Kameravorschau laufen.
- Im Analysefenster muss **Live · Mac-Kamera** erscheinen. Empfangs- und
  Analyserate sollen bei sichtbaren Fenstern fortlaufend aktualisiert werden.
  Zielrate sind standardmaessig 20 Bilder/s; die tatsaechliche Rate ist abhaengig
  von Kamera, Browser und Rechner.
- Nach Bestaetigung des Ziels sollen Messpunkte und eine Spur entstehen.
  Bei Zielverlust **Ziel neu erfassen** klicken.
- **Kamera stoppen** beendet alle Kameratracks. Nach 0,8 s ohne neue Bilder
  zeigt die Analyse das letzte Bild als veraltet und entfernt den aktuellen
  Kartenpunkt. Die bisherige Spur bleibt mit einer Unterbrechung erhalten.

Bei stockender Uebergabe **Diagnose speichern** im Analysefenster verwenden.
Dieser Bericht enthaelt Browserstatus, Bildzaehler und Verarbeitungsereignisse.
Es werden keine Kamerabilder in die Diagnose aufgenommen und kein Video
aufgezeichnet. CSV-Exporte enthalten Messdaten und die Bildquellenkennung
`source_kind=browser_local_camera`. Jetson-Bilder behalten
`source_kind=live_browser_webrtc`; jeder Quellenwechsel startet einen neuen
Stream und einen neuen Messabschnitt.

## Nachweis und Grenzen

98 Sandbox-Tests und 38 Node-Tests sind bestanden. Neu geprueft sind unter
anderem Kamerafreigabe, Abbruch eines noch laufenden Starts, spaete Freigaben,
Kamerastopp, Fehlerhinweise, Erkennung alter Analysedienste sowie korrekte
Quellenkennzeichnung in Bildnachrichten, Diagnose und Exporten.

Ein synthetischer Durchlauf ueber echtes lokales HTTP und das Qt-Fenster
verarbeitet **30 Bilder und 28 bestaetigte Messungen** mit lokaler
Quellenkennzeichnung. Er prueft auch den Bildausfall. Wiederholbar mit:

```bash
cd bodenstation/video_sandbox
bash start_live_analysis.sh --self-test --self-test-source browser_local_camera
```

Belege: [Zusammenfassung](video_sandbox/test_results/mac_camera/summary.json),
[Analysefenster](video_sandbox/test_results/mac_camera/live_gui.png),
[Bildausfall](video_sandbox/test_results/mac_camera/stream_missing.png),
[Frameprotokoll](video_sandbox/test_results/mac_camera/frames.csv) und
[Messpunkte](video_sandbox/test_results/mac_camera/measurements.csv).
Die dabei angezeigten Bildraten stammen aus einem ungetakteten synthetischen
Lauf und belegen keine echte Kamerabildrate.

Der echte Mac-Kameraversuch ist erst nach Kamerafreigabe und Beobachtung
bestaetigt. Dieser lokale Test prueft weder Jetson-Hardware noch H.264,
WebRTC oder Mobilfunk. Die Karte zeigt Pixelkoordinaten einschliesslich
Kameraeigenbewegung. Browser-Medienzeit ist kein Kamera-Aufnahmezeitstempel;
`source_capture_time_available=0` bleibt gesetzt. GPS-/Bodenkoordinaten,
Kamera-Gesamtlatenz und allgemeine Erkennungsgenauigkeit sind damit nicht
nachgewiesen. Details zur gemeinsamen Verarbeitung: [Liveanalyse](LIVE_ANALYSE.md).
