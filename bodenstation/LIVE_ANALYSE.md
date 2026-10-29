# Klassische Liveanalyse und Pixelkarte

Stand: 29.10.2026. Der Benutzer hat den Jetson-Kameraempfang auf dem Mac
bestaetigt. Die zusaetzliche Analysebruecke ist implementiert und lokal mit
synthetischen Bildern geprueft. Der erste gemeinsame Lauf mit der echten
Kamera und angepasster Erkennung steht noch aus.

## Start auf dem Mac

Signaling auf 8080 und Browseroberflaeche auf 8081 laufen wie in
[BROWSER_LIVE.md](BROWSER_LIVE.md) beschrieben. Zusaetzlich ein Terminal oeffnen:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash start_live_analysis.sh
```

1. Im Mac-Browser `http://127.0.0.1:8081` oeffnen und **Verbinden** waehlen.
   Nach einem Update die Seite neu laden. Nach Neuladen/Neuverbinden muss der
   Jetson-Sender neu gestartet werden, weil Signaling keine Angebote wiederholt.
2. Auf dem Jetson den laufenden Sender mit **Strg+C** beenden und im Senderordner
   `bash start_browser_stream.sh` starten. Fuer diese Erweiterung aendert sich
   der Jetson-Code nicht.
3. Sobald das Livebild erscheint, im Browser **Analyse einschalten** waehlen.
4. Im separaten Mac-Analysefenster **Erkennung einstellen / Profile** oeffnen.
   Als ersten kontrollierten Versuch eine kleine weisse Karte vor dunklem
   Hintergrund langsam bewegen. Der Startfilter `profiles/live_white.json`
   sucht helle, wenig gesaettigte Flaechen. ROI auf den Versuchsbereich
   einschraenken und Flaechen-/Farbgrenzen anhand der Vorschau einstellen.

Erst ein bestaetigtes Ziel erzeugt Messpunkte. Bei konkurrierenden hellen
Objekten kann der Filter das falsche Objekt erfassen. Der Startfilter ist
kein allgemein gepruefter Kamera- oder Bootsdetektor.
Nach Zielverlust **Ziel neu erfassen** verwenden. Bei 5 Stichproben/s kann
schon eine laengere ausgelassene Stichprobe die konservative Trackinggrenze
von 0,35 s ueberschreiten. Der Tracker springt dann nicht automatisch auf
ein anderes Objekt. Erkennungsparameter und CSV-Daten lassen sich mit den
vorhandenen Sandbox-Bedienelementen speichern/exportieren.

## Datenweg und Grenzen

Jetson → WebRTC → Mac-Browser → lokale JPEG-Stichproben → OpenCV/Qt-Sandbox.
Die Browseranzeige bleibt der volle empfangene Videostrom. Die Analyse erhaelt
hoechstens 5 Stichproben/s, maximal 640 × 480, mit erhaltener Bildproportion.
Neben den Video-Darstellungsaufrufen prueft ein unabhaengiger Timer den
Zaehler neu dekodierter Bilder. Eine bloss weiterlaufende Medienzeit reicht
nicht fuer eine neue Stichprobe. Trotzdem kann der Browser bei minimiertem
oder vollstaendig verdecktem Video die Dekodierung oder Timer anhalten.
Browser und Analysefenster deshalb nebeneinander sichtbar lassen.
Es laeuft hoechstens eine Browseruebertragung gleichzeitig; im Analysedienst
wartet hoechstens das neueste Bild. Ueberholte Bilder werden verworfen.
Der Dienst bindet ausschliesslich `127.0.0.1:8082` und akzeptiert Bild-POSTs
nur von den beiden lokalen Browserurspruengen auf Port 8081.

Nach 0,8 s ohne aktuelles Bild zeigt die Analyse das letzte Bild mit einem
deutlichen Veraltet-Hinweis und entfernt den aktuellen Kartenpunkt. Das Bild
wird bei kurzen Aussetzern nicht mehr durch eine schwarze Flaeche ersetzt. Die historische Spur bleibt mit einer
Unterbrechung erhalten. Es werden keine kuenstlichen Bildzeilen oder
vorhergesagten Positionen als Messung exportiert. Ein neuer Browserstream
beginnt einen neuen Messabschnitt; bisherige CSV-Zeilen bleiben erhalten.

Die Karte zeigt **Bildkoordinaten in Pixeln**. Kameraeigenbewegung ist darin
enthalten. Live-Kalibrierung, Boden-/GPS-Koordinaten und Videoaufnahme sind
in dieser Erweiterung nicht freigeschaltet.

CSV-Zeilen kennzeichnen `source_kind=live_browser_webrtc`, Stream-ID,
Browser-Stichprobenindex, Browser-Medienzeit, optional dargestellte Framezahl,
JPEG-Pruefsumme, Empfangsgroesse und lokalen Empfangszeitpunkt.
Die Browser-Medienzeit ist **kein Jetson-Aufnahmezeitstempel**; aus diesen
Daten laesst sich keine durchgaengige Aufnahmelatenz bestimmen.
`source_capture_time_available=0` kennzeichnet diese Grenze ausdruecklich.

## Lokaler Nachweis

```bash
cd bodenstation/video_sandbox
.venv/bin/python -m unittest discover -p 'test_*.py'
bash start_live_analysis.sh --self-test
```

81 Sandbox-Tests, 16 Node-Signaling-/Browser-Tests und 10 Sender-Tests sind
bestanden. Die 16 Python-Tests der Liveanalyse pruefen unter anderem echte HTTP-Anfragen,
Ursprungspruefung, Reihenfolge, begrenzte Bildwarteschlange, Exportmetadaten,
Zielverlust und Streamwechsel. Acht JavaScript-Tests der Uebergabe pruefen die
Stichprobenlogik mit Testobjekten.

Der synthetische HTTP-/GUI-Durchlauf liefert 30 verarbeitete Bilder und
28 bestaetigte Messungen. Belege:
[Zusammenfassung](video_sandbox/test_results/live_analysis/summary.json),
[GUI](video_sandbox/test_results/live_analysis/live_gui.png),
[Bildausfall](video_sandbox/test_results/live_analysis/stream_missing.png),
[Frameprotokoll](video_sandbox/test_results/live_analysis/frames.csv),
[Messungen](video_sandbox/test_results/live_analysis/measurements.csv).

Dieser Nachweis verwendet synthetische JPEGs ueber echtes lokales HTTP und
das Qt-Fenster. Er umfasst keinen echten Browser-Canvas-/WebRTC-Durchlauf
und keine Jetson-Hardware. Genauigkeit, Live-Bildrate, Wiederanlauf und
Dauerstabilitaet des gesamten Analysewegs muessen am realen Aufbau noch
geprueft werden. Die bestehenden Offline-Referenzdaten und die eingefrorene
Transferauswertung wurden durch diese Erweiterung nicht geaendert.

## Korrektur nach Rueckmeldung zum schwarzen Analysebild

Der Benutzer meldet ein laufendes Browserbild bei wiederholt schwarzer Analyse.
Bei der lokalen Diagnose blieb der Analysedienst erreichbar, der Empfangszaehler
jedoch acht Sekunden bei 355 stehen (keine verworfenen oder abgelaufenen Bilder).
Damit ist eine ausbleibende Browseruebergabe belegt; der konkrete Grund im
Browser war mangels Browserdiagnose nicht direkt messbar. Die bisher allein
von Darstellungsaufrufen abhaengige Abtastung wurde um den Timer mit
Dekodierzaehler ergaenzt. HTTP-Fehler zeigt der Browser nun mit dem konkreten
Grund. `/health` nennt ausserdem Alter und letzten Abstand empfangener Bilder.
Die Tests simulieren pausierende Darstellungsaufrufe, eingefrorene Frames,
HTTP-Ablehnung und Wiederaufnahme. Reale Bestaetigung dieser Korrektur steht aus.
