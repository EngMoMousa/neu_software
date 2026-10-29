# Kalibrierte Bodenkarte

Stand: 20.10.2026. Die Sandbox kann Bildpunkte ueber eine Homographie in
Koordinaten einer lokalen Bodenebene umrechnen. Referenzen, Kontrollpunkte,
Videoquelle und Bildgroesse werden zusammen gespeichert. Ohne Kalibrierung
bleibt die bisherige Pixelkarte aktiv.

Die spaetere [Referenzauswertung](AUSWERTUNG.md) hat einen Versatz zwischen dem
Messpunkt einer Farbkontur und der Referenz des ganzen sichtbaren Rumpfs gezeigt.
Eine geometrisch gueltige Transformation behebt diesen Unterschied nicht.
Vor einer realen Positionsaussage muessen deshalb auch Messpunktdefinition und
Objekt-/Bodenkontakt fachlich geprueft werden.

## Was die Kalibrierung voraussetzt

Die Kamera muss waehrend des ausgewerteten Videos relativ zur Referenzebene
unveraendert bleiben. Referenzpunkte, Kontrollpunkte und der gemessene
Objektpunkt muessen auf derselben Ebene liegen. Eine feste Homographie
kompensiert keine Kamerabewegung und keine unbekannte Objektivverzeichnung.
Bei deutlich verzerrenden Objektiven muessen Eingabebilder und Referenzen
zunaechst konsistent entzerrt werden; diese Stufe ist noch nicht implementiert.

Die Bodenkoordinaten stammen aus bekannten bzw. vermessenen Referenzen,
nicht aus einer Schaetzung anhand eines beliebigen Luftvideos. Das eingegebene
X/Y-System legt Ursprung und Achsen der lokalen Karte fest. Es gibt keine
automatische Nordausrichtung oder GPS-Umrechnung.

## Bedienung

1. Ein Video auswaehlen und starten; am gewuenschten Referenzframe pausieren.
2. Unter `Kartierung` den Button `Bodenebene kalibrieren` oeffnen. Die rechte
   Steuerung laesst sich scrollen. Eine laufende Wiedergabe wird fuer den Dialog
   pausiert und danach bei Bedarf fortgesetzt.
3. Eine Tabellenzeile waehlen, den entsprechenden Punkt im Standbild anklicken
   und die bekannten Boden-X/Y-Koordinaten in Metern eingeben.
4. Mindestens vier ueber die Referenzflaeche verteilte Referenzpunkte erfassen.
5. Mindestens einen **separaten Kontrollpunkt** angeben, der nicht zur Berechnung
   der Homographie verwendet wird. Mehrere gut verteilte Kontrollen sind
   aussagekraeftiger als allein der Mittelpunkt einer symmetrischen Anordnung.
6. Die Voraussetzung einer festen Kamera und Ebene bestaetigen und die
   zulaessige Referenz-/Kontrollabweichung passend zur Aufgabe festlegen.
7. Die angezeigte Abweichung pruefen, die Kalibrierung speichern und uebernehmen.

Die vorgegebenen Bildpositionen im leeren Formular sind nur Platzhalter.
Bodenkoordinaten werden nicht automatisch erfunden; das leere Formular kann
deshalb nicht als gueltige Kalibrierung uebernommen werden.

Fuer bereits gespeicherte Profile gibt es `Kalibrierung laden`.
`Pixelkarte verwenden` deaktiviert die Transformation. Aenderungen beginnen
jeweils einen neuen Messabschnitt. Bereits gespeicherte Messpunkte werden
nicht nachtraeglich umgerechnet.

Ein gespeichertes Profil laesst sich auch beim Start verwenden:

```bash
bash start_video_sandbox.sh --video-file /pfad/video.mp4 --calibration /pfad/kalibrierung.json
```

## Pruefungen und Geltungsbereich

Die Berechnung verwendet mindestens vier Referenzpaare. Weitere Referenzen
werden gemeinsam angepasst; Kontrollpunkte bleiben davon getrennt. Beim Laden
wird die Transformation aus den Punkten neu berechnet. Eine gespeicherte Matrix
wird nicht ungeprueft uebernommen.

Abgewiesen werden unter anderem doppelte oder kollineare Referenzen,
mehrdeutige/singulaere Anordnungen, nichtendliche Werte, ein Projektionshorizont
innerhalb der Referenzflaeche, unzulaessige Kontrollfehler und fehlende Kontrollen.
Die Videoquelle wird per SHA-256 und der Canvas durch seine genaue Pixelgroesse
gebunden. Die Kamera-Fixierung ist eine explizite Annahme des Profils; sie wird
noch nicht automatisch anhand des Videos nachgewiesen.

Umrechnung erfolgt nur innerhalb der konvexen Huelle der Bildreferenzen.
Ausserhalb bleiben die Bodenkoordinaten leer (`outside_reference_area`). Die
Kartenlinie wird dort wie bei einer fehlenden Detektion unterbrochen.
Die x- und y-Achse der Bodenkarte haben denselben Massstab. Anzeige-Glaettung
veraendert die exportierten Rohmessungen nicht.

## Export und Herkunft

Mess-CSV und GUI-Frameprotokoll erhalten zusaetzlich:

| Feld | Bedeutung |
|---|---|
| `ground_x_m`, `ground_y_m` | Transformierter roher Messpunkt; leer, wenn nicht anwendbar |
| `ground_unit` | `m` fuer angegebene vermessene Referenzen; `synthetic_m` fuer synthetische Demos |
| `calibration_id` | Kennung der konkreten Referenzdefinition |
| `mapping_status` | `pixel_only`, `inside_reference_area`, `outside_reference_area` oder `no_measurement` |

Die bisherigen Pixelwerte, Quellframeindizes und Videozeiten bleiben enthalten.
Beim GUI-Export wird neben der CSV eine Datei `<name>.calibrations.json` mit
den im Verlauf verwendeten Definitionen geschrieben. Sie dient der Zuordnung
alter Zeilen auch nach einem Profilwechsel. Einzelne direkt ladbare Profile
werden im Kalibrierungsdialog mit `Kalibrierung speichern` erzeugt.

## Selbst ausgefuehrter End-to-End-Nachweis

Ein synthetisches Video enthaelt eine bekannte 20 x 12 Meter grosse Ebene mit
fester perspektivischer Kamera. Ein helles Ziel bewegt sich entlang eines
bekannten Pfads. Der Renderer erzeugt die Bodenwahrheit unabhaengig von der
spaeteren Konturdetektion. Die Kalibrierung verwendet vier Referenzen und drei
weitere, nicht zur Anpassung verwendete Kontrollpunkte.

Der Test fuehrt die tatsaechliche klassische Segmentierung, zeitliche
Zuordnung, Messpunkterfassung und Bodenprojektion aus. Das Ziel wird mit seinem
unteren Boxmittelpunkt als bekanntem Ankerpunkt gerendert. Dadurch prueft dieser
Versuch genau die im Programm verwendete Messpunktdefinition.

| Pruefung | Ergebnis |
|---|---:|
| Quellframes | 120 bei 24 fps |
| Bestaetigungsframes | 2 |
| Zugeordnete und transformierte Messungen | 118 |
| Positionsfehler RMS gegen den bekannten Pfad | 0,01953 m |
| Positionsfehler maximal | 0,02862 m |
| Maximaler Fehler der drei idealen Kontrollpunkte | unter 1e-12 m |

Der Kontrollfehler ist in dieser mathematisch idealen Geometrie praktisch nur
Rundungsrauschen. Der Pfadfehler entsteht vor allem durch Pixelquantisierung
und Bildverarbeitung. **Beides ist kein Genauigkeitsnachweis fuer reale
Drohnenaufnahmen.** Die Demo ist in Kartenueberschrift, Kalibrierungsprofil und
CSV-Einheit ausdruecklich als synthetisch gekennzeichnet.

Zusaetzlich wird derselbe Clip durch den echten Qt-Video-Worker ausgefuehrt:
120 Quellframes, 118 Messungen und synthetische Bodeneinheiten. Der annotierte
MP4-Export wird vollstaendig dekodiert. 34 automatische Tests pruefen die
bisherige Verarbeitung plus Geometrie, Kontrollabweichungen, Quellenbindung,
Dialogverhalten, getrennte Pfadabschnitte und Export-Herkunft.

```bash
cd bodenstation/video_sandbox
bash run_calibration_demo.sh              # erzeugen, auswerten und pruefen
bash run_calibration_demo.sh --gui-check  # kompletter Qt-Durchlauf
bash run_calibration_demo.sh --gui        # interaktive synthetische Demo
```

Der erzeugte Clip und seine Kalibrierung werden fuer weitere Laeufe zusammen
wiederverwendet und per Pruefsumme geprueft. Alle Ergebnisse liegen unter
`test_results/planar_calibration/`:

- [Annotiertes Video](test_results/planar_calibration/annotated.mp4)
- [Bodenkarte](test_results/planar_calibration/map.png)
- [Kalibrierungsdialog](test_results/planar_calibration/calibration_dialog.png)
- [GUI-Durchlauf](test_results/planar_calibration/gui_worker.png)
- [Messungen](test_results/planar_calibration/measurements.csv)
- [Bekannter Referenzpfad](test_results/planar_calibration/ground_truth.csv)
- [Kalibrierung](test_results/planar_calibration/calibration.json)
- [Testergebnis](test_results/planar_calibration/summary.json)

Die beiden Internetvideos wurden erneut als Regressionstest verarbeitet und
bleiben ohne metrische Kalibrierung in Pixeln: 238 bestaetigte Messungen beim
Segelboot und 665 beim gelblichen Boot. Fuer eine reale Bodenkarte fehlen dort
bekannte Bodenreferenzen und der Nachweis einer unveraenderten Kamerageometrie.
