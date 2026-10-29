# Diagnose des realen Live-Laufs vom 29.10.2026

Ausgewertet wurde der lokal bereitgestellte Bericht `live_diagnose.zip`.
Der Bericht selbst und die automatischen Laufzeitlogs werden nicht mit Git
veroeffentlicht. Diese Zusammenfassung enthaelt die technischen Befunde.

## Befund

Der Empfang laeuft in einem eingebetteten VS-Code-/Electron-Browser. Die
Browserkennung im Bericht enthaelt `Code/1.142.0` und `Electron/43.7.7`.
Bei **allen 22 protokollierten Bildaussetzern** meldet diese Seite
`visibility=hidden`. Bei Wiederaufnahme wechselt sie wiederholt zurueck
auf `visible`.

Im Export sind **687 angenommene und 687 verarbeitete Bilder** dokumentiert.
Es gibt keine ersetzten, abgelaufenen oder abgewiesenen Bilder, keine
abgebrochenen HTTP-Antworten und keinen protokollierten Verarbeitungsfehler.
Die Verarbeitungsmittelwerte der 5-Sekunden-Berichte liegen meist um
8–9 ms. Der laengste bis zum Export abgeschlossene Bildaussetzer dauert
**7,814 s**. Einmal ist zusaetzlich ein GUI-Taktabstand von 1,338 s protokolliert.

Die regelmaessigen Empfangsraten-Stichproben bei `visible` liegen zwischen
19,02 und 20,48 Bilder/s, bei `hidden` zwischen 0 und 5,58 Bilder/s.
Das sind gleitende Raten aus den protokollierten Momentaufnahmen, keine
separat gemessenen Kamera- oder Mobilfunkraten.

Diese enge zeitliche Zuordnung spricht stark fuer Hintergrunddrosselung
im eingebetteten Browser als Hauptursache dieses Laufs. Sie ist keine
absichtliche Pause bei neuer Objekterkennung. Dass die Browserflaeche fuer
den Benutzer sichtbar wirkt, widerspricht dem intern gemeldeten
`document.visibilityState=hidden` nicht.

Electron dokumentiert, dass `backgroundThrottling` standardmaessig aktiv
ist und Animationen, Timer sowie die Page Visibility API beeinflusst:
[Electron WebPreferences](https://www.electronjs.org/docs/latest/api/structures/web-preferences#backgroundthrottling).
Die genaue Host-Konfiguration von VS Code wurde hier nicht ausgelesen;
die Zuordnung ist eine durch den realen Bericht gestuetzte Diagnose.
Ein Vergleichslauf in einem externen Browser steht noch aus.

## Konkreter naechster Test

1. In der eingebetteten Empfangsseite **Trennen** waehlen.
2. Auf dem Mac die URL direkt in Safari oeffnen:

   ```bash
   open -a Safari http://127.0.0.1:8081
   ```

3. Dort **Empfang verbinden**, danach den Jetson-Sender neu starten und
   **Analyse einschalten**. Analysefenster und Server koennen weiterlaufen.
4. Fuer einen Vergleich etwa 60 s mit 20 Bilder/s testen. Safari und
   Analysefenster nebeneinander sichtbar lassen und einen neuen Diagnosebericht
   speichern. Erwartet werden `visibility=visible`, fortlaufende Versandzaehler
   und das Ausbleiben der bisherigen wiederholten Bildluecken. Das ist noch
   zu bestaetigen, keine zugesicherte Browser-Bildrate.

## Verbesserte Hinweise

Die Empfangsseite zeigt jetzt bei einer Code-/Electron-Browserkennung den
Hinweis auf den externen Browser. Im Analyseprotokoll hat die gemeldete
`hidden`-Situation Vorrang vor einer alten momentanen `sending`-Phase. Ein
solcher Schnappschuss mit etwa 10–20 ms laufender Anfrage hatte bisher
irrefuehrend wie eine aktuelle, anhaltende HTTP-Wartezeit gewirkt.
Eine echte gemeldete HTTP-Fehlermeldung bleibt weiterhin sichtbar.

## Herkunft

- Zeitraum: 2026-10-29T15:06:39.065+01:00 bis 2026-10-29T15:08:05.454+01:00 (Europe/Berlin).
- SHA-256 des ausgewerteten ZIP-Berichts: `1779187c14f55fa206ff4884679a625ef47bb9e666fc5a9f99a0bc290c71bc87`.
