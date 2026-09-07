# Netzwerk- und Kommunikationssystem

Diese Datei dokumentiert den aktuellen Kommunikationsstand zwischen Luftstation und Bodenstation im Projekt.

## Systemrollen

Die Luftstation ist der NVIDIA Jetson auf der Drohne. Dort laeuft der Sender:

```text
neu_software/jetson/sender/jetson_sender.py
```

Die Bodenstation ist der Laptop. Dort laufen:

```text
neu_software/bodenstation/signaling_server/signaling_server.js
neu_software/bodenstation/empfaenger/Reciever.py
```

Der aktuelle Schwerpunkt ist die Live-Verbindung zwischen Jetson und Bodenstation. Die weiteren Projektziele aus der Aufgabenstellung, zum Beispiel Kartenaufbau, Objektpositionen in GPS-Koordinaten und Anflug von Objektpositionen, sind davon getrennte naechste Ausbaustufen.

## WebRTC

Fuer die Liveuebertragung wird WebRTC verwendet. WebRTC baut nach dem Verbindungsaufbau eine direkte Echtzeitverbindung zwischen zwei Endpunkten auf:

```text
Jetson/Sender <-> Bodenstation/Empfaenger
```

Die Videodaten laufen nach erfolgreichem Verbindungsaufbau nicht ueber den Signaling-Server, sondern direkt zwischen Sender und Empfaenger. Der Signaling-Server ist nur fuer den Austausch der Verbindungsinformationen notwendig.

## Signaling-Server

Der Signaling-Server ist ein eigener Node.js-WebSocket-Server:

```text
signaling_server/signaling_server.js
```

Er lauscht standardmaessig auf:

```text
ws://0.0.0.0:8080
```

Die Teilnehmer registrieren sich mit festen IDs:

```text
pcB = Empfaenger/Bodenstation
pcA = Sender/Jetson
```

Der Ablauf ist:

1. Der Empfaenger verbindet sich mit dem Signaling-Server und registriert sich als `pcB`.
2. Der Jetson-Sender verbindet sich mit dem Signaling-Server und registriert sich als `pcA`.
3. Der Sender erzeugt ein SDP-Angebot und schickt es ueber den Signaling-Server an den Empfaenger.
4. Der Empfaenger antwortet mit einer SDP-Antwort.
5. Beide Seiten tauschen ICE Candidates aus.
6. WebRTC sucht automatisch den besten verfuegbaren Netzwerkpfad.
7. Wenn ein Pfad gefunden wird, startet die direkte Videouebertragung.

Wichtig: Der aktuelle Signaling-Server speichert keine alten Nachrichten. Deshalb muss der Empfaenger zuerst verbunden sein. Wenn der Jetson zu frueh gestartet wurde, muss der Jetson-Sender neu gestartet werden.

## SDP, ICE und STUN

SDP beschreibt die Medienverbindung. Dazu gehoeren unter anderem Codec, Medienart, Transportparameter und weitere technische Eigenschaften.

ICE Candidates beschreiben moegliche Netzwerkwege zwischen Jetson und Bodenstation. Dazu koennen lokale IP-Adressen, oeffentliche Adressen oder ueber STUN ermittelte Adressen gehoeren.

Im Projekt ist ein STUN-Server konfiguriert:

```text
stun://stun.l.google.com:19302
```

STUN hilft dabei, die von aussen sichtbare Adresse eines Teilnehmers hinter NAT zu erkennen. STUN ersetzt aber keinen TURN-Server und kein gemeinsames Netzwerk. Bei Mobilfunkanschluessen mit CGNAT reicht STUN haeufig nicht aus, weil eingehende oder direkte UDP-Verbindungen blockiert werden koennen.

## GStreamer

GStreamer verarbeitet das Kamerabild auf dem Jetson und bereitet es fuer WebRTC vor. Die Pipeline arbeitet grundsaetzlich so:

```text
Kamera -> Dekodierung/Konvertierung -> H.264-Encoding -> RTP-Payloading -> WebRTC
```

Im aktuellen Jetson-Sender sind die wichtigsten Parameter konfigurierbar:

```text
VIDEO_WIDTH=1280
VIDEO_HEIGHT=720
VIDEO_FPS=30
BITRATE_KBPS=4000
VIDEO_SOURCE=usb-mjpeg
VIDEO_ENCODER=nvv4l2h264enc
```

Die Aufloesung `1280 x 720` bei `30 fps` ist ein Kompromiss zwischen Bildqualitaet, Rechenlast und Netzwerkbandbreite. Eine hoehere Aufloesung liefert mehr Details, belastet aber Netzwerk und Encoder staerker. Eine niedrigere Aufloesung ist stabiler, kann aber die spaetere Objekterkennung verschlechtern.

## Videokodierung auf dem Jetson

Der Jetson-Sender bevorzugt den NVIDIA-Hardwareencoder:

```text
nvv4l2h264enc
```

Das ist sinnvoll, weil die H.264-Kodierung dann ueber spezialisierte Hardware laeuft. Dadurch bleibt mehr CPU-Leistung fuer andere Aufgaben wie Bildverarbeitung, Telemetrie oder spaetere Navigationslogik frei.

Als Fallback kann der Softwareencoder verwendet werden:

```bash
export VIDEO_ENCODER=x264enc
./start_sender.sh
```

Dieser Fallback ist flexibler, belastet aber die CPU deutlich staerker und ist fuer den Jetson bei hoeherer Aufloesung weniger geeignet.

## Aktuelle Netzwerksituation

Der aktuelle geplante Aufbau ist:

```text
Bodenstation/Laptop -> Internet ueber Handy-Hotspot
Jetson/Drohne       -> eigenes LTE-Modem
```

Damit liegen beide Geraete in getrennten Mobilfunknetzen. Das ist fuer direkte Kommunikation problematisch:

- Der Handy-Hotspot erlaubt normalerweise keine eingehenden Verbindungen zur Bodenstation.
- LTE-Anschluesse verwenden haeufig CGNAT.
- Private Adressen wie `192.168.x.x` sind nur im jeweiligen lokalen Netz gueltig.
- `127.0.0.1` bedeutet immer das eigene Geraet und kann vom Jetson nicht auf die Bodenstation zeigen.
- Selbst wenn Signaling erreichbar waere, kann die direkte WebRTC-UDP-Verbindung ohne TURN/VPN/gemeinsames LAN scheitern.

Deshalb ist der Fehler aus dem letzten Test nachvollziehbar: Beide Seiten mussten im selben Netzwerk sein, weil der Jetson die Bodenstation sonst nicht erreichen konnte.

## Originalcode des vorherigen Studenten

Im Originalordner

```text
C:\Users\mohmo\Downloads\Projektarbeit\Projektarbeit\Software
```

wurde die Kommunikation anders konfiguriert als im aktuellen `neu_software`-Ordner.

Der Sender verwendet fest:

```python
WS_URL = "ws://46.225.21.2:8080"
MY_ID = "pcA"
PEER_ID = "pcB"
STUN = "stun://stun.l.google.com:19302"
```

Der Empfaenger verwendet ebenfalls fest:

```python
self.WS_URL = "ws://46.225.21.2:8080"
self.MY_ID = "pcB"
```

Der Signaling-Server selbst ist ein einfacher Node.js-WebSocket-Server auf Port `8080`:

```javascript
const wss = new WebSocket.Server({ port: 8080 });
```

Damit lief der Signaling-Server im Originalaufbau sehr wahrscheinlich nicht auf dem Laptop, sondern auf einer von beiden Seiten erreichbaren Maschine mit der oeffentlichen IP `46.225.21.2`. Sender und Empfaenger verbinden sich beide aktiv zu dieser Adresse. Dadurch muss weder der Jetson noch die Bodenstation direkt eingehende Verbindungen aus dem Internet annehmen.

Wichtig: Im Originalcode wurde kein TURN-Server gefunden. Es gibt nur den STUN-Server `stun://stun.l.google.com:19302`. Das bedeutet:

- Das Signaling kann ueber `46.225.21.2:8080` auch bei getrennten Netzen funktionieren, wenn dieser Server erreichbar ist.
- Die eigentliche WebRTC-Videoverbindung bleibt trotzdem Peer-to-Peer und kann bei Mobilfunk/CGNAT scheitern.
- Der Originalcode loest also den ersten Teil des Problems, naemlich die Erreichbarkeit des Signaling-Servers, aber nicht garantiert alle NAT-Probleme der Videouebertragung.

Falls `46.225.21.2` noch verfuegbar ist und dort der Signaling-Server laeuft, kann der aktuelle Code mit dieser Adresse getestet werden:

```powershell
$env:SIGNALING_URL="ws://46.225.21.2:8080"
.\start_empfaenger.ps1
```

Auf dem Jetson:

```bash
export SIGNALING_URL=ws://46.225.21.2:8080
./start_sender.sh
```

Wenn dieser Server nicht mehr erreichbar ist, ist der Originalaufbau nicht mehr vollstaendig reproduzierbar.

Erreichbarkeitstest am 10.08.2026:

```powershell
Test-NetConnection 46.225.21.2 -Port 8080
```

Ergebnis: TCP-Verbindung zu `46.225.21.2:8080` fehlgeschlagen. Der alte Signaling-Server war von der Bodenstation aus nicht erreichbar.

## Moegliche Loesungen ohne VPS

Ohne VPS und ohne VPN braucht das System einen normalen erreichbaren Netzwerkweg. Dafuer bleiben praktisch diese Varianten:

1. Gemeinsames lokales Netz: Jetson und Laptop haengen am selben Router. Fuer den Jetson ohne WLAN waere ein mobiler LTE-Router mit Ethernet sinnvoll: Jetson per LAN, Laptop per WLAN.
2. USB-WLAN-Adapter am Jetson: Dann kann der Jetson in den Handy-Hotspot des Laptops bzw. des Smartphones.
3. Public-IP-SIM oder Public-IP-APN: Eine Seite bekommt eine echte oeffentliche IP und kann eingehende Verbindungen annehmen.

Der einfachste robuste Aufbau ohne VPS/VPN ist ein gemeinsamer mobiler Router:

```text
LTE-Router
  |-- Jetson per Ethernet
  |-- Bodenstation per WLAN
```

Dann nutzt der Jetson wieder die lokale IP der Bodenstation:

```bash
export SIGNALING_URL=ws://192.168.x.y:8080
./start_sender.sh
```

## Startbefehle

Bodenstation, Terminal 1:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\signaling_server
.\start_server.ps1
```

Bodenstation, Terminal 2:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\empfaenger
$env:SIGNALING_URL="ws://127.0.0.1:8080"
.\start_empfaenger.ps1
```

Jetson:

```bash
cd ~/neu_software/jetson/sender
export SIGNALING_URL=ws://IP_DER_BODENSTATION:8080
./start_sender.sh
```

`IP_DER_BODENSTATION` ist nur dann eine `192.168.x.y`-Adresse, wenn Jetson und Bodenstation wirklich im selben lokalen Netz sind.
