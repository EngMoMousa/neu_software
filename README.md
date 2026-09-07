# Neu-Software fuer UAV Videoverbindung

Diese Struktur trennt sauber zwischen Bodenstation und Jetson.

```text
neu_software/
  bodenstation/
    empfaenger/
    signaling_server/
  jetson/
    sender/
```

## Ablauf

1. Auf der Bodenstation den Signaling-Server starten.
2. Auf der Bodenstation den Empfaenger starten und in der GUI `Verbinden` klicken.
3. Auf dem Jetson den Sender starten.

Der Signaling-Server uebertraegt nur SDP- und ICE-Nachrichten. Das Videobild wird danach per WebRTC direkt zwischen Jetson und Bodenstation uebertragen.

## Erster Test

Fuer den ersten Test muessen Bodenstation und Jetson im gleichen WLAN oder Ethernet-Netz sein.

Auf der Bodenstation die IP-Adresse ermitteln:

```powershell
ipconfig
```

Beispiel:

```text
192.168.1.50
```

Dann auf dem Jetson diese Adresse verwenden:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
```

Wenn Bodenstation und Jetson spaeter ueber Mobilfunk, verschiedene Router oder Internet verbunden sind, wird wahrscheinlich ein TURN-Server benoetigt.
