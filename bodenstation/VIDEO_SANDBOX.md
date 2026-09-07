# Video-Sandbox ohne GStreamer

Diese Sandbox ist fuer Windows gedacht, wenn der echte Empfaenger wegen fehlendem `gi`/PyGObject nicht startet.

Der Fehler

```text
PyGObject/GStreamer Python-Bindings fehlen: Modul 'gi' wurde nicht gefunden.
```

bedeutet: Die WebRTC/GStreamer-Pipeline kann auf diesem Windows-System noch nicht laufen. Damit trotzdem weiter an der Anwendung, YOLO-Erkennung und Videodarstellung gearbeitet werden kann, liest diese Sandbox eine fertige Drohnen-Videodatei mit OpenCV und zeigt sie in derselben Qt-UI an.

Die ausgearbeitete Dokumentation des Teilthemas Kartierung - Verarbeitungskette,
Koordinatensystem, Messwerte und Grenzen - steht in [doku/KARTIERUNG.md](doku/KARTIERUNG.md).

## Start

PowerShell:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\video_sandbox
.\start_video_sandbox.ps1
```

Danach in der GUI auf `Verbinden` klicken.

## Beenden

Die App kann ueber das Fenster-X beendet werden. `Ctrl+C` im PowerShell-Terminal wird ebenfalls abgefangen und beendet die Qt-App sauber. Dabei werden Worker-Thread und laufende Aufnahme geschlossen.

Falls der Terminal-Fokus nicht aktiv ist, zuerst ins PowerShell-Fenster klicken und dann `Ctrl+C` druecken.

Das Skript nutzt automatisch dieses vorbereitete Video, wenn es vorhanden ist:

```text
video_sandbox/prepared_174759-852025163.mp4
```

Ein anderes Video kann weiterhin bewusst gesetzt werden:

```powershell
$env:VIDEO_FILE="C:\Pfad\zum\drohnenvideo.mp4"
.\start_video_sandbox.ps1
```

Hochformat-Videos wie `1080x1920` werden proportional in die Anzeige eingepasst. Dadurch entstehen schwarze Raender, aber Autos und andere Objekte werden nicht breitgezogen.

Die Sandbox nutzt eine eigene GUI:

```text
links:  Videofenster
rechts: Steuerung, Logs, Log-Aktionen
```

Alle Bedienbuttons stehen rechts sichtbar unter `Steuerung`: `Verbinden`, `Pause`, `Aufnehmen`, `Stop`, `Boot markieren`, `Tracking loeschen`.

## Aktueller Stand mit diesem Bootvideo

Wir arbeiten aktuell bewusst mit dem vertikalen Bootvideo. Das Boot ist dabei ein Proxy fuer das spaetere Zielobjekt im echten Drohnenprojekt. Es ist also nicht wichtig, dass es fachlich ein Boot ist. Wichtig ist, dass ein Objekt im Luftbild erkannt, markiert, verfolgt und spaeter in eine Karten-/Bodenposition umgerechnet werden kann.

Im Startskript ist fuer diesen Stand standardmaessig gesetzt:

```powershell
$env:DISABLE_YOLO="1"
$env:CLASSIC_MODE="1"
$env:CLASSIC_VIEW="overlay"
```

YOLO bleibt im Code erhalten, wird aber nicht mehr als Haupttest benutzt. Der Grund: Das COCO-YOLO-Modell erkennt dieses Boot aus der Draufsicht unzuverlaessig und liefert falsche Klassen wie `clock` oder `parking meter`.

## Klassische Bildverarbeitung

Die Sandbox enthaelt jetzt eine klassische OpenCV-Pipeline fuer das Bootvideo:

```text
ROI im Kanal -> Graubild -> Gauss-Filter -> Helligkeits/HSV-Maske -> Morphologie -> Konturen -> Messpunkt
```

Die ROI ist auf den Kanalbereich rechts im Hochformatbild eingestellt. Dadurch werden Strasse, Bruecken und schwarze Raender nicht als Zielobjekt bevorzugt.

In der GUI kann unter `Bildverarbeitung` zwischen diesen Ansichten gewechselt werden:

```text
Overlay
Grau
Gauss
Maske
Morphologie
Kanten
Konturen
```

`Overlay` zeigt das normale Video mit ROI, Konturbox und Messpunkt. Der Messpunkt ist aktuell der untere Mittelpunkt der erkannten Kontur. Dieser Punkt ist spaeter der richtige Anschluss fuer Kartierung, also die Umrechnung von Bildkoordinaten in Boden-/Kartenkoordinaten.

Unter dem Livebild gibt es eine eigene `Kartenansicht`. Sie zeigt nicht das Videobild, sondern nur den Messpunktpfad im ROI-Koordinatenbereich. Der gruene Punkt ist der Startpunkt des aktuellen Loops, der rote Punkt ist der aktuelle Messpunkt.

Der Ursprung `(0,0)` liegt aktuell fest unten rechts in der ROI. Die positive X-Richtung zeigt nach links, die positive Y-Richtung zeigt nach oben. Damit wird vom festen Referenzpunkt aus zum gefundenen Objekt gemessen.

Im Overlay und in der Kartenansicht wird eine Linie vom Ursprung `(0,0)` zum aktuellen Boot-Messpunkt gezeichnet.

Unter `Kartierung` gibt es zusaetzlich den Haken `Linie im Video`. Dieser Haken ist standardmaessig aus. Wenn er aktiviert wird, zeichnet die GUI den Messpunktverlauf direkt ins Videobild. Fuer normale Tests ist die separate Kartenansicht sauberer.

Die Kartenansicht nutzt fuer X und Y denselben Massstab. Das ist wichtig, weil die ROI im Video sehr schmal ist. Wenn die ROI horizontal auf die ganze Kartenbreite gestreckt wuerde, wuerden wenige Pixel Detektionsrauschen in `measurement_x` wie eine stark krumme Linie aussehen.

Die Anzeige wird leicht geglaettet. Die CSV bleibt trotzdem roh, damit die Messpunkte spaeter nachvollziehbar ausgewertet werden koennen. Die Glaettung kann angepasst werden:

```powershell
$env:MAP_SMOOTHING_WINDOW="9"
.\start_video_sandbox.ps1
```

Bei jedem Video-Neustart wird nur die sichtbare Linie/Karte neu gestartet, damit keine falsche Linie vom Videoende zum Videoanfang entsteht. Die gespeicherten Messpunkte bleiben erhalten und bekommen eine neue `loop`-Nummer.

Mit `CSV speichern` werden die Messpunkte exportiert. Die Datei enthaelt unter anderem:

```text
index,timestamp,loop,label,origin,roi_axis_x,roi_axis_y,roi_origin_x,roi_origin_y,roi_w,roi_h,bbox_x,bbox_y,bbox_w,bbox_h,center_x,center_y,measurement_x,measurement_y,roi_measurement_x,roi_measurement_y,area,view
```

`measurement_x` und `measurement_y` sind absolute Bildkoordinaten im angezeigten Canvas. `roi_measurement_x` und `roi_measurement_y` sind Koordinaten relativ zum ROI-Ursprung `(0,0)` unten rechts. Fuer die aktuelle Sandbox sind diese ROI-Koordinaten die bessere Arbeitsgrundlage.

Beispiel:

```text
origin=roi_bottom_right
roi_axis_x=left
roi_axis_y=up
roi_measurement_x=94
roi_measurement_y=278
```

Bedeutung: Der erkannte Punkt liegt 94 Pixel links und 278 Pixel oberhalb vom festen Ursprung unten rechts.

Diese CSV ist die Grundlage fuer die naechste Projektstufe. Aktuell sind alle Werte noch Pixelkoordinaten. Spaeter werden diese Punkte ueber eine Kalibrierung/Homographie in Boden- oder Kartenkoordinaten umgerechnet.

Fuer GPS bedeutet das spaeter:

```text
Bildpunkt -> Bodenpunkt relativ zur Drohne/Referenz -> GPS-Koordinate
```

Dafuer reicht das Videobild allein nicht. Benoetigt werden mindestens Drohnen-GPS, Hoehe, Kamerawinkel/Ausrichtung und eine Kalibrierung oder Homographie.

Mit `Punkte loeschen` werden die gesammelten Messpunkte und die sichtbare Trajektorie zurueckgesetzt.

Wichtige Parameter koennen per PowerShell angepasst werden:

```powershell
$env:CLASSIC_ROI_LEFT="47"
$env:CLASSIC_ROI_RIGHT="72"
$env:CLASSIC_BRIGHT_MIN="145"
$env:CLASSIC_SATURATION_MAX="95"
$env:CLASSIC_MIN_AREA="40"
$env:CLASSIC_MAX_AREA="3000"
.\start_video_sandbox.ps1
```

## YOLO-Modell

YOLO ist im aktuellen Bootvideo-Stand standardmaessig deaktiviert. Fuer spaetere Tests kann es wieder aktiviert werden:

```powershell
$env:DISABLE_YOLO="0"
.\start_video_sandbox.ps1
```

Fuer allgemeine YOLO-Testvideos nutzt `start_video_sandbox.ps1` dann automatisch:

```text
models/yolov8n.pt
```

Dieses COCO-Demomodell erkennt unter anderem `person`, `car`, `truck`, `bus`, `boat`, `bicycle`, `dog`, `chair`, `bottle`.

Ohne gesetztes `YOLO_MODEL` und ohne vorhandenes `models/yolov8n.pt` sucht die Python-Datei als Fallback nach dem Projektmodell:

```text
empfaenger/runs/detect/train/weights/best.pt
```

Wenn kein Modell gefunden wird, laeuft das Video ohne Erkennung.

Das uebernommene Projektmodell aus dem alten Projekt erkennt nur diese Klasse:

```text
Eimer
```

Ein normales Pixabay-Drohnenvideo mit Landschaft, Haeusern, Booten oder Wasser zeigt deshalb wahrscheinlich keine Boxen. Das ist kein Fehler der Anzeige, sondern eine Frage des Trainingsmodells. Fuer einen sichtbaren Test braucht das Video einen gut sichtbaren Eimer oder ein anderes Modell, das die Objekte im Video kennt.

Ein anderes Modell kann so gesetzt werden:

```powershell
$env:YOLO_MODEL="C:\Pfad\zu\best.pt"
.\start_video_sandbox.ps1
```

Konfidenz anpassen:

```powershell
$env:YOLO_CONF="0.35"
.\start_video_sandbox.ps1
```

Wenn das Video nicht fluessig laeuft, liegt das meistens an YOLO auf der CPU. Dann YOLO seltener ausfuehren:

```powershell
$env:YOLO_EVERY_N_FRAMES="10"
$env:YOLO_IMGSZ="512"
.\start_video_sandbox.ps1
```

Bei grossen Hochformatvideos kann zusaetzlich jedes zweite Videoframe uebersprungen werden:

```powershell
$env:FRAME_SKIP="2"
.\start_video_sandbox.ps1
```

Wenn erkannte Boxen zu kurz sichtbar sind, kann die Haltezeit erhoeht werden:

```powershell
$env:DETECTION_HOLD_SECONDS="2.0"
.\start_video_sandbox.ps1
```

Die rechte Log-Leiste kann Logs markieren und kopieren. Ohne Auswahl kopiert `Kopieren` alle Logs. `Speichern` schreibt die aktuellen Logs als Textdatei.

Fuer ein gezieltes Boot-Video sollte die Erkennung auf Boote begrenzt werden:

```powershell
$env:YOLO_CLASSES="boat"
$env:YOLO_CONF="0.20"
$env:YOLO_EVERY_N_FRAMES="3"
$env:DETECTION_HOLD_SECONDS="0.5"
.\start_video_sandbox.ps1
```

Wenn das allgemeine COCO-Modell das Boot aus der Draufsicht nicht sicher erkennt, kann in der rechten Bedienleiste `Boot markieren` gedrueckt werden. Die Sandbox pausiert dann automatisch. Danach mit der Maus ein Rechteck ueber das Boot ziehen. Nach der Auswahl laeuft das Video weiter, der manuelle OpenCV-Tracker folgt dem Boot und schreibt `Tracking aktiv: boat` in die Logs.

Das manuelle Tracking wird beim Videoende automatisch geloescht, bevor das Video wieder von vorne startet. Dadurch wird in der naechsten Runde nicht versehentlich Boden, Bruecke oder Ufer als Boot weitergetrackt. Mit `Tracking loeschen` kann das Tracking jederzeit manuell beendet werden.

Falls das manuelle Tracking auf einem schwachen Rechner noch zu langsam ist:

```powershell
$env:MANUAL_TRACK_EVERY_N_FRAMES="3"
.\start_video_sandbox.ps1
```

Wenn schon das Video ohne YOLO ruckelt, sollte eine kleinere Arbeitskopie erstellt werden:

```powershell
python .\prepare_video.py --input "C:\Pfad\zum\video.mp4" --max-height 720 --target-fps 30
$env:VIDEO_FILE="C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\video_sandbox\prepared_NAME_DER_DATEI.mp4"
.\start_video_sandbox.ps1
```

Nur Video ohne Erkennung testen:

```powershell
$env:DISABLE_YOLO="1"
.\start_video_sandbox.ps1
```

## Warum diese Sandbox

Aktuell gibt es drei Entwicklungsstufen:

1. `video_sandbox`: lokale Arbeit mit fertigem Video, ohne GStreamer/WebRTC.
2. `sandbox/dummy_webrtc_sender.py`: WebRTC-Test mit GStreamer, sobald `gi` verfuegbar ist.
3. Echter Jetson-Sender: spaeter mit Kamera und LTE/Tailscale.

So kann jetzt an UI, YOLO, Recording und Bildverarbeitung gearbeitet werden, ohne auf den Jetson zu warten.

## Spaeterer Wechsel

Wenn GStreamer/PyGObject oder der Jetson verfuegbar ist, wird diese Sandbox nicht ersetzt, sondern nur nicht mehr benutzt. Der echte Ablauf bleibt:

```text
Signaling-Server -> Empfaenger -> Jetson-Sender
```
