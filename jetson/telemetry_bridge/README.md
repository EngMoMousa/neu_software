# DJI Telemetry Bridge

Dieser Ordner ist optional und nicht fuer den Videostream erforderlich.

bridge.cpp stammt aus dem Jetson-Ordner und liest ueber DJI OSDK Batteriedaten aus, zum Beispiel:

```json
{"percentage": 83, "voltage": 15200, "current": -1200}
```

Die Datei benoetigt DJI Onboard SDK Header und Libraries, zum Beispiel:

- dji_vehicle.hpp
- dji_linux_helpers.hpp
- passende OSDK-Buildumgebung auf dem Jetson

Solange nur Kamera -> WebRTC -> Bodenstation benoetigt wird, diesen Ordner ignorieren.
