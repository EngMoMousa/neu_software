# Jetson einschalten – Kamera-Sender startet automatisch

Stand: 12.11.2026. Der Autostart ist im Projekt vorbereitet. Die einmalige
Installation muss **auf dem Jetson** erfolgen; eine Installation oder ein
Neustart am echten Gerät wurde aus der Mac-Entwicklungsumgebung nicht ausgeführt.

## Gewünschter Ablauf nach der Einrichtung

1. Jetson einschalten. Eine Desktop-Anmeldung und ein Senderterminal sind
   nicht erforderlich.
2. Der Dienst wartet auf `/dev/video0` und auf die Erreichbarkeit der
   Bodenstation `100.89.99.65:8080` über die bestehende Netzwerk-/Tailscale-Verbindung.
3. Auf dem Mac Signaling und die direkte Bodenstation starten.
4. Der Jetson startet den vorhandenen Kamera-Sender mit dem Ziel `pcB-direct`.
   Ist der Mac-Empfänger noch nicht bereit, versucht er es erneut.
5. Im Flugmodus auf dem Mac werden die empfangenen Bilder automatisch unter
   `erste Flug/<Sitzung>/` aufgezeichnet. Die Kartierung wird weiterhin bewusst
   bei geeigneter Bodenansicht gestartet und der Ursprung ausgewählt.

Der Dienst automatisiert ausschließlich die Kameraübertragung. Er sendet
keine Flugbefehle und verändert weder Modemzugangsdaten noch Tailscale-Konto.

## Einmalig auf dem Jetson installieren

Den **aktualisierten vollständigen Ordner `jetson/sender`** aus diesem Repository
nach `~/Desktop/jetson/sender` auf dem Jetson übernehmen. Er enthält nun auch
`autostart_sender.py`, `install_autostart.py` und `install_autostart.sh`.

Einen noch manuell laufenden Sender vorher mit `Strg+C` beenden.
Dann auf dem Jetson als Benutzer `mb`:

```bash
cd ~/Desktop/jetson/sender
bash install_autostart.sh
```

Das Skript fragt einmal über `sudo` nach dem **Linux-Passwort des Jetson-Benutzers**.
Es prüft die Dienstdatei mit `systemd-analyze verify`, installiert
`/etc/systemd/system/uav-camera-sender.service` und aktiviert den Dienst sofort
und für künftige Systemstarts. Er läuft als normaler Benutzer mit Zugriff
auf die Gruppe `video`, nicht als Root-Kameraprozess. Vorhandene Python-
Benutzerpakete desselben Benutzers bleiben nutzbar.
Der vorhandene `tailscaled.service` wird ebenfalls für den Systemstart aktiviert.
Eine erneute Tailscale-Anmeldung wird nicht ausgelöst.

Die bisherigen Kameraeinstellungen bleiben erhalten: USB `/dev/video0`, YUY2,
640 × 480, 30 Bilder/s und der bestehende Encoder-Vortest. Die installierte
Dienstdatei verweist auf diesen Senderordner; ihn danach nicht verschieben.
Bei späteren Änderungen an den Autostartdateien das Installationsskript erneut
ausführen. Vorhandene Verbindungseinstellungen werden dabei erhalten.

## Bodenstation auf dem Mac starten

Signaling in einem Mac-Terminal starten oder die vorhandene Instanz weiterverwenden:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/signaling_server
bash start_server.sh
```

In einem zweiten Mac-Terminal:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash start_first_flight.sh
```

Auf dem Jetson ist jetzt **kein zusätzlicher manueller Senderstart** mehr nötig.
Für einen normalen Test ohne Flugarchiv kann auf dem Mac stattdessen
`bash start_jetson_analysis.sh` verwendet werden.

## Einmaliger Neustarttest vor dem Einsatz

1. Installation zunächst bei eingeschalteter Bodenstation prüfen: Livebild muss
   sichtbar sein. `active` allein beweist noch keine Videoverbindung.
2. Jetson über das Betriebssystem neu starten. Prüfen, dass ohne Anmeldung und
   ohne Senderbefehl wieder ein aktuelles Livebild ankommt.
3. Mac-Empfänger beenden und erneut starten. Prüfen, dass ein neues Angebot
   und wieder Bilder erscheinen. Beim Flugarchiv entsteht eine neue Sitzung;
   bei Streamwechsel für die Kartierung eine neue Teilkarte beginnen.
4. Jetson starten, während der Mac-Empfänger fehlt, und die Bodenstation erst
   später starten. Auch dann muss die Verbindung selbstständig zustande kommen.
5. Internet-/Modemwiederkehr gesondert am Boden testen. Das Modem muss bereits
   automatisch Internet herstellen, und die bestehende Tailscale-Anmeldung
   muss gültig sein. Der Autostart richtet keine APN-, PIN- oder Modemprofile ein.

Erst dieser Gerätetest bestätigt den Boot-Ablauf. Die Entwicklungstests auf
dem Mac ersetzen weder Linux-systemd- noch Modem-/GStreamer-Hardwaretests.

## Verhalten bei fehlender Verbindung

- Ohne Kamera oder erreichbaren Signaling-Port wird alle fünf Sekunden geprüft.
  Der Prozess startet die Kamera erst, wenn beides vorhanden ist.
- Ein offener TCP-Port allein genügt nicht: Die Überwachung erwartet nach dem
  Senderstart innerhalb von standardmäßig 60 Sekunden eine verbundene ICE-
  Verbindung. Andernfalls wird der komplette Senderprozess beendet und nach
  fünf Sekunden neu gestartet. So wird auch ein später gestarteter Mac-Empfänger
  erreicht, obwohl der bisherige Signaling-Server frühe Angebote verwirft.
- Erkannte ICE-/Peer-Ausfälle, GStreamer-Fehler und Prozessabbrüche führen zu
  neuen Versuchen. Der alte GStreamer-Zustand `Peer ... NEW` nach erfolgreichem
  `ICE ... CONNECTED` wird nicht als Fehler behandelt.
- Ein stabil verbundener Sender wird nicht in einem festen Zeitintervall beendet.
  Ein Medien-Stillstand ohne Prozessfehler oder Verbindungszustandsänderung ist
  damit noch nicht automatisch als Fehler erkennbar; Mac-Bildzähler weiter prüfen.
- Ein Supervisor sperrt gegen einen zweiten Supervisor. Zusätzlich darf kein
  manueller Sender dieselbe Kamera/ID gleichzeitig verwenden.

## Status, Protokoll, Stoppen und Abschalten

Auf dem Jetson:

```bash
sudo systemctl status uav-camera-sender --no-pager
sudo journalctl -u uav-camera-sender -f
sudo systemctl restart uav-camera-sender
```

Für einen manuellen Kameratest den Dienst zuerst stoppen:

```bash
sudo systemctl stop uav-camera-sender
```

`Strg+C` im `journalctl`-Fenster beendet nur die Loganzeige, nicht den Sender.
Nach dem Test wieder starten:

```bash
sudo systemctl start uav-camera-sender
```

Autostart dauerhaft deaktivieren:

```bash
sudo systemctl disable --now uav-camera-sender
```

Jetson-Dienstlog zum Flug archivieren und anschließend in den passenden
Mac-Sitzungsordner `logs/` kopieren:

```bash
sudo journalctl -u uav-camera-sender --since today --no-pager > "$HOME/erste_Flug_autostart.log"
```

Die Aufbewahrung über Neustarts richtet sich nach der Journal-Konfiguration
des Jetson; die Installation verändert deren Speichergrenzen nicht.

## Einstellungen und Prüfung

Verbindung und Zeitlimits stehen in `/etc/default/uav-camera-sender`:

```text
GROUND_IP=100.89.99.65
RECEIVER_ID=pcB-direct
SENDER_RETRY_SECONDS=5
SENDER_CONNECT_TIMEOUT=60
```

Nach einer Änderung: `sudo systemctl restart uav-camera-sender`.
Die Dienstdatei ohne Installation anzeigen:
`bash install_autostart.sh --print-unit --user mb` im Senderordner.

Die neuen Tests prüfen Wartezustände, fehlenden Empfänger, Wiederanlauf,
stabile Verbindung, Prozessgruppen-Abbau, Dienstkonfiguration und Syntax
der neuen Programme für Python 3.6. Alle Sender-Tests lokal ausführen:

```bash
python3 -m unittest discover -s jetson/sender -p 'test_*.py'
```

Prüfstand: 21 Sender-Tests bestanden, davon 11 neue Autostarttests.
[Prüfnachweis](test_results/autostart_2026-11-12/summary.json).
Der direkte Installationsversuch aus der Entwicklungsumgebung konnte keine
SSH-Sitzung öffnen, weil der ED25519-Hostschlüssel des Jetson hier nicht
hinterlegt ist. Die Hostprüfung wurde nicht umgangen; deshalb bleibt die
einmalige Installation am Gerät erforderlich.

Technische Grundlagen: [Ausführungsumgebung unter Ubuntu 18.04/systemd 237](https://manpages.ubuntu.com/manpages/bionic/man5/systemd.exec.5.html),
[Startbegrenzung unter systemd 237](https://manpages.ubuntu.com/manpages/bionic/man5/systemd.unit.5.html),
[Pfadparser von systemd 237](https://github.com/systemd/systemd/blob/v237/src/core/load-fragment.c),
[systemd-Serviceoptionen](https://www.freedesktop.org/software/systemd/man/250/systemd.service.html),
[Bedeutung von network-online](https://github.com/systemd/systemd/blob/main/docs/NETWORK_ONLINE.md)
und [Tailscale-Daemon unter Linux](https://tailscale.com/docs/reference/tailscaled).
`network-online.target` wird deshalb durch tatsächliche Verbindungsversuche ergänzt.
