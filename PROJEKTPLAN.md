# Arbeitsplan bis zur Abgabe

Stand: 29.10.2026. Aktueller Schwerpunkt: klassische Bildverarbeitung,
Objektverfolgung und Pixelkartierung in der Sandbox sowie deren Anbindung
an den bestaetigten Jetson-Livestrom.

**Aktueller Nachweis:** Nach dem Wechsel von Safari zurueck zum integrierten
VS-Code-Browser im eigenen Fenster bestaetigt der Benutzer das funktionierende
Livebild. Safari hat im Gegenversuch trotz ankommender Videodaten kein
nutzbares Bild geliefert. Die genaue technische Safari-Ursache ist noch offen.
Die fruehere `hidden`-Drosselung bleibt getrennt zu beachten.

Die reale Bilduebergabe in die Analyse ist kurz belegt: 45 angenommen,
44 verarbeitet, ein Zwischenbild ersetzt, eine Raten-Momentaufnahme 20,2 Bilder/s.
Dazu bestehen synthetischer HTTP-/GUI-Durchlauf, 20-FPS-Test und Softwaretests.
Naechste Abnahmen: kontrollierter Dauerlauf, Erkennung eines geeigneten realen
Ziels und Pixelpfad, danach systematische Latenz-/Wiederanlaufmessung.
Startablauf: [Liveempfang](bodenstation/BROWSER_LIVE.md).
Fehlerverlauf und Abschluss: [Live-Diagnose](bodenstation/video_sandbox/LIVE_DIAGNOSE_2026-10-29.md).

## Ziel und Nachweis

Eine vorfuehrbare Anwendung soll ein Zielobjekt in einem gespeicherten Luftvideo
erkennen, zeitlich verfolgen und seine Position in einer getrennten Karte zeigen.
Parameter, Messwerte und Grenzen muessen nachvollziehbar dokumentiert sein.
Bildkoordinaten bleiben als Pixel gekennzeichnet. Bodenkoordinaten in Metern
werden erst mit vermessenen Referenzen und gepruefter Kalibrierung ausgegeben.
GPS ist ohne georeferenzierte Bezugspunkte kein zugesichertes Abgabeziel.

Die Abgabeanforderungen der Hochschule und der Termin sind noch nicht im
Repository hinterlegt. Dieser Plan legt deshalb Arbeitsschritte und
Abnahmekriterien fest, ohne einen unbekannten Zeitplan zu erfinden.

## 1. Bedienbare und pruefbare Grundlage — begonnen

- [x] Eigene Sandbox-Abhaengigkeiten und lokale virtuelle Umgebung.
- [x] Klassische Verarbeitung als Standard, YOLO optional.
- [x] Videoauswahl in der Oberflaeche.
- [x] ROI, Helligkeit, Saettigung und Flaechenfilter mit Vorschau einstellen.
- [x] Parameterprofile speichern/laden; ungueltige Parameter abweisen.
- [x] Videoquelle, Canvasgroesse, Parameter und Messabschnitt in CSV festhalten.
- [x] Synthetische Tests fuer ROI, Messgeometrie, Filter und Parameterwechsel.
- [ ] Optional: das historische Originalvideo wieder bereitstellen und den alten Lauf reproduzieren.
- [x] Zweites Video mit anderer Ziel- und Hintergrundfarbe auswerten.

Ergaenzung vom 20.10.2026: Zwei neue Internetvideos sind lokal verfuegbar und
vollstaendig ausgewertet; das fehlende historische Video blockiert die weitere
Arbeit nicht. Die Segelbootaufnahme liefert 240 Messpunkte bei 240 Frames und
bestand auch den GUI-Durchlauf. Eine zweite Aufnahme mit Wellen zeigt deutliche
Fehlzuordnungen und dient als Gegenprobe fuer die naechste Trackingstufe.
Details und reproduzierbare Aufrufe: [Realvideotest](bodenstation/video_sandbox/REALVIDEO_TEST.md).

Abnahme: Start auf dem Abgaberechner, Video auswaehlen, Erkennung einstellen,
Profil wieder laden und einen Durchlauf samt CSV erfolgreich vorfuehren.
Die Tests mit synthetischen Bildern ersetzen diesen Nachweis nicht.

## 2. Robuste Objektverfolgung — erste Ausbaustufe geprueft

- [x] Kandidaten zeitlich zuordnen statt immer die groesste Flaeche zu nehmen.
- [x] Bewegungsgrenzen und Objektverlust ausdruecklich behandeln.
- [x] Nach einer Unterbrechung keine erfundenen Messpunkte oder Verbindungslinien zeichnen.
- [x] Frameindex und Videozeit durch die Verarbeitung bis zum Export fuehren.
- [x] Unterbrechungen und konkurrierende helle Objekte gezielt testen.
- [x] HSV-Farbfenster fuer farbige Zielobjekte und gelblichen Rumpf ergaenzen.

Geprueft mit 19 automatischen Tests und zwei realen Videos. Das Segelboot
liefert nach zwei Bestaetigungsframes 238 Messpunkte. Mit angepasstem Farbprofil
wird das gelbliche Boot in 665 aufeinanderfolgenden Frames verfolgt und am
rechten Bildrand verloren, ohne den Pfad am Kielwasser fortzusetzen.
Offline- und GUI-Ergebnisse stimmen ueberein. Grenzen und Belege:
[Tracking-Test](bodenstation/video_sandbox/TRACKING_TEST.md).

Abnahme: Erkennungsstatus und Verluste sind sichtbar; ein Test mit Stoerobjekt
und Aussetzer fuehrt nicht unbemerkt zu einem falschen Objektpfad.

## 3. Kalibrierte Kartierung — implementiert, synthetisch geprueft

- [x] Feste Kamera und ebene Referenzflaeche als explizite Voraussetzung festhalten.
- [x] Mindestens vier geeignete Bildpunkte und zugehoerige bekannte Bodenkoordinaten
  verwenden; Transformation und Bezugssystem speichern.
- [x] Entartete Kalibrierungen abweisen, Kontrollpunkte getrennt zur Pruefung nutzen.
- [x] Pixel- und Bodenkoordinaten gemeinsam exportieren; Einheit sichtbar anzeigen.
- [ ] Messpunkt an realem Ziel fachlich passend zur Kameraperspektive pruefen. Die bisherige
  Boxunterkante ist eine Annahme, kein allgemeingueltiger Bodenkontaktpunkt.

Die Referenzpunkt-Eingabe im Standbild, Speicherung, Quellenbindung und lokale
Bodenkarte sind implementiert. Ein synthetischer Clip mit bekannter Perspektive
liefert 118 transformierte Messungen aus 120 Frames; der Pfadfehler betraegt
rund 0,01953 m RMS. Der echte Qt-Worker wurde mit derselben Demo geprueft.
Dies ist keine vermessene Genauigkeit am realen Drohnensystem.
Bedienung, Daten und Nachweis: [Kalibrierung](bodenstation/video_sandbox/KALIBRIERUNG.md).

- [ ] Reale Bodenreferenzen und unabhaengige Kontrollmessungen bereitstellen.
- [ ] Die geometrischen Voraussetzungen und Positionsfehler an realen Aufnahmen pruefen.

Abnahme: Fehler an unabhaengigen Kontrollpunkten in Metern berichten. Ohne
bekannte Abmessungen bleibt die Karte ausdruecklich eine Pixelkarte.
Kameraeigenbewegung braucht spaeter Stabilisierung oder eine zeitabhaengige
Transformation und ist durch eine feste Homographie nicht geloest.

## 4. Auswertung — Werkzeug und erste visuelle Referenzen implementiert

- [x] Kleinen festen Entwicklungs-Testsatz mit zwei realen Videos und synthetischer Geometrie festlegen.
- [x] Rohbild-Referenzeditor und Vergleich mit markierten Rumpfboxen implementieren.
- [x] 26 visuelle Codex-Stichproben speichern, davon zwei ausdruecklich nicht beurteilbar.
- [x] Sieben Varianten getrennt auswerten; Detektionsabdeckung, Fehlpositionen und Ausfaelle unterscheiden.
- [x] Rohwerte, Anzeige-Glaettung und synthetische metrische Ergebnisse auseinanderhalten.
- [x] Quellen, Parameter, Code und Ergebnisdateien durch Pruefsummen an die Auswertung binden.
- [ ] Referenzen durch eine menschliche und moeglichst unabhaengige Gegenpruefung absichern.
- [x] Ersten Transfercheck an einem zuvor unbenutzten dritten Video mit unveraenderten Profilen ausfuehren.
- [x] Eingefrorenen Quellstand mit Replay-Anleitung und Dateipruefsummen bereitstellen.
- [ ] Weitere unabhaengige Testvideos, Zielabwesenheit und reale vermessene Positionen auswerten.

Der ausgefuehrte Vergleich zeigt einen konkreten offenen Punkt: Der Farbfilter
findet den gelblichen Rumpfteil, dessen Boxunterkante weicht aber von der
Referenz des ganzen sichtbaren Rumpfs ab (rund 11,79 Pixel RMS in den vorhandenen
Wellenvideo-Stichproben mit Tracking-Messung). Die zuschaltbare lokale
Rumpfschaetzung senkt diesen RMS auf 5,79 Pixel bei unveraenderten Referenzen.
Sie liefert 7 Treffer, eine Fehlposition und einen Erfassungsausfall in 9 sichtbaren
Stichproben. Die vollstaendigen 829 Frames wurden auch im Qt-Worker verarbeitet.
Eine vollstaendige Rumpfsilhouette oder ein physikalischer Bodenkontaktpunkt ist
damit nicht nachgewiesen. Ein dritter Clip ist inzwischen ohne Profilanpassung
geprueft: 11 von 12 Referenztreffern mit Tracking; der Farbfilter erreicht dort
4,22 Pixel RMS, die Rumpfschaetzung 5,18 Pixel. Die Erweiterung ist also nicht
allgemein genauer. Der [Transfercheck](bodenstation/video_sandbox/TRANSFER_TEST.md)
haelt Protokoll, Grenzen und Replay-Quellstand fest. Als Naechstes folgen
Zielabwesenheit, aehnliche Stoerobjekte und eine menschliche Referenzkontrolle.
Der Zuordnungsradius wird nicht nachtraeglich zur Verbesserung der Kennzahl vergroessert.
Nachweise und Reproduktion: [Auswertung](bodenstation/video_sandbox/AUSWERTUNG.md).

Abnahme: Wiederholbarer Auswertungslauf mit Eingabevideo, Profil, Mess-CSV und
Referenzdaten. Ein Kandidat in jedem Frame beweist allein keine korrekte Erkennung.

## 5. Abgabepaket

- Architektur, Verfahren und Parameter begruenden.
- Ergebnisse und bekannte Grenzen mit Belegen darstellen.
- Installation und Demoablauf auf dem Zielrechner pruefen.
- Testmaterial mit Quelle und Nutzungsrechten bereitstellen.
- Quellcode, Profile, Kalibrierung, Messdaten und Bericht passend zu den
  Hochschulvorgaben verpacken.

Abnahme: Eine andere Person kann die Demo anhand der Anleitung reproduzieren.

## Aktuell geprueft / noch offen

Am 20.10.2026 auf diesem Mac: 65 automatische Tests bestanden. Alle drei
Internetvideos wurden vollstaendig offline und mit dem Qt-Video-Worker
verarbeitet. Framezahlen, Messpunktzahlen und Tracking-Zustaende stimmen
zwischen beiden Ausfuehrungswegen ueberein. Die annotierten Ausgabevideos
wurden vollstaendig dekodiert; Oberflaeche, Einstelldialog und Kontrollboegen
wurden als Bilder geprueft. Die Rohdetektion und die bestaetigten Messpunkte
werden getrennt ausgewiesen.

Umgebung: Python 3.9.6, PySide6 6.10.3, NumPy 2.0.2, OpenCV 4.12.0.88.
Tests sind fuer GitHub CI konfiguriert; ein entfernter CI-Lauf wurde hier nicht
ausgefuehrt. Zusaetzlich ist die Bodenumrechnung samt GUI mit einer bekannten
synthetischen Geometrie geprueft. Offen bleiben der Windows-Start, unabhaengige
reale Referenzpositionen, ein nachgewiesener Objekt-/Bodenkontaktpunkt,
reale metrische Kalibrierung, weitere Testvideos und GPS. Referenzeditor und
der feste Sieben-Varianten-Vergleich sind ausgefuehrt und als Ergebnisdateien dokumentiert.
Das fehlende historische
Originalvideo ist durch die drei dokumentierten neuen Eingaben kein Blocker.
