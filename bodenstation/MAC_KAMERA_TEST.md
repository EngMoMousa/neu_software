# Liveanalyse mit der Mac-Kamera testen

Stand: 29.10.2026. **Fuer den Heimtest die direkte Kamera verwenden.**
Dieser Modus verwendet dieselben klassischen Filter, denselben Tracker, dieselbe
Pixelkarte und dieselbe begrenzte Bildablage wie die Jetson-Liveanalyse.
Jetson, Browser, Tailscale und Netzwerkdienste werden dafuer nicht benoetigt.
Der Browser-Kameraversuch funktioniert grundsaetzlich, stockt jedoch bei
`visibility=hidden`. Deshalb ist er nur noch ein optionaler Vergleichsweg.
**Echter direkter Kameralauf vom Benutzer bestaetigt:** Nach dem Wechsel zum
direkten Kameraeingang meldet der Benutzer „okay jtzt hängt nichts“.
Das bestaetigt die beobachtete fluessige Anzeige im aktuellen Versuch.
Dauerbildrate, Gesamtlatenz und Zielerkennung sind damit noch nicht gemessen.
Beleg: [Benutzerrueckmeldung](video_sandbox/test_results/native_mac_camera/user_confirmation_2026-10-29.json).

## Direkte Kamera starten

1. Auf der Browser-Kameraseite **Kamera stoppen** waehlen und die Kamera-Seite
   schliessen. Auch alte Jetson-Empfangsseiten schliessen. Sonst koennen sie
   weiterhin die Kamera belegen oder Diagnosemeldungen schicken.
2. Bisherige Daten im alten Analysefenster bei Bedarf exportieren, dann dieses
   Fenster schliessen.
3. In einem Mac-Terminal starten:

   ```bash
   cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
   bash start_mac_camera.sh
   ```

   Das oeffnet die Kamera direkt im Analysefenster. macOS-Kamerazugriff fuer
   die startende Anwendung gegebenenfalls erlauben. Unter **Systemeinstellungen →
   Datenschutz & Sicherheit → Kamera** pruefen, wenn die Kamera nicht geoeffnet
   werden kann. Bei einer externen Kamera gegebenenfalls
   `bash start_mac_camera.sh --camera-index 1` versuchen.
4. Im Fenster muss **Live · Mac-Kamera direkt** erscheinen. Danach wie unten
   beschrieben den Suchbereich und das weisse Testziel einstellen.

**Analyse stoppen** beendet die Kamera; **Analyse starten** oeffnet sie erneut.
Ein fehlgeschlagener Zugriff erscheint im Protokoll mit `CAMERA_ERROR` und
laesst sich mit **Kamera neu starten** wiederholen. Ein noch blockierter
Kameratreiber kann erst nach seiner Freigabe erneut geoeffnet werden.

Der Kameraleser laeuft in einem eigenen Thread, liest die Kamera fortlaufend
und uebergibt standardmaessig bis zu 20 Bilder/s. Nur das neueste Bild wartet
auf die Analyse. Ein langsamer Treiber blockiert somit nicht die Qt-Oberflaeche.
Die angefragten 640 × 480 und 30 Kamera-Bilder/s kann der Treiber abweichend
beantworten; Bilder werden proportional auf maximal 640 × 480 verkleinert.
Es gibt keine Browser-Sichtbarkeitsbedingung und keine HTTP-/JPEG-Zwischenstufe.
Die Quelle lautet im Export `mac_camera_native`, die Zeitart
`local_monotonic_camera_read`: Zeit seit dem ersten erfolgreichen Lesen,
kein Hardware-Aufnahmezeitstempel. Die Pruefsumme bezieht sich auf das
empfangene BGR8-Pixelbild; das JPEG-Pruefsummenfeld bleibt leer.

## Befund zum Einfrieren

Das Benutzerprotokoll von 21:06:16 bis 21:07:53 zeigt anfangs **20,54 Bilder/s**.
Ab `visibility=hidden` sinkt die Uebergabe auf etwa **1 bis 2 Bilder/s**.
Es sind **32 Bildluecken**, maximal **4,256 s** bis zum Wiederanlauf,
aber keine HTTP-Abweisungen oder Verarbeitungsfehler protokolliert.
Bei einer 0,8-s-Altersgrenze entsteht dadurch der Wechsel zwischen
veraltetem und frischem Bild. Zusaetzlich schreibt eine alte Empfangsseite
weiterhin den unveraenderten Zaehler `sent=45` in den Diagnosekanal.
Diese Meldungen werden nun getrennt ignoriert, sobald ein anderer Stream
aktiv ist; sie koennen den aktiven Browserstatus nicht mehr ersetzen.

Das passt zur dokumentierten Electron-Sichtbarkeit auf macOS: Ein vollstaendig
verdecktes Fenster kann `hidden` melden. Der konkrete Browser-intern ausgeloeste
Mechanismus ist nicht isoliert. Quelle:
[Electron BrowserWindow](https://www.electronjs.org/docs/latest/api/browser-window#page-visibility).
Protokoll-Pruefsumme und Kennzahlen:
[Befund](video_sandbox/test_results/native_mac_camera/browser_freeze_evidence.json).

## Optional: Kamera ueber den Browser vergleichen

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
- Im Analysefenster muss **Live · Mac-Kamera direkt** beziehungsweise beim
  optionalen Browserweg **Live · Mac-Kamera** erscheinen. Empfangs- und
  Analyserate sollen bei sichtbaren Fenstern fortlaufend aktualisiert werden.
  Zielrate sind standardmaessig 20 Bilder/s; die tatsaechliche Rate ist abhaengig
  von Kamera und Rechner sowie beim Browserweg dessen Sichtbarkeit.
- Nach Bestaetigung des Ziels sollen Messpunkte und eine Spur entstehen.
  Bei Zielverlust **Ziel neu erfassen** klicken.
- **Analyse stoppen** beendet die direkte Kamera; im Browserweg beendet
  **Kamera stoppen** alle Kameratracks. Nach 0,8 s ohne neue Bilder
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

106 Sandbox-Tests und 38 Node-Tests sind bestanden. Neu geprueft sind unter
anderem Kamerafreigabe, Abbruch eines noch laufenden Starts, spaete Freigaben,
Kamerastopp, Fehlerhinweise, Erkennung alter Analysedienste sowie korrekte
Quellenkennzeichnung in Bildnachrichten, Diagnose und Exporten.

Der direkte Kameraleser ist mit einem simulierten Treiber geprueft:
begrenzte Bildablage, proportionale Verkleinerung, Abtastung einer 30-FPS-Quelle
mit etwa 20 Bildern/s, spaetes Oeffnen nach Abbruch, Treiberfreigabe,
Kamerafehler, Stoppen/Neustarten und Quellen-/Zeitkennzeichnung im selben
Tracker und im Qt-Fenster. Wiederholbarer synthetischer Gesamtlauf:

```bash
cd bodenstation/video_sandbox
bash start_mac_camera.sh --self-test
```

Belege: [Zusammenfassung](video_sandbox/test_results/native_mac_camera/summary.json),
[Analysefenster](video_sandbox/test_results/native_mac_camera/live_gui.png),
[Frames](video_sandbox/test_results/native_mac_camera/frames.csv) und
[Messungen](video_sandbox/test_results/native_mac_camera/measurements.csv).
Dieser Test verwendet keine echte Kamera und prueft keine macOS-Freigabe.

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

Die fluessige Anzeige mit echter direkter Mac-Kamera ist inzwischen durch
die Benutzerrueckmeldung bestaetigt. Es liegt dazu kein exportiertes
Messprotokoll vor. Dieser lokale Test prueft weder Jetson-Hardware noch H.264,
WebRTC oder Mobilfunk. Die Karte zeigt Pixelkoordinaten einschliesslich
Kameraeigenbewegung. Weder Browser-Medienzeit noch lokale Lesezeit sind Kamera-Aufnahmezeitstempel;
`source_capture_time_available=0` bleibt gesetzt. GPS-/Bodenkoordinaten,
Kamera-Gesamtlatenz und allgemeine Erkennungsgenauigkeit sind damit nicht
nachgewiesen. Details zur gemeinsamen Verarbeitung: [Liveanalyse](LIVE_ANALYSE.md).
