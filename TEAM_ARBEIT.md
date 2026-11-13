# Teamarbeit – Änderungen, Stand und nächste Aufgaben

Hallo Mahmoud

Wie geht’s?

## Ergänzung 13.11.2026: Kartierung als Video vorführen

Zwei lokale MP4-Demos zeigen das echte Feldvideo mit nachgespieltem
Kartenaufbau sowie den synthetischen Ursprung-/Objektversuch mit spät
entdecktem Ziel. Beide Videos wurden vollständig dekodiert und geprüft.
Sie sind Vorführungen des Entwicklungsstands, kein neuer Flugnachweis.
Videos, Herkunft und Reproduktion: [Kartierungsdemos](bodenstation/video_sandbox/DEMO_KARTIERUNG.md).

## Ergänzung 12.11.2026: Jetson-Autostart vorbereitet

Neuer systemd-Installer und Senderüberwachung: Der Jetson soll nach dem
Einschalten Kamera/Netzwerk abwarten und den vorhandenen Sender automatisch
starten. Fehlender Mac-Empfänger, erkannte Verbindungsabbrüche und Prozessfehler
führen zu erneuten Versuchen. Einmalige Installation auf dem Jetson:
`bash install_autostart.sh` im aktualisierten Senderordner.
Die Kamera-Pipeline bleibt unverändert. Die Bodenstation startet weiterhin
auf dem Mac; Kartierung/Ursprung werden bewusst gewählt.
**Installation und Neustarttest am echten Jetson noch offen.**
Anleitung: [Jetson-Autostart](jetson/AUTOSTART.md).

## Ergänzung 12.11.2026: Aufzeichnung des ersten Flugs

Neuer Start auf dem Mac im Sandboxordner: `bash start_first_flight.sh`.
Der Ordner `erste Flug` im Projekt enthält je Sitzung die dekodierten
Empfangsbilder, Vorschauvideos, Kartenstände, Objektlisten, Transformationen,
Mac-Logs und verwendete Konfiguration. Karten werden regelmäßig und beim
normalen Beenden gesichert; Aufnahmefehler werden angezeigt und gezählt.
Jetson-/Flugsteuerungslogs müssen zusätzlich übernommen werden.
Bedienung und Vollständigkeitsprüfung: [ERSTER_FLUG.md](bodenstation/video_sandbox/ERSTER_FLUG.md).
Der reale erste Flug ist damit vorbereitet, noch nicht als durchgeführt dokumentiert.

Stand: **05.11.2026**. Diese Datei dient als gemeinsamer Einstieg und als
Arbeitsliste für die weitere Entwicklung. Sie fasst den Entwicklungsstand
`4bf46ba` zusammen; ausführliche Anleitungen und Prüfnachweise sind unten verlinkt.
Verantwortliche und Termine sind noch nicht vergeben.

## 1. Gemeinsames Projektziel

Aus überlappenden Kameraaufnahmen soll eine Umgebungskarte entstehen.
Ein sichtbarer Bodenpunkt wird als Ursprung `(0,0)` gewählt. Während sich
die Kamera bewegt, sollen auch später auftauchende Objekte, beispielsweise
blaue Eimer, erkannt und dauerhaft auf derselben Karte eingetragen werden.
Die Objektliste soll ihre Positionen relativ zum Ursprung anzeigen.

Danach folgen ein Maßstab in Metern, ein geografischer Bezug und die
Feldgeometrie. Das abschließende Projektziel ist, ein Objekt auf der Karte
auszuwählen und dessen Position auf festgelegter Höhe anzufliegen.
Dieser Flugteil ist noch nicht implementiert. Die Entwicklung kann mit
Probevideos und einer bewegten Kamera über einem Bodenaufbau weitergehen.

## 2. Bereits umgesetzte Arbeiten und Änderungen

| Bereich | Was wurde umgesetzt? | Was ist bisher nachgewiesen? |
|---|---|---|
| Verbindung und Videoempfang | Jetson und Mac über Tailscale verbunden; direkter WebRTC-Empfang in der Mac-Liveanalyse ergänzt. | Echter Jetson-Lauf mit 1.407 dekodierten und 914 analysierten Bildern; Livebild vom Benutzer bestätigt. Der anschließende Stillstand war ein bewusster Senderstopp. |
| Kompatibilität mit dem Jetson | Separate ICE-Nachrichten und passende DTLS-Rollenwahl für GStreamer 1.14.5 im Mac-Empfänger ergänzt. | Verbindungsaufbau und Bildempfang am echten Aufbau erfolgreich. |
| Flüssige Liveanalyse | Direkte Bildeingänge für Jetson und Mac-Kamera; veraltete wartende Bilder werden ersetzt. Aufwendige Kartierung läuft in einem Hintergrundthread. | Benutzer bestätigt flüssigen Kameraempfang; automatisierte Tests prüfen, dass ein beschäftigter Kartenworker die Vorschau nicht blockiert. |
| Diagnose und Bedienung | Erweiterte Sitzungslogs, Verbindungs- und Bildzustände, Diagnoseexport sowie Overlay-, Masken- und Rohbildansichten. | Protokolle und GUI-Tests vorhanden. Der frühere Safari-Empfang blieb hängen; Browserwechsel funktionierte. Die genaue Safari-Ursache wurde nicht isoliert. |
| Offline-Stitching | SIFT-Merkmale, Zuordnung, RANSAC-Homographien, geometrische Prüfungen und Mosaik mit gespeicherten Transformationen. | Karten aus echten Feld- und Parkplatzclips; ungeeignetes Material wird abgewiesen. Erhöhte Gegenstände zeigen weiterhin Parallaxe. |
| Automatische Videokartierung | Auswahl geeigneter Schlüsselbilder, Prüfung auf Unschärfe, Redundanz und ausreichende Zuordnung; Entscheidungsprotokoll. | Mehrere Entwicklungsclips und Gegenbeispiele dokumentiert. |
| Objektkarte | Klassische Farbsegmentierung, Projektion in die gemeinsame Karte, mehrere Objekt-IDs und konservative Zusammenführung von Sichtungen. | Kontrollierte synthetische Ziele geprüft. Reale Farbkandidaten sind noch keine bestätigten Eimerklassen. |
| Neuer Live-Feldkartenmodus | Fester auswählbarer Ursprung, Hintergrund-Stitching, relative Objektpositionen und Speicherung auch nach Verschwinden aus dem aktuellen Bild. | Synthetischer Ablauf mit zwei Zielen, später Entdeckung, wachsender Karte und Rückkehr erfolgreich. Echter Feld-/Eimertest noch offen. |
| Export | Mosaik, Objektkarte, CSV/JSON-Objektliste, Schlüsselbilder, Transformationen, Konturen, Entscheidungen und Prüfsummen. | Exporte und Herkunftsangaben automatisiert geprüft. |
| Testablauf | Testmodule werden in getrennten Prozessen ausgeführt, damit Qt-Abbaufehler sichtbar bleiben und andere Module nicht beeinflussen. | Gesamtlauf: 174 Tests in 17 Modulen ohne Fehler oder übersprungene Tests. Nach den letzten UI-Anpassungen zusätzlich die 11 Feldkartentests erfolgreich. |

Wichtige neue Dateien im Ordner `bodenstation/video_sandbox/`:

- `field_mapping.py`: Kartenaufbau, Ursprung, Objektpositionen und Hintergrundworker.
- `live_field_mapping.py`: Feldkartenansicht und Bedienung in der Liveanalyse.
- `start_field_mapping.sh`: Start des direkten Jetson-Empfangs mit Kartierung.
- `profiles/field_blue.json`: separates klassisches Profil für blaue Farbkandidaten.
- `run_field_mapping_demo.py`: reproduzierbarer synthetischer Kontrollversuch.
- `test_field_mapping.py`: Geometrie-, Export-, Worker- und GUI-Tests.

## 3. Aktuelle Grenzen – bei Vorführungen klar benennen

- **Positionen sind lokale Pixelkoordinaten.** Der Ursprung allein liefert
  weder Meter noch Norden oder GPS. x zeigt nach rechts, y nach oben,
  jeweils bezogen auf die erste registrierte Aufnahme.
- **Erkennung ist farbbasiert.** Blaue Kleidung und andere blaue Gegenstände
  können ebenfalls reagieren. Eine mehrfach gesehene ID belegt mehrere
  zugeordnete Sichtungen, noch keine verifizierte Objektart.
- **Der Farbkontur-Schwerpunkt ist kein bestätigter Bodenkontaktpunkt.**
  Ein hoher Eimer kann durch Perspektive und Parallaxe versetzt erscheinen.
- **Konturen beschreiben die beobachtete Bildfläche.** Sie sind noch keine
  fachlich geprüfte Feldgrenze oder geografische Flächenauswertung.
- **Die Livekarte ist eine begrenzte Teilkarte:** maximal 24 Schlüsselbilder,
  600 Prüfbilder und vier Millionen Kartenpixel; Arbeitsbreite maximal 640 Pixel.
- **Die neue Livekartierung ist synthetisch geprüft.** Ein echter erfolgreicher
  Videoempfang ersetzt noch keinen realen Kartierungs- und Genauigkeitstest.
  Langzeitstabilität, Drift und reale Positionsfehler bleiben zu messen.

## 4. Nächste Arbeiten in sinnvoller Reihenfolge

| Reihenfolge | Aufgabe | Wann gilt sie als erledigt? |
|---|---|---|
| 1 | Reproduzierbaren Bodenversuch vorbereiten: strukturierte ebene Fläche, markierter Ursprung, mehrere bekannte blaue Eimer und Kontrollpunkte. | Aufbau, Zielpositionen, Aufnahmeweg und getrennte Entwicklungs-/Prüfaufnahmen sind dokumentiert. |
| 2 | Live-Feldkarte am echten Aufbau testen: Ziel erst später ins Bild nehmen, aus dem Bild bewegen und zur Startansicht zurückkehren. | Export zeigt nachvollziehbare IDs und Positionen; fehlende Ziele, Fehlzuordnungen, Duplikate, Kartenabbrüche und Drift sind protokolliert. Vorschau bleibt bedienbar. |
| 3 | Erkennungsprofil und Messpunkt anhand echter Eimer verbessern; Aufnahmen ohne Eimer und mit ähnlich blauen Störobjekten einbeziehen. | Treffer, Fehlalarme und fehlende Objekte werden an getrennten Prüfaufnahmen ausgewiesen. Messpunkt und Grenzen sind festgelegt. |
| 4 | Metrischen Bodenbezug mit geeigneten bekannten Referenzpunkten und Kamerakalibrierung aufbauen. | Positionen in Metern werden an unabhängigen Kontrollpunkten geprüft; Fehler und Gültigkeitsbereich sind dokumentiert. Eine feste Kamerakalibrierung wird nicht ungeprüft auf die bewegte Kamera übertragen. |
| 5 | Größere Karten und Rückkehr verbessern: Teilkarten/Kacheln, Driftkontrolle, Kameraverzeichnung und Parallaxe behandeln. | Längere Probevideos erzeugen nachvollziehbare Karten; Speichergrenzen, Nahtfehler und Rückkehrfehler werden gemessen. |
| 6 | Echte Feldgrenze definieren und geografischen Bezug ergänzen. | Feldkontur und beobachtete Fläche sind getrennt; GPS-/Bodenreferenzen sowie Positions- und Flächenfehler sind geprüft. Drohnen-GPS wird nicht direkt als Objekt-GPS übernommen. |
| 7 | Auswahl eines Kartenziels an eine festgelegte Flugsteuerungsschnittstelle anbinden; zunächst Simulation. | Objekt-ID, Zielkoordinate und Höhenbezug sind nachvollziehbar; Zielübergabe und Erreichen werden zunächst ohne realen Anflug getestet. |

**Unmittelbar nächster Schritt:** der reale Bodenversuch aus Aufgabe 1 und 2.
Dafür ist kein Drohnenflug erforderlich. Mit diesem Versuch lässt sich
entscheiden, ob zuerst Erkennung, Registrierung oder Positionsbezug verbessert
werden muss. Termine werden nach Festlegung von Abgabe und Verfügbarkeit vergeben.

## 5. Startbefehle für gemeinsame Tests

Auf dem Mac im Sandboxordner:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash start_field_mapping.sh
```

Bereitschaft abwarten, danach auf dem Jetson im vorhandenen Senderordner:

```bash
RECEIVER_ID=pcB-direct bash start_browser_stream.sh
```

In der Mac-Anwendung: **Feldkarte → Kartierung starten → Ursprung wählen**,
dann eine Bodenstelle im ersten Kartenbild anklicken. Vor dem Wechsel zu
einer neuen Empfängerinstanz bestehende Messdaten bei Bedarf exportieren
und die bisherige Instanz schließen. Derselbe Empfängername soll nicht
gleichzeitig von zwei Anwendungen verwendet werden.

Ohne Jetson kann derselbe Modus mit der Mac-Kamera gestartet werden:

```bash
bash start_mac_camera.sh --field-mapping
```

Synthetischen Kartenablauf oder Offline-Videokartierung ansehen:

```bash
.venv/bin/python run_field_mapping_demo.py --show
bash run_video_mapping.sh --show
```

Nach einem echten Kartierungsversuch **Karte exportieren** und die
Sitzungsdiagnose sichern. Zum Versuch gehören Quelle, Aufbau, verwendetes
Profil, Codeversion, Beobachtungen und die noch ungeklärten Fehler.

## 6. Dokumentation und Regeln für die Weiterarbeit

- [Gesamtprojektplan](PROJEKTPLAN.md): vollständige Aufgabenstellung und offene Arbeitspakete.
- [Live-Feldkartierung](bodenstation/video_sandbox/FIELD_MAPPING.md): Bedienung, Koordinaten, Export und Grenzen.
- [Direkter Jetson-Empfang](bodenstation/JETSON_DIREKT.md): Verbindung, Diagnose und echter Hardwaretest.
- [Offline-Videokartierung](bodenstation/video_sandbox/VIDEO_MAPPING.md): Probevideos und Schlüsselbildauswahl.
- [Objektkarte](bodenstation/video_sandbox/OBJECT_MAP.md): Zuordnung mehrerer Sichtungen zu IDs.
- [Kartenqualität](bodenstation/video_sandbox/MAP_QUALITY.md): Bodenreferenzen und Parallaxe-Vergleich.
- [Ebenenkalibrierung](bodenstation/video_sandbox/KALIBRIERUNG.md): vorhandene Grundlage für metrische Messungen.
- [Aktueller Testnachweis](bodenstation/video_sandbox/test_results/live_field_map_validation/summary.json).
- [Übergabe](UEBERGABE.md): Überblick über frühere Entwicklungsschritte.

Eingefrorene Referenz-/Transferauswertungen und vorhandene Ergebnisbündel
werden erhalten. Neue Verbesserungen erhalten eigene nachvollziehbare
Versuche; alte Prüfwerte werden nicht nachträglich passend gemacht.
Die offene Datei [TRANSFER_TEST.md](bodenstation/video_sandbox/TRANSFER_TEST.md)
beschreibt einen älteren, eingefrorenen Kajak-Test und ist keine aktuelle
Gesamtübersicht zur Feldkartierung.

Bei jeder abgeschlossenen Aufgabe diese Datei aktualisieren: Änderung,
Prüfnachweis, verbleibende Grenzen und nächsten Schritt festhalten.
