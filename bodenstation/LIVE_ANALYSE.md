# Klassische Liveanalyse und Pixelkarte

Ergaenzung vom 05.11.2026: [Live-Feldkarte mit festem Ursprung](video_sandbox/FIELD_MAPPING.md).
`bash start_field_mapping.sh` startet die neue Hintergrundkartierung mit
mehreren Farbziel-IDs und Koordinaten relativ zu einem gewaehlten Bodenpunkt.
Der nachfolgend beschriebene Bildspurmodus bleibt separat verfuegbar.

**Jetson ohne Browser:** Der [direkte WebRTC-Empfang](JETSON_DIREKT.md)
uebergibt dekodierte Bilder im selben Programm an die Analyse. Er verwendet
die Empfaenger-ID `pcB-direct` und wird mit `bash start_jetson_analysis.sh`
gestartet. Ein lokaler H.264-/WebRTC-/Qt-Test einschliesslich ausgeblendetem
Fenster und Senderneustart ist bestanden; der kurze echte Jetson-Empfang
wurde am 05.11. ebenfalls bestaetigt. Der reale Feldkarten-Test steht noch aus.

**Lokaler Test ohne Jetson:** Die [Mac-Kamera-Anleitung](MAC_KAMERA_TEST.md)
beschreibt den Heimtest mit derselben Verarbeitung.
Fuer den aktuellen Heimtest `bash start_mac_camera.sh` in `video_sandbox`
starten. Die direkte Kameraquelle `mac_camera_native` umgeht die im
Benutzerprotokoll beobachtete Browser-Drosselung. Die optionale Kameraseite
`http://127.0.0.1:8081/mac-camera` verwendet `browser_local_camera`.
Der Benutzer bestaetigt anschliessend, dass beim direkten Mac-Kameralauf
keine Haenger mehr auftreten. Die Zielerkennung und ein gemessener Dauerlauf
sind weiterhin zu pruefen; der Jetson-Empfang ist davon unabhaengig.

Stand: 29.10.2026. **Der Benutzer bestaetigt den erfolgreichen Wiederanlauf
nach dem Wechsel von Safari zurueck zum VS-Code-Browser.** Fuer diesen Aufbau
wird der integrierte VS-Code-Browser in einem eigenen Fenster verwendet.
Safari empfaengt im Gegenversuch Videodaten, liefert aber keine nutzbaren
Bilder an die Analyse. Die genaue interne Ursache ist noch nicht bestimmt.

Ein kurzer realer Kontrollstand zeigt 45 angenommene und 44 verarbeitete
Bilder bei einem ersetzten Zwischenbild. Eine lokale Empfangsraten-
Momentaufnahme betraegt 20,2 Bilder/s. Zielerkennung und Dauerstabilitaet
sind damit noch nicht abgenommen. Ablauf und Browserwahl:
[Bestaetigter Liveempfang](BROWSER_LIVE.md).

## Start auf dem Mac

Signaling auf 8080 und Browseroberflaeche auf 8081 laufen wie in
[BROWSER_LIVE.md](BROWSER_LIVE.md) beschrieben. Zusaetzlich ein Terminal oeffnen:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash start_live_analysis.sh
```

1. Im integrierten VS-Code-Browser im eigenen Fenster `http://127.0.0.1:8081` oeffnen und **Verbinden** waehlen.
   Nach einem Update die Seite neu laden. Nach Neuladen/Neuverbinden muss der
   Jetson-Sender neu gestartet werden, weil Signaling keine Angebote wiederholt.
2. Auf dem Jetson den laufenden Sender mit **Strg+C** beenden und im Senderordner
   `bash start_browser_stream.sh` starten. Fuer diese Erweiterung aendert sich
   der Jetson-Code nicht.
3. Sobald das Livebild erscheint, im Browser **Analyse einschalten** waehlen.
   Die **Analyserate** steht standardmaessig auf **20 Bilder/s**. Wahlweise
   10 oder 30 einstellen; die reale Rate haengt von Kamera, Browser und Mac ab.
4. Im separaten Mac-Analysefenster **Erkennung einstellen** oeffnen.
   Als ersten kontrollierten Versuch eine kleine weisse Karte vor dunklem
   Hintergrund langsam bewegen. Der Startfilter `profiles/live_white.json`
   sucht helle, wenig gesaettigte Flaechen. ROI auf den Versuchsbereich
   einschraenken und Flaechen-/Farbgrenzen anhand der Vorschau einstellen.

Erst ein bestaetigtes Ziel erzeugt Messpunkte. Bei konkurrierenden hellen
Objekten kann der Filter das falsche Objekt erfassen. Der Startfilter ist
kein allgemein gepruefter Kamera- oder Bootsdetektor.
Nach Zielverlust **Ziel neu erfassen** verwenden. Eine Bildluecke ueber
0,35 s ueberschreitet die konservative Trackinggrenze. Der Tracker springt dann nicht automatisch auf
ein anderes Objekt. Erkennungsparameter und CSV-Daten lassen sich mit den
vorhandenen Sandbox-Bedienelementen speichern/exportieren.

## Datenweg und Grenzen

Jetson → WebRTC → Mac-Browser → lokale JPEG-Stichproben → OpenCV/Qt-Sandbox.
Die Browseranzeige bleibt der volle empfangene Videostrom. Die Analyse erhaelt
standardmaessig bis zu 20 Bilder/s (waehlbar: 10, 20 oder 30), maximal
640 × 480, mit erhaltener Bildproportion. Die zeitliche Taktung verteilt die
Stichproben auch bei einer 30-FPS-Quelle passend, statt starr jedes zweite
Bild zu nehmen und dadurch auf 15 FPS zu fallen.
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

CSV-Zeilen kennzeichnen `source_kind=live_browser_webrtc` fuer Jetson-Bilder
beziehungsweise `source_kind=browser_local_camera` fuer die lokale Kamera, Stream-ID,
Browser-Stichprobenindex, Browser-Medienzeit, optional dargestellte Framezahl,
JPEG-Pruefsumme, Empfangsgroesse und lokalen Empfangszeitpunkt.
Die Browser-Medienzeit ist **kein Jetson-Aufnahmezeitstempel**; aus diesen
Daten laesst sich keine durchgaengige Aufnahmelatenz bestimmen.
`source_capture_time_available=0` kennzeichnet diese Grenze ausdruecklich.

Beim direkten Mac-Eingang ohne Browser stehen `source_kind=mac_camera_native`,
`frame_index_kind=camera_read_sequence` und `time_kind=local_monotonic_camera_read`.
Die lokale Lesezeit ist kein Hardware-Aufnahmezeitstempel. Die Pruefsumme
bezieht sich auf das empfangene BGR8-Pixelbild; Browser-/JPEG-Metadaten sind
leer. Derselbe Tracker, dieselbe Pixelkarte und dieselbe Bildaltersgrenze
bleiben aktiv. Kamera-Start, Stopp und Fehler werden ebenfalls protokolliert.

## Lokaler Nachweis

```bash
cd bodenstation/video_sandbox
.venv/bin/python -m unittest discover -p 'test_*.py'
bash start_live_analysis.sh --self-test
bash start_live_analysis.sh --benchmark
```

126 Sandbox-Tests einschliesslich zwoelf Stitching- und acht direkter WebRTC-Tests (mit installierten
Empfangsabhaengigkeiten) und 38 Node-Signaling-/Browser-Tests sind aktuell bestanden;
die 10 unveraenderten Sender-Tests waren zuvor bestanden. Die 24 Python-Tests der Liveanalyse pruefen unter anderem echte HTTP-Anfragen,
Ursprungspruefung, Reihenfolge, begrenzte Bildwarteschlange, Exportmetadaten,
Zielverlust und Streamwechsel. 15 JavaScript-Tests der Uebergabe pruefen die
Stichprobenlogik mit Testobjekten; vier weitere pruefen den unabhaengigen
Diagnosekanal. Neun Python-Tests pruefen strukturierte Logs, Rotation,
Browserberichte, deren Validierung und echte Diagnose-HTTP-Anfragen.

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
HTTP-Ablehnung und Wiederaufnahme. Der Benutzer berichtet anschliessend ueber sichtbare, aber stockende Analysebilder.
Die folgende Ausbaustufe erhoeht deshalb die Bildrate und macht sie messbar.

## Fluessigere Analyse und neues Layout

Das Livefenster zeigt jetzt das vollstaendige eingepasste Kamerabild links
und eine vergroesserte Pixelkarte rechts. Die wichtigsten Aktionen bleiben
oben erreichbar; Anzeigeoptionen und Protokoll haben eigene Register.
Offline-Funktionen ohne Live-Unterstuetzung werden im Livefenster ausgeblendet.
Die Darstellung wurde bei 1280 × 800 und 1024 × 700 geprueft.

Vier Kennzahlen zeigen Empfangsrate, tatsaechlich verarbeitete Bilder/s,
mittlere Verarbeitungszeit und Alter des letzten lokal empfangenen Bildes.
Die Raten verwenden ein kurzes gleitendes Zeitfenster und fallen bei
Bildausfall auf null. Bildalter und Verarbeitungszeit umfassen keine
Aufnahme-/Mobilfunk-/WebRTC-Gesamtlatenz. Die Karte wird hoechstens zehnmal/s
neu gezeichnet, das Video bei jedem verarbeiteten neuen Bild. Veraltete
Zwischenbilder werden weiterhin uebersprungen; es gibt keine lange Warteschlange.

Der getaktete synthetische HTTP-/Qt-Test hat 80 von 80 Bildern mit Zielrate
20 Bilder/s verarbeitet, ohne ersetzte oder abgelaufene Bilder. Die lokale
Verarbeitungszeit lag bei 95 Prozent unter 12 ms. Dieser Test verwendet das
Qt-Offscreen-Backend und enthaelt weder Browserkodierung noch reale
Bildschirmausgabe oder Jetson-Netzwerk. Er beweist keine reale Kamera-Bildrate.
Details: [Messwerte](video_sandbox/test_results/live_analysis/performance.json),
[Layout 1280](video_sandbox/test_results/live_analysis/layout_1280.png),
[Layout 1024](video_sandbox/test_results/live_analysis/layout_1024.png).

Nach einem Update das Analysefenster schliessen (Messpunkte bei Bedarf vorher
exportieren), mit `bash start_live_analysis.sh` neu starten und die Browserseite
neu laden. Danach Empfang verbinden, Jetson-Sender neu starten und Analyse
einschalten. Am Jetson ist fuer diese Ausbaustufe kein Quellcode-Update noetig.

## Pruefung: absichtliches Anhalten bei einer neuen Erkennung?

Im aktuellen Livepfad loest ein neu erkanntes Objekt keine Pause aus.
Jedes neue Browserbild wird verarbeitet; Pause und manuelle Markierung
sind im Livefenster gesperrt. Ein Regressionstest fuehrt acht Bilder durch
die erste Zielbestaetigung und die anschliessende Verfolgung: acht
Frameprotokollzeilen, sechs Messpunkte, kein Aufruf der Pausenfunktion.
Die automatische Meldung nach 0,8 s bezeichnet fehlende Browserbilder.
Sie ist keine absichtliche Analysetaktung.

In der separaten Videodatei-Sandbox gibt es dagegen absichtliche Pausen beim
manuellen Markieren, bei Kalibrierung, Referenzeingabe und Erkennungsdialog.
Das erklaert die Erinnerung an eine Standbildfunktion. Die normale
Objekterkennung selbst loest auch dort keine automatische Pause aus.

Bei der weiteren Codepruefung wurde eine unabhaengige Blockademoeglichkeit
gefunden: Die bisherige JPEG-Kodierung wartete ohne eigene Frist auf
`toBlob`-/`FileReader`-Callbacks und hielt dabei den einzigen Uebergabeplatz
belegt. Ein ausgebliebener Callback konnte deshalb alle Folgeframes
blockieren, auch nach Aus-/Einschalten. Dass genau dieser Fall die realen
Aussetzer verursacht hat, ist ohne Browsertrace nicht belegt.

Die kleine 640x480-JPEG-Kopie wird nun direkt per `toDataURL` erstellt.
Zusaetzlich begrenzen Fristen das Warten auf asynchrone Kodierung und
HTTP-Antwort, einschliesslich einer Fehlerantwort. Abbrechen und sofortiger
Neustart verwenden getrennte Vorgaenge; alte Antworten koennen keinen neuen
Uebergabeplatz freigeben. Im Browser nennt der Statustext die aktuelle Stufe
oder einen konkreten Fehler, und ein fehlgeschlagener Versuch gibt den Platz
fuer das naechste Bild frei. Tests simulieren einen nie antwortenden Kodierer,
einen nie antwortenden Transport sowie alte Antworten nach einem Neustart.
Der normale flussige Kameraempfang im Browser bleibt laut Benutzer auch
waehrend der Analyseaussetzer sichtbar; seine Unterbrechung durch ein
verdecktes Fenster wird daher nicht als bewiesene Ursache behandelt.

Diese Korrektur betrifft nur die Browseruebergabe. Zum Laden der neuen
JavaScript-Datei die Empfangsseite neu laden, Empfang verbinden, danach den
Jetson-Sender neu starten und Analyse einschalten. Das Analysefenster kann
mit seinen bisherigen Messdaten geoeffnet bleiben.

## Diagnose bei stockendem Bild

Nach dem Update Analysefenster neu starten und Browserseite neu laden.
Die neue HTTP-Route fuer Browserdiagnosen wird vom Analysedienst bereitgestellt.
Der uebliche Ablauf bleibt: Empfang verbinden, danach Jetson-Sender starten,
Analyse einschalten. Messpunkte vor dem Schliessen bei Bedarf exportieren.

Im Analysefenster das Register **Protokoll** waehlen. Oben steht der aktuelle
Diagnosehinweis. **Diagnose speichern** erzeugt eine ZIP-Datei mit dem
aktuellen Zustand, den letzten strukturierten Ereignissen und den verfuegbaren
Sitzungslogs. Der normale Speichern-Knopf darunter speichert nur den sichtbaren
Textverlauf. Der Diagnosebericht ist fuer die Fehlersuche vollstaendiger.

Automatische Dateien liegen in `bodenstation/video_sandbox/logs/` und heissen
`live_analysis_DATUM_UHRZEIT_PROZESS.jsonl`. Jeder Start erzeugt eine eigene
Sitzung; Zeitstempel tragen die Zeitzone Europe/Berlin. Pro Sitzung rotieren
bis zu drei Dateien mit jeweils etwa 2 MB. Die Oberflaeche behaelt 500 Zeilen,
der Diagnose-Export ausserdem bis zu 1000 aktuelle strukturierte Ereignisse.
Die Dateien enthalten technische Zustandswerte und Softwarepruefsummen, aber keine Kamera-JPEGs, Bildpixel, Passwoerter oder Zugangstoken.
Laufzeitlogs sind von Git ausgeschlossen.

| Kennung im Log | Bedeutung |
|---|---|
| `BROWSER_STATE` / `BROWSER_METRICS` | Browser meldet Sichtbarkeit, Videozustand, WebRTC-Dekodierzaehler, Versandzaehler, uebersprungene Versuche, Medienzeiten sowie JPEG-/HTTP-Dauer. |
| `HTTP_REJECT` | Ein Bild oder Diagnosebericht wurde abgewiesen; Statuscode und konkreter Grund stehen dabei, etwa zurueckspringende Zeitwerte oder angehaltene Analyse. |
| `HTTP_RESPONSE_ABORTED` | Der Client hat vor dem Ende der Serverantwort die Verbindung geschlossen. Das kann auch nach einem bereits angenommenen Bild passieren. |
| `FRAME_GAP` / `STREAM_RESUMED` | Dauer und letztes Bild einer Verarbeitungsluecke sowie spaetere Wiederaufnahme. Der Bericht enthaelt den letzten Browserzustand und dessen Alter. |
| `FRAME_EXPIRED` / `overwritten` | Ein bereits empfangenes Bild war zu alt oder wurde durch ein neueres ersetzt. Ersetzte Bilder werden als Zaehler zusammengefasst. |
| `GUI_EVENT_LOOP_DELAY` | Das Analysefenster hatte mindestens 250 ms keinen Verarbeitungstakt. Das belegt eine GUI-Verzoegerung, noch nicht deren Ursache. |
| `PROCESSING_SLOW` | Ein Bild benoetigte mehr als 50 ms fuer Verarbeitung und Anzeigevorbereitung. |
| `PROCESSING_ERROR` | Python-Ausnahme mit Frameindex und Stacktrace. Die Analyse wird ausdruecklich angehalten; Neustart ueber Analyse starten. |
| `TRACKING_CHANGED` | Zielsuche, Bestaetigung, Verfolgung oder Verlust mit Grund und Track-ID. Das ist getrennt von der Bilduebergabe. |
| `PIPELINE_METRICS` | Alle fuenf Sekunden Empfangsrate, angenommene/verarbeitete/abgewiesene Bilder, Ersetzungen, Laufzeiten und aktueller Browserbericht. |

Der Browser sendet ungefaehr einmal/s einen kleinen Diagnosebericht ueber
einen eigenen HTTP-Pfad. Dadurch kann ein JPEG-/Bildversandproblem gemeldet
werden, waehrend der Diagnosekanal weiterlaeuft. Auch dieser Kanal ist begrenzt
und kann ausfallen. Fehlt er seit mehr als drei Sekunden, wird das ausdruecklich
benannt; daraus wird keine unbewiesene Browser- oder Netzwerkursache abgeleitet.
Browser und Analysedienst verwenden keine gemeinsame Aufnahmeuhr. Browserdauern
werden als berichtete Messwerte gespeichert; empfangene Berichte erhalten einen
lokalen Zeitstempel. Die Softwarefingerprints im Sitzungsstart helfen, alte
laufende Programmstaende zu erkennen.

Im Browser steht zusaetzlich unter **Verbindungsprotokoll** alle fuenf Sekunden
eine kompakte Analyse-Diagnose. Dort erscheinen auch Fehler des Diagnosekanals,
selbst wenn der Analysedienst nicht erreichbar ist.

Pruefung: Der synthetische HTTP-/GUI-Test sendet einen klar gekennzeichneten
Browserfehler und zeigt ihn beim Bildausfall im Analyseprotokoll.
[Protokollvorschau](video_sandbox/test_results/live_analysis/diagnostics_gui.png),
[strukturierte Testereignisse](video_sandbox/test_results/live_analysis/diagnostic_events.jsonl).
Der Test bleibt ein lokaler synthetischer Nachweis; reale Ursachen werden erst
mit dem Diagnosebericht des betroffenen Kameralaufs bestimmt.

## Reale Diagnose: eingebetteter VS-Code-Browser

Der erste Benutzerbericht enthaelt 22 Bildluecken, ausnahmslos mit
`visibility=hidden` im Code-/Electron-Browser, bei 687/687 verarbeiteten Bildern
und ohne HTTP- oder Verarbeitungsfehler. Im sichtbaren Zustand zeigen die
Raten-Stichproben ungefaehr 20 Bilder/s. Der damalige Safari-Gegenversuch ist inzwischen abgeschlossen: Safari
zeigt trotz ankommender Daten kein nutzbares Bild. Der Benutzer bestaetigt
den erfolgreichen Rueckwechsel zu VS Code im eigenen Browserfenster. Daten, Einordnung und exakter Testablauf:
[Reale Live-Diagnose](video_sandbox/LIVE_DIAGNOSE_2026-10-29.md).

## Verbunden, aber keine neuen Videobilder

Die Ports sind bewusst getrennt: `http://127.0.0.1:8081` ist die Webseite,
`ws://127.0.0.1:8080` ihr Signaling-Server auf dem Mac und `127.0.0.1:8082`
die lokale Analysebruecke. Der Jetson erreicht denselben Signaling-Server
ueber `ws://100.89.99.65:8080`. Die Adressen muessen auf den zwei Geraeten
nicht gleich aussehen.

Ein spaeterer Safari-Lauf meldet eine verbundene WebRTC-Sitzung, aber nur
zwei dekodierte Frames und anschliessend keinen Fortschritt. Analyse war
in dieser Momentaufnahme ausgeschaltet. Die Ursache des Safari-Stillstands
ist noch nicht geklaert; sie wird nicht pauschal dem Codec zugeschrieben.

Die Browserdiagnose protokolliert jetzt zusaetzlich Videobytes, RTP-Pakete,
vollstaendige Frames, verworfene Frames, Keyframes, NACK/PLI und den
ausgehandelten Codec. Nicht verfuegbare Zaehler bleiben `null`, statt als
null empfangene Pakete ausgegeben zu werden. Bei Bildstillstand unterscheidet
die Webseite zwischen fehlenden neuen Videodaten und ankommenden Daten ohne
neue dekodierte Frames. Damit laesst sich der naechste Lauf gezielt eingrenzen.
Felddefinitionen: [RTCInboundRtpStreamStats](https://developer.mozilla.org/en-US/docs/Web/API/RTCInboundRtpStreamStats).
Diese Ergaenzung aendert weder Codec noch Senderpipeline.

Nachtrag zur Safari-Diagnose: Die erweiterten Zaehler melden in einem weiteren
Schnappschuss bereits rund 2,1 MB, 4027 RTP-Pakete und 414 vollstaendige Frames.
Die Videodaten erreichen also den Browser. Das beweist noch keine laufende
Darstellung. Fehlende `framesDecoded`-Werte werden nun als nicht verfuegbar
statt als null behandelt; fuer die Bildanzeige kann der lokale Videozaehler
als Rueckfall dienen. **Bild starten** bleibt bei ausstehendem automatischem
Wiedergabestart sichtbar und wird bei Bildstillstand wieder angeboten.
Diese Aenderung ist getestet. Safari liefert im folgenden Benutzerlauf
weiterhin kein nutzbares Livebild; gearbeitet wird deshalb mit VS Code.

## Aktueller Browser nach dem Safari-Gegenversuch

Auf Wunsch des Benutzers wird wieder der VS-Code-Browser verwendet, weil der
Safari-Lauf trotz wachsender RTP-Zaehler keine darstellbaren Bilder liefert.
Neue Projekt-Browserseiten oeffnen deshalb mit `workbench.browser.newTabPlacement`
im Modus `window`. Das Browserfenster neben der Qt-Analyse sichtbar lassen;
die vorherige Safari-Empfangsseite zuerst trennen. Die Diagnosehinweise empfehlen
jetzt diesen Ablauf und fordern keinen erneuten Wechsel zu Safari.
Der eigene Fenstermodus schaltet die Electron-Hintergrunddrosselung nicht ab.
Der Benutzer bestaetigt den erfolgreichen Wiederanlauf. Ein kontrollierter
Dauerlauf und ein neuer vollstaendiger Diagnosebericht bleiben offen.
Ablauf: [Browser-Liveempfang](BROWSER_LIVE.md#bestaetigter-ablauf-vs-code-browser-im-eigenen-fenster).
