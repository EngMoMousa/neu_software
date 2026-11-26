# UAV Bodenstation – Android-App (Tablet)

Eigenstaendige Android-Bodenstation (ab Android 7.0 / API 24, optimiert fuer Tablets im Querformat).
Sie ersetzt den Mac/Laptop im Feld vollstaendig:

- **Integrierter WebSocket-Signaling-Server (Port 8080)** direkt auf dem Tablet (kompatibel mit `pcB-direct` und `pcB` ohne Aenderung am Jetson-Sender).
- **Direkter WebRTC-H.264-Empfang** vom Jetson ueber Tailscale oder WLAN (inkl. GStreamer-1.14-ICE-Kompatibilitaet).
- **Live-Farbziel-Erkennung** (OpenCV HSV, Profile `Blaues Farbziel` und `Blau + Rot`, Vorschau als Overlay / Farbmaske / Rohbild).
- **Live-Feldkarte (Stitching)** im Hintergrund (SIFT + RANSAC-Homographie + distanzgewichtetes Blending) mit **antippbarem Ursprung `(0,0)`**, Objektliste mit relativen Koordinaten `(x, y)` in Pixeln und komplettem Export (`mosaic.png`, `object_map.png`, `objects.csv`, `objects.json`, `transforms.json`, `coverage_contours.json`, `summary.json`).
- **Flugarchiv & ZIP-Export** unter `Documents/erste_Flug/<Sitzung>/` (verlustfreie PNGs, `frames.csv` mit SHA-256, automatische Kartenstaende alle 30 s, `logs/live_analysis.jsonl`, `session.json`) mit direktem **ZIP teilen**-Button.
- **Android-Vordergrunddienst**, damit Signaling-Server, Videoempfang und Flugarchiv auch beim kurzen App-Wechsel (z. B. zu Tailscale) stabil weiterlaufen.

## 1. Fertige APK aus GitHub Release auf das Tablet uebertragen

Auf diesem Mac ist kein Android Studio erforderlich. GitHub Actions baut die fertige, signierte `.apk` automatisch:

1. Aenderungen auf GitHub pushen und ein Versions-Tag setzen (z. B. `v0.2.0`):
   ```bash
   git add .
   git commit -m "Android Bodenstation App und Release-APK"
   git push origin main
   git tag v0.2.0
   git push origin v0.2.0
   ```
2. Auf GitHub unter **Releases** erscheint nach wenigen Minuten automatisch die Datei **`bodenstation-android.apk`** (zusaetzlich zu `bodenstation.zip`, `jetson.tar.gz` und `SHA256SUMS.txt`).
   *(Auch ohne Release-Tag legt jeder Lauf unter **Actions → CI → Artifacts** das Paket `bodenstation-android-apks` ab.)*
3. Auf dem Android-Tablet im Browser die GitHub-Release-Seite oeffnen, **`bodenstation-android.apk`** herunterladen und antippen.
   *(Beim ersten Mal in Android „Installation aus dieser Quelle erlauben“ bestaetigen.)*

## 2. Verbindung mit dem Jetson im Feld

1. **Tailscale** (oder gemeinsames WLAN) auf Tablet und Jetson aktivieren.
2. **UAV Bodenstation** auf dem Tablet oeffnen:
   - Oben in der Leiste wird automatisch die **Tailscale-IP (`100.x.x.x`)** bzw. WLAN-IP des Tablets angezeigt.
   - Option **„Lokaler Server :8080“** aktiviert lassen und **„Empfang starten“** tippen.
   - Ueber **„Jetson-Befehl kopieren“** erhalten Sie den fertigen Startbefehl mit der richtigen Tablet-IP.
3. Auf dem Jetson im Ordner `jetson/sender` starten (Beispiel mit Tablet-IP `100.x.y.z`):
   ```bash
   GROUND_IP=100.x.y.z RECEIVER_ID=pcB-direct bash start_browser_stream.sh
   ```
   *(Falls auf dem Jetson der Autostart eingerichtet ist, dort einmalig `GROUND_IP` auf die Tablet-IP umstellen.)*

## 3. Feldkarte, Ursprung `(0,0)` & Flugarchiv bedienen

- **Flugarchiv starten**: Sichert alle dekodierten Bilder als PNG + `frames.csv` + Logs + automatische Kartenstaende. Nach der Landung **„Flug beenden & sichern“** tippen und bei Bedarf ueber **„ZIP teilen“** direkt verschicken oder sichern.
- **Kartierung starten**: Baut die Feldkarte im Hintergrund auf (Pinch-to-Zoom & Verschieben auf der Karte, Doppeltipp fuer Vollansicht).
- **Ursprung `(0,0)`**: Button tippen und danach einen markanten Bodenpunkt innerhalb der ersten Aufnahme auf der Karte antippen. Im Tab **Objekte** erscheinen daraufhin alle relativen Zielpositionen `(x [px], y [px])`.

## 4. Eigener Release-Signierschluessel (optional)

Standardmaessig signiert der GitHub-Workflow die Release-APK mit dem Android-Debug-Schluessel, damit sie sofort ohne Zusatzkonfiguration auf jedem Tablet installierbar ist.
Wenn Sie spaeter dauerhafte In-Place-Updates ueber denselben Signierschluessel wuenschen, koennen Sie diese vier GitHub-Repository-Secrets hinterlegen:

- `ANDROID_KEYSTORE_BASE64`
- `ANDROID_KEYSTORE_PASSWORD`
- `ANDROID_KEY_ALIAS`
- `ANDROID_KEY_PASSWORD`

## 5. Lokaler Build (falls Android Studio / JDK 17 vorhanden)

```bash
cd bodenstation/android
gradle testDebugUnitTest assembleRelease
```

Die fertige APK liegt danach unter `app/build/outputs/apk/release/app-release.apk`.
