# Erster Test an einer zuvor unbenutzten Aufnahme

Stand: 20.10.2026. Geprueft wurde Mixkit 50259,
[Two people paddling near a paradise beach](https://mixkit.co/free-stock-video/two-people-paddling-near-a-paradise-beach-50259/),
unter der auf der Quellseite angegebenen Mixkit Stock Video Free License.
Die Downloadadresse und SHA-256 stehen in `testdata/sources.json`.

Das kleine gelbe Kajak auf gruenem Wasser ist eine neue Aufnahme mit anderer
Objektgroesse und Perspektive. Der Clip hat 559 Frames bei rund 23,976 fps.
Er wurde vor diesem Versuch nicht fuer die Entwicklung der Erkennung verwendet.
Das ist ein erster Transfercheck an einem neuen Video, keine unabhaengige
menschliche oder vermessene Validierung und kein Nachweis fuer beliebige Videos.

## Vorgehen ohne Anpassung an die Ergebnisse

1. Quellvideo herunterladen und Pruefsumme festhalten.
2. Verarbeitungsversion, vorhandene Profile, Radius von 8 Pixeln und zwoelf
   gleichmaessig verteilte Stichprobenframes vor der Rohbildsichtung festlegen.
3. Die sichtbare Rumpfbox in diesen Rohbildern ohne Detektor-Overlay markieren.
   Person, Paddel und Kielwasser gehoeren nicht zur Box. Die geschaetzte
   Markierungsunsicherheit betraegt 3 Pixel im 640-x-360-Canvas.
4. Die Referenzdatei vor dem ersten Detektorlauf per SHA-256 sperren.
5. Farbfilter und lokale Rumpfschaetzung jeweils ohne und mit Tracking ausfuehren.
6. Quellframes, CSV-Dateien, Kontrollbilder und GUI-Durchlauf pruefen.

Das [Transferprotokoll](testdata/transfer_protocol.json) und die
[Referenzdatei](testdata/annotations/mixkit_50259.json) halten diesen Ablauf fest.
Diese Sperre ist lokal dokumentiert; sie ersetzt keine externe Versiegelung.
Die beiden Profile `mixkit_1911.json` und `mixkit_1911_hull.json` wurden fuer
diesen Versuch unveraendert aus dem bisherigen Wellenvideo uebernommen.
Es wurden weder ROI noch Farbe, Mindestflaeche, Tracking-Grenzen oder Radius
nachtraeglich passend zum neuen Clip eingestellt.

## Ergebnis

| Variante | Treffer / sichtbare Referenzen | Fehlposition | Fehlend | RMS der vorhandenen Messungen |
|---|---:|---:|---:|---:|
| Farbfilter | 12 / 12 | 0 | 0 | 4,30 px |
| Rumpfschaetzung | 12 / 12 | 0 | 0 | 5,38 px |
| Farbfilter + Tracking | 11 / 12 | 0 | 1 | 4,22 px |
| Rumpfschaetzung + Tracking | 11 / 12 | 0 | 1 | 5,18 px |

Beide Tracking-Varianten erzeugen 550 Messungen aus 559 Frames mit derselben
Track-ID. Die ersten sieben Frames haben mehrere Kandidaten, danach folgen
zwei Bestaetigungsframes. Der referenzierte Frame 0 zaehlt deshalb als fehlend.
Die erste Messung liegt bei Frame 9. Die Messpunktzahl allein beweist keine
korrekte Position in allen nicht markierten Zwischenframes.

Die lokale Rumpfschaetzung verbessert diesen Clip nicht. Ihr Tracking-RMS ist
hoeher als beim reinen Farbfilter. Sie bleibt standardmaessig ausgeschaltet.
Fuer `--clip 50259` verwendet die Demo deshalb den vorhandenen Farbfilter als
Standardprofil; der Vergleich selbst verwendet weiterhin beide expliziten Profile.
Der Vorteil im bisherigen Wellenvideo laesst sich nicht allgemein uebertragen.

Alle zwoelf Referenzen zeigen das Ziel. Eine Aussage ueber Fehlalarme bei
Abwesenheit ist damit nicht moeglich. Die Kamera bewegt sich, deshalb zeigt
die Karte ausschliesslich Bildpixel, keine reale Bodenbahn. Reale metrische
Genauigkeit wurde in diesem Versuch nicht gemessen.

Der [generierte Bericht](test_results/transfer_evaluation/REPORT.md) enthaelt
Einzelwerte, Kontrollbilder, vollstaendige Videos und Pruefsummen. Die
[Rohbildsichtung](test_results/transfer_evaluation/reference_review/detail_0.png)
ist getrennt von den Detektionsbildern gespeichert.
Der [Videopruefnachweis](test_results/transfer_evaluation/video_validation.json)
bestaetigt die vollstaendige Dekodierung aller vier Exporte (2236 Frames) sowie
unveraenderte Farb-Messpunkte und Zuordnungen mit und ohne Rumpfschaetzung.
Der echte Qt-Worker verarbeitet alle 559 Quellframes; seine 550 Messungen und
Tracking-Zustaende stimmen mit dem Offline-Lauf ueberein. Insgesamt bestehen
65 automatische Tests, einschliesslich Schutz gegen geaenderte Quellen,
Profile, Referenzen, Stichprobenframes und Auswertungsradius sowie Archivintegritaet.

## Reproduktion und eingefrorener Stand

Im Sandboxordner:

```bash
bash run_transfer_evaluation.sh --refresh --gui-check
```

Ohne `--refresh` werden die vorhandenen Laeufe erneut bewertet und gegen die
gespeicherten Quellen-, Profil-, Code- und Dateipruefsummen geprueft.
Geaenderte Referenzen, Profile oder Verarbeitungsversionen werden abgewiesen.
Die bereits gesperrten Referenzen lassen sich nicht erneut mit
`--seal-references` ueberschreiben.

Der [eingefrorene Quellstand](test_results/transfer_evaluation/frozen_source.zip)
enthaelt Replay-Anleitung, Python-Dateien, Abhaengigkeitsangaben, Profile,
Quellenverzeichnis, Transferprotokoll und Referenzen samt Dateipruefsummen.
In einem neuen Ordner entpacken und `REPLAY.txt` folgen. Das Video wird bei
Bedarf mit Pruefsummenpruefung heruntergeladen. Virtuelle Umgebung und
Videodateien sind nicht im Archiv; die angegebenen Abhaengigkeiten muessen
installierbar sein. Damit bleibt die urspruengliche Versuchsversion erhalten,
auch wenn die laufende Entwicklung spaeter andere Pruefsummen hat.

Das Archiv wurde in einen separaten temporaeren Ordner entpackt, jede enthaltene
Dateipruefsumme kontrolliert und das Video frisch heruntergeladen. Alle vier
Varianten wurden dort vollstaendig erneut ausgefuehrt. Ihre Kennzahlen und
Tracking-Zustaende stimmen mit dem urspruenglichen Lauf ueberein; das erneut
erzeugte Quellarchiv ist bytegleich. Dieser Replay verwendete denselben lokalen
Python-Interpreter und dieselben installierten Bibliotheken, keine neue
Betriebssystem- oder Abhaengigkeitsinstallation. Der
[Replay-Pruefnachweis](test_results/transfer_evaluation/replay_verification.json)
haelt Ergebnis und Archivhash fest.

Die Demonstration oeffnen:

```bash
bash run_demo.sh --clip 50259 --gui
```

## Naechster Entwicklungsschritt

Ein Test ohne Ziel und mit aehnlich gefaerbten Stoerobjekten muss pruefen,
ob das System falsche Ziele erfasst. Zusaetzlich bleiben eine menschliche
Gegenpruefung der Referenzen und Kamera-Stabilisierung fuer echte Kartierung
offen. Dieser neue Clip darf nach spaeterer Parameteranpassung nur noch als
Entwicklungsaufnahme bezeichnet werden; der urspruengliche Transferlauf bleibt
als eigener, eingefrorener Nachweis erhalten.
