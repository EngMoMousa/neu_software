# Live-Diagnose und bestaetigte Loesung vom 29.10.2026

**Abschluss: Nach dem Wechsel von Safari zurueck zum integrierten
VS-Code-Browser funktioniert das Livebild wieder. Der Benutzer bestaetigt den
Erfolg und ordnet den fehlgeschlagenen Empfang Safari zu.** Fuer diesen
Projektaufbau wird daher der VS-Code-Browser in einem eigenen Fenster verwendet.
Die genaue interne Safari-/WebKit- oder H.264-Ursache ist nicht bestimmt.

Der aktuelle Startablauf steht in [BROWSER_LIVE.md](../BROWSER_LIVE.md).
Die technische Gegenueberstellung und Herkunfts-Pruefsummen sind in
[browser_comparison_2026-10-29.json](test_results/live_analysis/browser_comparison_2026-10-29.json)
gespeichert. Originale Diagnose-ZIPs und automatische Laufzeitlogs bleiben lokal.

## Aufbau

- Mac: Tailscale `100.89.99.65`; Jetson `mb-desktop`: `100.64.225.27`.
- Jetson-Kamera: C922 Pro Stream Webcam, USB `/dev/video0`, YUY2,
  640 × 480, Startvorgabe 30 fps; `x264enc`, Zielbitrate 1200 kbit/s.
- Jetson-Startordner: `/home/mb/Desktop/jetson/sender`.
- Sender: `bash start_browser_stream.sh`, Sender-ID `pcA`.
- Signaling: Jetson → `ws://100.89.99.65:8080`, Browser auf dem Mac →
  `ws://127.0.0.1:8080`; beide Adressen fuehren zum selben Mac-Server.
- Empfangsseite: `http://127.0.0.1:8081`, Empfaenger-ID `pcB`.
- Bilduebergabe zur klassischen Qt-/OpenCV-Analyse: lokal auf Port 8082.
- Analyse-Zielrate: standardmaessig 20 Bilder/s, im Browser 10/20/30 waehlbar.

## 1. Ausgangsproblem: stockende Analyse bei laufendem Browserbild

Die erste Livebruecke war auf fuenf Bilder/s begrenzt. Diese Grenze wurde auf
20 Bilder/s als einstellbaren Standard angehoben. Das Analysefenster erhielt
ein groesseres eingepasstes Bild, Pixelkarte, direkt erreichbare Bedienung
und Anzeigen fuer Empfangsrate, Analyserate, Verarbeitungsdauer und Bildalter.

Daneben wurden echte Bildluecken beobachtet. Nach 0,8 s ohne neues Bild zeigt
die Analyse den letzten Frame als veraltet und unterbricht den aktuellen
Messpfad. Eine neue Objekterkennung pausiert den Livestrom nicht. Absichtliche
Standbildfunktionen gibt es in der getrennten Videodatei-Sandbox, etwa beim
manuellen Markieren oder bei bestimmten Einstelldialogen.

## 2. Erste reale Diagnose: ausgeblendeter VS-Code-Browser

Der Bericht `live_diagnose.zip` umfasst den Zeitraum
2026-10-29T15:06:39.065+01:00 bis 15:08:05.454+01:00, Zeitzone Europe/Berlin.
Seine SHA-256 ist
`1779187c14f55fa206ff4884679a625ef47bb9e666fc5a9f99a0bc290c71bc87`.

- Browserkennung: `Code/1.142.0`, Chromium und `Electron/43.7.7`.
- Alle **22 Bildaussetzer** enthalten den Browserstatus `visibility=hidden`.
- **687 Bilder angenommen und 687 verarbeitet**, keine Ersetzungen,
  abgelaufenen/abgewiesenen Bilder oder abgebrochenen HTTP-Antworten.
- Verarbeitungsmittelwerte der regelmaessigen Berichte meist 8–9 ms.
- Laengster bis zum Export abgeschlossener Bildaussetzer: **7,814 s**.
- Einmal wurde zusaetzlich ein GUI-Taktabstand von **1,338 s** protokolliert.
- Bei `visible`: Raten-Momentaufnahmen 19,02–20,48 Bilder/s; bei `hidden`:
  0–5,58 Bilder/s. Das sind lokale gleitende Raten, keine Kamera-/Mobilfunkmessung.

Diese Zuordnung spricht fuer Hintergrunddrosselung in diesem Lauf. Eine fuer
den Benutzer noch sichtbare Browserflaeche kann intern als `hidden` gemeldet
werden. Electron dokumentiert den Einfluss von `backgroundThrottling` auf
Animationen, Timer und Page Visibility:
[Electron WebPreferences](https://www.electronjs.org/docs/latest/api/structures/web-preferences#backgroundthrottling).
Die konkrete Electron-Host-Konfiguration wurde nicht experimentell veraendert.

## 3. Gegenversuch mit Safari: Verbindung und Pakete, aber kein nutzbares Bild

Safari wurde als externer Vergleich ausprobiert. Auf dem Jetson waren der
30-Frame-Encoder-Test, `Answer accepted` und `ICE ... CONNECTED` erfolgreich.
Trotzdem erschien kein laufendes nutzbares Video. Diese Terminalmeldungen
bestaetigen Aushandlung und ICE-Verbindung, nicht die erfolgreiche Bilddarstellung.

Der vom Benutzer eingefuegte Safari-Verlauf vom 29.10.2026,
16:05:06–16:07:11, zeigt unter anderem:

| Zaehler | Erster Transportbericht | Letzter Transportbericht |
|---|---:|---:|
| Videobytes | 24.316.219 | 42.142.321 |
| RTP-Pakete | 46.994 | 80.732 |
| Empfangene vollstaendige Frames | 4.849 | 8.378 |
| Berichtete Keyframes | 960 | 1.585 |
| Berichtete PLI | 1.012 | 1.725 |

Der Codec wird als `video/H264` gemeldet. Gleichzeitig treten wiederholt
`waiting` und `pause` auf; fuer die Analyse stehen keine nutzbaren Videobilder
bereit. Ein `disconnected`/`connected`-Wechsel ist ebenfalls protokolliert.
Die Transportzaehler zeigen, dass Daten Safari erreichen. Sie beweisen keine
funktionierende Darstellung. Auch gemeldete Keyframe-/Decoderzaehler werden
nicht als Nachweis fuer ein sichtbares Bild behandelt.

Damit war der Adressunterschied zwischen Webseite auf 8081 und Signaling auf
8080 keine Erklaerung fuer diesen Safari-Versuch. Ein bestimmter Codecfehler,
eine allgemeine Safari-Unvertraeglichkeit oder ein Tailscale-Ausfall wurden
nicht abschliessend nachgewiesen. Nach der Rueckmeldung des Benutzers wird
Safari fuer diesen aktuellen Aufbau nicht weiter als Arbeitsweg verwendet.

## 4. Rueckwechsel zu VS Code: vom Benutzer als erfolgreich bestaetigt

Auf ausdruecklichen Wunsch des Benutzers wurde wieder der integrierte
VS-Code-Browser verwendet. Neue Projekt-Browserseiten oeffnen in einem eigenen
Fenster, damit die Empfangsseite beim Wechsel auf einen Code-Tab sichtbar
bleiben kann. Vorher wurde der Safari-Empfang getrennt.

Der anschliessende lokale Ausschnitt aus
`live_analysis_20261029_161250_12520.jsonl` dokumentiert:

- Code-/Electron-Browser erkannt ab **16:14:45.683+01:00**.
- WebRTC `connected` um **16:15:20.645+01:00**.
- Bilduebergabe aktiviert und fortlaufender Versand danach.
- Momentaufnahme um **16:15:39.450+01:00**: **20,2 Bilder/s** Empfang.
- Kontrollstand um **16:15:54.457+01:00**: **45 angenommen, 44 verarbeitet,
  ein Zwischenbild ersetzt**, keine abgelaufenen oder abgewiesenen Bilder.
- In diesem Ausschnitt sind noch **null Ziel-Messpunkte** protokolliert.

Der Benutzer bestaetigt anschliessend: „okay hat funktioniert fehler lag im
saFARI“. Zusammen mit den Logs ist damit der funktionierende Video-/Analyse-
Eingang nach dem Browserwechsel dokumentiert. Der einzelne ersetzte Frame
entspricht dem vorgesehenen Verhalten der begrenzten Warteschlange.

Der gleiche Ausschnitt enthaelt beim spaeteren `hidden`-Zustand erneut Luecken
und danach einen getrennten Empfang. Der Erfolg ist deshalb eine funktionale
Bestaetigung und kein Nachweis eines unterbrechungsfreien Dauerlaufs.

## 5. Festgehaltene Softwareaenderungen

- Browserempfang mit ICE-Pufferung und unterdrueckten alten Antworten nach Abbruch.
- Native Sender-SDP-Kopie und Serialisierung im Promise-Callback; Encoder-Vortest.
  Fruehere Segmentation-Fault-Ursache bleibt ohne nativen Stacktrace unbewiesen.
- Kamera-Start im bestaetigten Rohformat ohne fehlendes `jpegdec`.
- Livebruecke: Standard-Zielrate 20 statt 5 Bilder/s, hoechstens ein Versand
  gleichzeitig und ein wartendes neuestes Bild; kein langer Rueckstau.
- JPEG-Kopie per `toDataURL`, Fristen fuer asynchrone Schritte und HTTP-Antworten,
  getrennte Vorgaenge nach Abbruch/Neustart. Ein haengender Callback blockiert
  dadurch nicht unbegrenzt den naechsten Versand.
- Letztes Bild bei Luecken als veraltet markieren, keine aktuellen Positionen erfinden.
- Transport-, Decoder- und Browserdiagnose ueber einen getrennten Statuskanal.
  Fehlende Zaehler bleiben `null`; `Bild starten` wird bei ausstehender Wiedergabe angeboten.
- Strukturierte lokale JSONL-Logs, Rotation, GUI-Protokoll und ZIP-Diagnoseexport.
- `.vscode/settings.json`: integrierte localhost-Links, integrierter Simple Browser,
  `workbench.browser.newTabPlacement=window`. Keine pauschale Abschaltung der Drosselung.

Die Sender-Wiederverbindung nach einem WebSocket-Abbruch wurde diskutiert,
ist aber im aktuellen Sender nicht implementiert. Bei `1006` sind Server und
Verbindung zu pruefen und der Sender nach dem Empfaenger neu zu starten.

## 6. Weiterhin offen

1. Laengerer kontrollierter Lauf mit sichtbarem Browserfenster und erneuter Diagnose.
2. Zielerkennung mit geeignetem Profil/ROI, Bestaetigung und Pixelpfad an einem realen Ziel.
3. Ende-zu-Ende-Latenz, Paketverluste und Wiederanlauf nach echten Netzwerkunterbrechungen.
4. Boden-/GPS-Koordinaten erst mit geeigneter Geometrie und realer Kalibrierung.

Die alten Offline-Referenzen und eingefrorenen Transferauswertungen wurden
fuer diese Browserkorrekturen nicht geaendert.
