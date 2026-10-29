# Kartierung - Stand der Bildverarbeitung

**Aktualisierung 20.10.2026:** Diese Dokumentation beschreibt den urspruenglichen
Bootvideo-Stand. Die Sandbox wurde seitdem um zeitliche Zuordnung,
Verlustzustaende, Quellframe-Zeitstempel, unterbrochene Kartenlinien und
HSV-Farbfenster erweitert. Aktuelle Verfahren und Realvideonachweise stehen im
[Tracking-Test](../video_sandbox/TRACKING_TEST.md). Die hier genannten historischen
Kennzahlen werden dadurch nicht zu Kennzahlen der neuen Tests.

Dokumentation zum Teilthema **Kartierung** im Projekt UAV-Videoverbindung.
Alle Bilder und Zahlen in diesem Dokument sind mit
[make_doku_bilder.py](make_doku_bilder.py) direkt aus dem Anwendungscode
erzeugt worden. Sie zeigen also den echten Programmstand und keine
nachgebaute Darstellung.

Rohdaten: [messpunkte_doku.csv](messpunkte_doku.csv),
Kennzahlen: [doku_kennzahlen.json](doku_kennzahlen.json).

---

## 1. Ausgangslage

Die uebernommene Software des Vorgaengerprojekts besteht aus drei Teilen:

| Teil | Aufgabe | Status |
|---|---|---|
| `jetson/sender` | Kamerabild per WebRTC senden | uebernommen, noch keine Hardware im Test |
| `bodenstation/signaling_server` | SDP-/ICE-Austausch (Node.js) | laeuft |
| `bodenstation/empfaenger` | Livebild + YOLO (Python/Qt/GStreamer) | startet auf Windows nicht |

Der Empfaenger bricht auf dem Entwicklungsrechner mit

```text
PyGObject/GStreamer Python-Bindings fehlen: Modul gi wurde nicht gefunden.
```

ab. Ohne Jetson und ohne GStreamer waere damit die gesamte Bildverarbeitung
blockiert gewesen.

**Loesung:** eine zweite Ausfuehrungsvariante
[video_sandbox/video_file_receiver.py](../video_sandbox/video_file_receiver.py),
die statt des WebRTC-Streams eine Videodatei mit OpenCV liest und in
derselben Qt-Oberflaeche anzeigt. Damit konnte die Kartierung entwickelt
werden, obwohl die Uebertragungsstrecke noch nicht steht.

```text
Stufe 1  video_sandbox         Videodatei, kein GStreamer      <- aktueller Arbeitsstand
Stufe 2  sandbox/dummy_webrtc  WebRTC lokal, sobald gi laeuft
Stufe 3  Jetson-Sender         echte Kamera ueber LTE/Tailscale
```

---

## 2. Testmaterial

Es wird ein fertiges Drohnenvideo aus dem Internet verwendet, in dem ein Boot
einen Kanal entlangfaehrt.

| Eigenschaft | Wert |
|---|---|
| Datei | `prepared_174759-852025163.mp4` |
| Aufloesung | 404 x 720 (Hochformat) |
| Bildrate | 29,97 fps |
| Laenge | 409 Frames, rund 13,6 s |

Das Boot ist bewusst nur ein **Stellvertreter** fuer das spaetere Zielobjekt.
Fachlich kommt es nicht darauf an, dass es ein Boot ist. Entscheidend ist die
Kette: Objekt im Luftbild finden, verfolgen, vermessen und in eine
Kartenposition umrechnen.

Vor der Verarbeitung wird jedes Frame proportional in eine feste
Anzeigeflaeche von **640 x 360 Pixeln** eingepasst
(`fit_frame_to_canvas`). Das Hochformat wird dabei nicht verzerrt, sondern
bekommt schwarze Raender. Alle folgenden Pixelangaben beziehen sich auf diese
640 x 360 Flaeche.

---

## 3. Warum nicht YOLO

Der erste Versuch lief ueber das vorhandene neuronale Netz. Beide Wege
scheiterten:

- Das **Modell des Vorgaengerprojekts** (`runs/detect/train/weights/best.pt`)
  kennt genau eine Klasse: `Eimer`. In einem Landschaftsvideo gibt es dafuer
  keinen Treffer.
- Das **COCO-Standardmodell** `yolov8n.pt` kennt zwar die Klasse `boat`,
  erkennt dieses Boot aus der Draufsicht aber unzuverlaessig und liefert
  Fehlklassen wie `clock` oder `parking meter`. Ursache ist die
  Vogelperspektive: COCO ist ueberwiegend auf Bilder aus Augenhoehe
  trainiert.

Konsequenz: YOLO bleibt im Code erhalten und laesst sich mit
`$env:DISABLE_YOLO="0"` wieder einschalten, ist aber standardmaessig aus.
Die Kartierung laeuft ueber **klassische Bildverarbeitung**. Diese ist fuer
das Ziel sogar guenstiger, weil sie ohne Training, ohne GPU und ohne
Trainingsdaten auskommt - alles Dinge, die im Projekt noch fehlen.

---

## 4. Die Verarbeitungskette

```text
Frame -> ROI -> Graubild -> Gauss -> Helligkeits- und HSV-Maske
      -> Morphologie -> Konturen -> Filter -> Messpunkt
```

Implementiert in der Klasse `ClassicBoatProcessor`
([video_file_receiver.py](../video_sandbox/video_file_receiver.py)).

![Die Verarbeitungsstufen im ROI-Ausschnitt](bilder/roi_vergleich.png)

*ROI-Ausschnitt durch alle Stufen. Von links: Graubild, Gauss-Glaettung,
Binaermaske, Morphologie, gefundene Konturen im Originalbild.*

### 4.1 ROI - Region of Interest

Statt das ganze Bild zu durchsuchen, wird nur ein senkrechter Streifen
ausgewertet: **47 % bis 72 % der Bildbreite**, in Pixeln `x = 300 ... 460`,
also ein Fenster von **160 x 360 Pixeln**.

Das ist der wichtigste Schritt gegen Fehlerkennungen. Ohne ROI konkurrieren
die hellen Fahrbahnmarkierungen der Strasse links, Bruecken und die schwarzen
Letterbox-Raender mit dem Boot. Mit ROI liegt nur noch der Kanal im
Suchbereich.

### 4.2 Grau und Gauss

Das Farbbild wird nach Grau gewandelt und mit einem Gauss-Kern 5 x 5
geglaettet. Die Glaettung entfernt das Rauschen der Wasseroberflaeche und
verhindert, dass einzelne Lichtreflexe spaeter als eigene Kontur auftauchen.

### 4.3 Maske - der eigentliche Trick

Das Boot ist weiss, das Wasser dunkel. Genutzt werden deshalb zwei
Bedingungen gleichzeitig, verknuepft mit `bitwise_and`:

| Bedingung | Parameter | Bedeutung |
|---|---|---|
| Helligkeit | `V >= 145` | nur helle Pixel |
| Saettigung | `S <= 95` | nur farbarme, also weissliche Pixel |

Die Saettigungsbedingung ist entscheidend: sonnenbeschienenes Laub am Ufer
ist ebenfalls hell, aber deutlich **gruen**, also stark gesaettigt. Es faellt
damit heraus, das weisse Boot bleibt uebrig. Anschliessend wird die Maske mit
dem ROI verschnitten.

### 4.4 Morphologie

```text
MORPH_OPEN   Ellipse 3x3   entfernt einzelne Stoerpixel
MORPH_CLOSE  Ellipse 5x5   schliesst Loecher im Bootsrumpf
```

Ergebnis ist eine zusammenhaengende weisse Flaeche pro Objekt.

### 4.5 Konturen und Filter

`cv2.findContours` mit `RETR_EXTERNAL` liefert die Aussenkonturen. Drei
Filter trennen das Ziel von Resten:

| Filter | Bereich | Zweck |
|---|---|---|
| Flaeche | 40 ... 3000 px² | zu kleine Reflexe und zu grosse Flaechen raus |
| Kantenlaenge | Breite und Hoehe > 4 px | Einzelpixel raus |
| Seitenverhaeltnis | 0,18 ... 3,2 | lange duenne Streifen (Ufer, Markierung) raus |

Die verbleibenden Kandidaten werden nach Flaeche sortiert. Der groesste gilt
als Ziel.

### 4.6 Messpunkt

![Messpunkt im Original und in der Binaermaske](bilder/zoom_messpunkt.png)

*Vierfache Vergroesserung. Links Originalbild, rechts dieselbe Stelle in der
Morphologie-Maske. Gelb die Bounding-Box, tuerkis der Messpunkt.*

Als Messpunkt dient **nicht** der Boxmittelpunkt, sondern die
**untere Mitte** der Bounding-Box:

```python
measurement_point = (x + width // 2, y + height)
```

Das ist bewusst so gewaehlt. Bei einer Schraegsicht der Kamera ist die
Unterkante des Objekts der Punkt, der die Bodenebene beruehrt. Nur dieser
Punkt laesst sich spaeter ueber eine Homographie korrekt auf die Karte
projizieren. Der Boxmittelpunkt liegt dagegen ueber dem Boden und wuerde
einen hoehenabhaengigen Versatz erzeugen.

---

## 5. Koordinatensystem der Kartierung

Der Ursprung `(0,0)` liegt fest **unten rechts in der ROI**, bei
Pixel `(460, 360)`. Er ist an das Bild gebunden, nicht an das Objekt.

```text
x-Achse: nach links, positiv
y-Achse: nach oben, positiv

roi_measurement_x = roi_x2 - measurement_x
roi_measurement_y = roi_y2 - measurement_y
```

Damit wird von einem festen Referenzpunkt aus zum Objekt gemessen, statt
absolute Bildkoordinaten zu verwenden. Genau diese Struktur - fester Bezug,
gemessener Abstand - braucht auch die spaetere Umrechnung auf reale
Bodenkoordinaten.

Im Overlay und in der Kartenansicht wird die Verbindung Ursprung zu Messpunkt
als Linie gezeichnet, damit der gemessene Vektor sichtbar ist.

![Overlay-Ansicht](bilder/stufe_overlay.png)

*Overlay: ROI-Rahmen, Achsenkreuz am Ursprung unten rechts, Bounding-Box mit
Flaechenangabe und die Messlinie zum Boot.*

---

## 6. Kartenansicht

Unter dem Videobild liegt eine getrennte Kartenansicht. Sie zeigt kein
Videobild, sondern nur den Verlauf der Messpunkte im ROI-Koordinatenbereich.

![Gesamter Bootspfad ueber alle 409 Frames](bilder/karte_gesamt.png)

*Kartenansicht nach einem kompletten Videodurchlauf. Gruen der erste
Messpunkt, rot der letzte, orange die Verbindung zum Ursprung.*

Zwei Entwurfsentscheidungen sind hier wichtig:

**Gleicher Massstab fuer x und y.** Die ROI ist mit 160 x 360 Pixeln sehr
schmal. Wuerde man sie auf die volle Kartenbreite strecken, wuerden wenige
Pixel Detektionsrauschen in x wie eine stark schwankende Fahrspur aussehen.
Der einheitliche Massstab zeigt stattdessen, dass das Boot nahezu gerade
faehrt.

**Glaettung nur in der Anzeige.** Die Linie wird ueber ein gleitendes Mittel
mit Fensterbreite 9 geglaettet. Die CSV bleibt roh. Die Auswertung arbeitet
damit auf echten Messwerten, waehrend die Anzeige ruhig bleibt.

Bei einem Neustart des Videos wird nur die sichtbare Linie zurueckgesetzt und
die `loop`-Nummer erhoeht. Sonst entstuende eine falsche Linie vom Videoende
zurueck zum Videoanfang.

---

## 7. Ergebnis

Ein vollstaendiger Durchlauf ueber alle 409 Frames:

| Kennzahl | Wert |
|---|---|
| ausgewertete Frames | 409 |
| Frames mit Detektion | 409 |
| **Trefferquote** | **100,0 %** |
| Kandidaten pro Frame (Median / Maximum) | 1 / 1 |
| Objektflaeche min / median / max | 213 / 235,5 / 256,5 px² |
| zurueckgelegter Weg in y | 278 zu 30 px, also 248 px |
| Streuung in x ueber den gesamten Weg | 89 ... 94 px, also 5 px |

Die drei aussagekraeftigsten Werte:

- **Kein Frame ohne Treffer.** Die Kette laeuft ueber das komplette Video
  durch, ohne Aussetzer.
- **Nie mehr als ein Kandidat.** ROI, Saettigungsfilter und Flaechenfilter
  arbeiten so trennscharf, dass gar keine Konkurrenzobjekte entstehen. Die
  Auswahl "groesste Flaeche" musste nie eine echte Entscheidung treffen.
- **5 Pixel Querstreuung auf 248 Pixel Fahrtstrecke**, das sind rund 2 %.
  Die Messung ist also nicht nur vorhanden, sondern auch stabil.

Die schwankende Flaeche von 213 bis 256 px² zeigt zugleich die Grenze: Wenn
das Boot durch Schatten faehrt, faellt ein Teil des Rumpfes unter die
Helligkeitsschwelle und die Kontur wird kleiner. Der Messpunkt an der
Unterkante wandert dadurch leicht.

### CSV-Format

Ein Datensatz je Frame mit Treffer:

```text
index, timestamp, loop, label,
origin, roi_axis_x, roi_axis_y, roi_origin_x, roi_origin_y, roi_w, roi_h,
bbox_x, bbox_y, bbox_w, bbox_h,
center_x, center_y,
measurement_x, measurement_y,
roi_measurement_x, roi_measurement_y,
area, view
```

Beispielzeile:

```text
409,...,0,boat,roi_bottom_right,left,up,460,360,160,360,365,297,13,27,371,310,371,324,89,36,249.0,overlay
```

Gelesen: Der Messpunkt liegt **89 Pixel links** und **36 Pixel oberhalb** vom
Ursprung unten rechts, die erkannte Flaeche betraegt 249 px².

`measurement_x/y` sind absolute Anzeigekoordinaten, `roi_measurement_x/y` die
Werte relativ zum Ursprung. Fuer die Auswertung sind die ROI-Werte die
richtige Grundlage, weil sie unabhaengig von der Fenstergroesse sind.

---

## 8. Manuelles Tracking als Rueckfallebene

Fuer Faelle, in denen die automatische Erkennung nicht greift, gibt es den
Knopf `Boot markieren`. Das Video pausiert, das Ziel wird mit der Maus
umrahmt, danach folgt ein `TemplateTracker` (`cv2.matchTemplate`) dem Objekt.

Der Tracker sucht nicht im ganzen Bild, sondern in einem Fenster um die letzte
bekannte Position. Faellt der Aehnlichkeitswert unter 0,12, meldet er den
Verlust, statt still auf ein falsches Objekt zu springen. Beim Videoende wird
das Tracking automatisch geloescht, damit in der naechsten Runde nicht Ufer
oder Bruecke weiterverfolgt werden.

---

## 9. Grenzen des aktuellen Stands

Ehrlich benannt, was noch **nicht** geleistet ist:

1. **Alle Werte sind Pixel, keine Meter.** Es gibt bisher keine Kalibrierung.
   Die Karte ist damit eine massstabslose Skizze der Bewegung.
2. **Die ROI ist von Hand auf dieses Video eingestellt.** Bei einer bewegten
   Kamera oder einem anderen Kanalverlauf muesste sie mitgefuehrt werden.
3. **Die Schwellwerte haengen an den Lichtverhaeltnissen.** `V >= 145` und
   `S <= 95` passen zu diesem sonnigen Video. Bei Bewoelkung, Daemmerung oder
   einem andersfarbigen Ziel muessten sie neu bestimmt werden.
4. **Das Verfahren setzt ein helles Objekt auf dunklem Grund voraus.** Es ist
   auf diesen Kontrast zugeschnitten und nicht allgemein gueltig.
5. **Die Kamera steht in diesem Video praktisch still.** Eigenbewegung der
   Drohne ist noch nicht herausgerechnet.

---

## 10. Naechster Schritt

Der fehlende Schritt zur echten Kartierung ist die Umrechnung

```text
Bildpunkt -> Bodenpunkt relativ zur Drohne -> GPS-Koordinate
```

Aus dem Videobild allein ist das nicht loesbar. Benoetigt werden zusaetzlich:

| Groesse | Zweck |
|---|---|
| Flughoehe ueber Grund | Massstab, also Meter pro Pixel |
| Kamerawinkel und Ausrichtung | Entzerrung der Schraegsicht |
| Drohnen-GPS und Kurs | Bezugspunkt und Nordrichtung |
| Kamerakalibrierung | Objektivverzeichnung herausrechnen |

Bei senkrechter Kamera genuegt zunaechst ein einfacher Massstab:

```text
Meter pro Pixel = (Flughoehe * Sensorbreite) / (Brennweite * Bildbreite in Pixeln)
```

Bei Schraegsicht ist eine Homographie noetig, die ueber vier bekannte
Bodenpunkte bestimmt wird.

Die Software ist auf diesen Schritt vorbereitet: Der Messpunkt liegt bereits
an der Unterkante des Objekts, das Koordinatensystem hat einen festen
Ursprung, und die CSV enthaelt je Frame den vollstaendigen Zustand. Es fehlt
im Kern eine Transformationsfunktion vor dem Schreiben der CSV sowie die
Telemetrie vom Jetson. Fuer die Telemetrie existiert unter
`jetson/telemetry_bridge` bereits ein Ansatz.

---

## 11. Reproduzieren

Anwendung starten:

```powershell
cd bodenstation\video_sandbox
.\start_video_sandbox.ps1
```

Danach in der Oberflaeche `Verbinden` druecken. Unter `Bildverarbeitung`
laesst sich zwischen den sieben Ansichten umschalten, mit `CSV speichern`
werden die Messpunkte exportiert.

Bilder und Kennzahlen dieses Dokuments neu erzeugen:

```powershell
cd bodenstation\doku
..\empfaenger\.venv\Scripts\python.exe make_doku_bilder.py
```

Das Skript laeuft ohne sichtbares Fenster, geht das Video einmal komplett
durch und schreibt `bilder/`, `messpunkte_doku.csv` und
`doku_kennzahlen.json` neu.

Parameter fuer eigene Versuche:

```powershell
$env:CLASSIC_ROI_LEFT="47"
$env:CLASSIC_ROI_RIGHT="72"
$env:CLASSIC_BRIGHT_MIN="145"
$env:CLASSIC_SATURATION_MAX="95"
$env:CLASSIC_MIN_AREA="40"
$env:CLASSIC_MAX_AREA="3000"
$env:MAP_SMOOTHING_WINDOW="9"
.\start_video_sandbox.ps1
```
