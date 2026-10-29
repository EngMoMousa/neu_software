# Referenzmarkierung und reproduzierbare Auswertung

Stand: 20.10.2026. Die Sandbox hat jetzt einen Referenzeditor und einen festen
Vergleich von sieben Verarbeitungsvarianten. Der Vergleich prueft vorhandene
Messpunkte gegen visuell markierte Rumpfreferenzen. Eine hohe Detektionsabdeckung
allein wird nicht als Erkennungs- oder Positionsgenauigkeit ausgegeben.

## Referenzen in der Oberflaeche setzen

1. Ein Video auswaehlen und rechts gegebenenfalls nach unten scrollen.
2. `Videoreferenzen markieren` oeffnen. Eine laufende Wiedergabe pausiert waehrend
   des Dialogs; die Referenzmarkierung verwendet einen eigenen Videozugriff.
3. Quellframe direkt waehlen oder zwischen vorgeschlagenen Stichproben wechseln.
4. Mit dem Mausrad am Ziel zoomen. Den sichtbaren Rumpf ohne Mast und Kielwasser
   mit der Maus umrahmen. Die untere Boxmitte ist der Referenzpunkt.
5. Bei fehlendem Ziel `Ziel nicht sichtbar` waehlen. Ist der volle Rumpfanker
   wegen Verdeckung, Unschaerfe oder Bildbeschnitt nicht erkennbar,
   `Nicht beurteilbar` verwenden. Diese Kategorie wird ausdruecklich ausgeschlossen.
6. Die Herkunft der Markierungen angeben und die Referenzen als JSON speichern.

Der Editor zeigt Rohbilder und vorhandene manuelle Markierungen, keine
Detektionsvorschlaege. Nicht markierte Zwischenframes bleiben ohne Referenz;
es wird nichts interpoliert. Ungespeicherte Aenderungen werden beim Schliessen
oder Laden einer anderen Datei abgefragt. Die JSON-Datei enthaelt Video-SHA-256,
Canvasgroesse, Quellframe, Sichtbarkeit, Rumpfbox und Herkunft.

Ein [geprueftes Bildschirmabbild](test_results/reference_evaluation/reference_editor.png)
zeigt den Editor mit Zoom und einer Rumpfreferenz im Wellenvideo.

## Auswertung ausfuehren

Aus dem Projektordner:

```bash
cd bodenstation/video_sandbox
bash run_evaluation.sh --refresh
```

Dies berechnet nacheinander:

- Segelboot mit Detektion ohne zeitliche Zuordnung.
- Segelboot mit zeitlicher Zuordnung.
- Wellenvideo mit dem urspruenglichen Weissfilter ohne Zuordnung.
- Wellenvideo mit angepasstem Farbfilter ohne Zuordnung.
- Wellenvideo mit Farbfilter und Zuordnung.
- Wellenvideo mit lokaler Rumpfschaetzung ohne Zuordnung.
- Wellenvideo mit lokaler Rumpfschaetzung und Zuordnung.
- Zusaetzlich den bekannten synthetischen Kalibrierungslauf als Geometriepruefung.

Die getrennten Varianten vermeiden es, eine Verbesserung des Farbfilters
pauschal dem Tracking zuzuschreiben. Jeder Lauf hat einen eigenen Ergebnisordner.

Ohne `--refresh` werden die vorhandenen Laeufe erneut ausgewertet, aber nur,
wenn Video, Profil, Implementierung und die Ergebnisdateien zu ihren Pruefsummen
passen. Ein veralteter oder nachtraeglich geaenderter Lauf wird abgewiesen.
Unvollstaendige Frameprotokolle, doppelte Quellframes, falsche Videozeiten und
Widersprueche zwischen Mess-CSV und Frameprotokoll werden nicht still bereinigt.

Der Zuordnungsradius ist mit `--tolerance-px` einstellbar. Der erste Vergleich
verwendet 8 Pixel im 640 x 360 Canvas, festgelegt vor der Auswertung. Dies ist
ein Beispielkriterium fuer den Softwarevergleich, kein abgestimmtes
Abnahmekriterium der Hochschule und keine physische Genauigkeit.

Fuer eine eigene Gegenpruefung koennen die Referenzdateien in einen separaten
Ordner gespeichert werden, unter den Namen `mixkit_50185.json` und
`mixkit_1911.json`. Der Aufruf lautet dann:

```bash
bash run_evaluation.sh --annotations-dir /pfad/zu/meinen_referenzen
```

Dadurch bleiben die mitgelieferten Entwicklungsreferenzen unveraendert.
Der feste Auswertungssatz verwendet derzeit diese beiden Quellvideos;
der Editor selbst kann weitere Videodateien markieren.

## Kennzahlen und erste Ergebnisse

`matched`: sichtbares Ziel, Messung innerhalb des Zuordnungsradius.
`mislocalized`: sichtbares Ziel, Messung ausserhalb dieses Radius.
`missed`: sichtbares Ziel ohne Messung. `false_positive`: eine Messung, obwohl
das Ziel laut Referenz nicht sichtbar ist. `correct_absence`: keine Messung
bei nicht sichtbarem Ziel. `excluded`: ausdruecklich nicht beurteilbar.

Eine Fehlposition zaehlt in der ortsbezogenen Praezision als FP und im Recall
als FN. RMS und mittlerer Fehler beziehen sich auf alle sichtbaren Stichproben
mit Messung, einschliesslich falscher Positionen. Fehlende Messungen haben
keinen erfundenen Fehlerwert. Bei fehlendem Nenner bleibt eine Kennzahl leer.
Auch ein referenzierter Bestaetigungsframe ohne Messung zaehlt als `missed`.

Die mitgelieferten 26 Stichproben wurden von Codex durch Sichtung von Rohbildern
mit Pixelraster gesetzt. Die Rumpfgrenzen sind nur naeherungsweise bestimmt;
die angegebene Schaetzunsicherheit betraegt 3 Pixel. Zwei randbeschnittene Ziele
sind nicht beurteilbar. Das ist kein unabhaengiger menschlicher oder vermessener
Referenzdatensatz und keine dichte Annotation aller Frames.

Der vollstaendige [generierte Bericht](test_results/reference_evaluation/REPORT.md)
enthaelt alle sieben Varianten. Wesentliche Befunde:

- Beim Segelboot liegen alle 12 Detektions-Stichproben innerhalb von 8 Pixeln.
  Der Tracker liefert an 11 dieser Stellen eine zugeordnete Messung; die erste
  Stichprobe faellt in seine Bestaetigungsphase. Der RMS der vorhandenen
  Tracking-Messungen liegt bei 5,03 Pixeln.
- Im Wellenvideo erzeugt der alte Weissfilter in 2 von 3 geprueften
  Abwesenheitsbildern eine falsche Messung. Mit angepasstem Farbfilter gibt es
  in diesen drei Bildern keine Messung, mit und ohne Tracker.
- Fuer den vollstaendigen sichtbaren Rumpf ist der Farbkontur-Messpunkt jedoch
  systematisch versetzt: Beim Farbfilter mit Tracker liegen nur 2 der 9 sichtbaren
  Referenz-Stichproben innerhalb des Radius; 6 sind verfehlt, eine liegt in der
  Erfassungsphase. Der RMS der vorhandenen Messungen betraegt 11,79 Pixel.

Der Farbfilter verfolgt einen gelblichen Rumpfteil. Dessen Boxunterkante ist
nicht automatisch die untere Mitte des gesamten Rumpfs und erst recht kein
nachgewiesener Bodenkontaktpunkt. Die bisherige Kartierungsannahme bleibt
deshalb fuer reale Objektpositionen offen.

Die jetzt ergaenzte lokale Rumpfschaetzung reduziert den Tracking-RMS in denselben
Stichproben von 11,79 auf **5,79 Pixel**. Mit Tracker sind 7 von 9 sichtbaren
Referenzen innerhalb von 8 Pixeln, eine ist verfehlt und die erste liegt weiterhin
in der Erfassungsphase. Ohne Tracker sind es 8 von 9; in den drei geprueften
Abwesenheitsbildern entstehen keine Messungen. Referenzdateien und Radius wurden
fuer diesen Vergleich nicht geaendert. Frame 225 bleibt mit 11,18 Pixeln ausserhalb.
Ein [Bildvergleich aus Rohbild und exportierten Messwerten](test_results/reference_evaluation/hull_comparison.png)
zeigt Frame 376 vor und nach der Erweiterung.

Das Verfahren verwendet ein lokales Lab-Hintergrundmodell um den Farbkandidaten,
morphologische Oeffnung und eine mit dem Kandidaten verbundene Komponente.
Auslaeufer bis an den Suchrand werden auf der jeweiligen Seite auf die Farbbox
begrenzt. Das begrenzt haeufig Kielwasser, kann aber auch Rumpfteile abschneiden.
`boundary_limited` kennzeichnet diesen Eingriff; es wird keine vollstaendige
Silhouette zugesichert. Die Tracker-Zuordnung erfolgt vor der Verfeinerung
unveraendert anhand der Farbkontur. Anzeige und Karte verwenden den geschaetzten
Messpunkt. Ein nachgewiesener Bodenkontaktpunkt folgt daraus nicht.
Im vollstaendigen Tracking-Lauf sind 663 der 665 Messungen `boundary_limited`,
eine ist `local_estimate` und eine faellt wegen zu wenig Kontext auf den
Farb-Messpunkt zurueck. Die Begrenzung ist somit der Regelfall dieses Clips.

Standardmaessig ist die Erweiterung aus. Im Einstelldialog lautet der Parameter
`Rumpf lokal schaetzen (Versuch: 0/1)`. Fuer den reproduzierbaren GUI-Lauf:

```bash
bash run_demo.sh --clip 1911 --profile profiles/mixkit_1911_hull.json --gui
```

In der Mess-CSV bleiben `bbox_*` und `area` die Werte der Farbkontur.
Beide Exporte speichern mit `seed_measurement_x/y` deren urspruenglichen Messpunkt,
`measurement_bbox_*` die neue Messbox und `refinement_status` den Verfahrensstatus.
`measurement_x/y` sind die tatsaechlich in die Karte uebernommenen Werte.
Bei `no_connected_foreground` oder `insufficient_context` bleibt der Farb-Messpunkt
erhalten und der Rueckfall ist gekennzeichnet. Fehlende Tracker-Messungen werden
durch die Erweiterung nicht aufgefuellt.

Ein [erster Transfercheck](TRANSFER_TEST.md) an einem zuvor unbenutzten dritten
Clip ist jetzt ausgefuehrt. Die Profile blieben unveraendert. Dort ist die
Rumpfschaetzung mit Tracking weniger genau (5,18 statt 4,22 Pixel RMS).
Die Verbesserung im Wellenvideo ist damit kein allgemeiner Vorteil.
Als Naechstes folgen Zielabwesenheit und aehnliche Stoerobjekte. Fachliche
Messpunktdefinition und menschliche Referenzkontrolle bleiben offen.

Die Profile wurden an denselben Videos entwickelt. Die angegebenen Werte
beschreiben ausschliesslich diese wenigen Stichproben. Zusaetzliche unabhaengige
Videos und eine menschliche Gegenpruefung sind fuer allgemeinere Aussagen noetig.

## Ergebnisdateien und Pruefung

Unter `test_results/reference_evaluation/` liegen:

- [Bericht](test_results/reference_evaluation/REPORT.md) und
  [maschinenlesbare Zusammenfassung](test_results/reference_evaluation/summary.json).
- Einzelvergleiche als `<variante>_comparisons.csv`, mit Referenzpunkt,
  Messpunkt, Fehler und Klassifikation je Stichprobe.
- Kontrollbilder unter `images/<variante>/`: Cyan zeigt die manuelle Referenz,
  Orange den Messpunkt. Es gibt je Frame eine PNG-Datei und einen Kontaktbogen.
- Vollstaendige Verarbeitungslaeufe unter `runs/<variante>/`, einschliesslich
  Videos, Rohmessungen, Frameprotokollen und Laufmetadaten.
- Protokolle der neuen Berechnungen als `<variante>.log`.
- [Zusaetzlicher Pruefnachweis](test_results/reference_evaluation/hull_validation.json):
  Alle 829 Frame-Zuordnungen und Farb-Messpunkte bleiben mit und ohne
  Rumpfschaetzung identisch. GUI und Offline-Lauf stimmen bei Messpunktzahl und
  Tracking-Zustaenden ueberein. Alle sieben Ausgabevideos wurden bis zum Ende
  dekodiert (zusammen 4625 Frames).

Die Zusammenfassung speichert Pruefsummen von Quellen, Profilen, Referenzen,
Implementierung und Ergebnisdateien. So laesst sich nachvollziehen, was
tatsaechlich verglichen wurde. Die synthetische Kalibrierung ist getrennt
ausgewiesen und wird nicht als metrische Genauigkeit der Internetvideos dargestellt.

65 automatische Tests pruefen die bestehende Verarbeitung und unter anderem
die neue Referenz-Geometrie, Framewahl, Zoom, Speichern/Laden, Schutz
ungespeicherter Arbeit, Kennzahlen, Datenwidersprueche und veraltete Ergebnisse.
Hinzu kommen Rumpferweiterung, Kielwasserbegrenzung in beiden Richtungen,
ROI-Grenzen, explizite Rueckfaelle, unveraenderte Zuordnung und neue Exportfelder.
Der Referenzeditor wurde zusaetzlich als Bild kontrolliert und die gesamte
Auswertung mit allen Varianten selbst ausgefuehrt.
