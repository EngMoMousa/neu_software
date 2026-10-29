const LOCAL_CAMERA_SOURCE = 'browser_local_camera';

function cameraErrorMessage(error) {
  const messages = {
    NotAllowedError: 'Kamerazugriff nicht erlaubt. Im Browser und in macOS unter Datenschutz & Sicherheit → Kamera freigeben.',
    NotFoundError: 'Keine Kamera gefunden. Mac-Kamera beziehungsweise angeschlossene Webcam prüfen.',
    NotReadableError: 'Kamera konnte nicht geöffnet werden. Andere Kamera-Apps schließen und erneut starten.',
    OverconstrainedError: 'Die Kamera unterstützt die angefragten Einstellungen nicht.',
    SecurityError: 'Kamerazugriff ist hier gesperrt. Die lokale Seite über http://127.0.0.1:8081/mac-camera öffnen.'
  };
  return messages[error.name] || error.message || 'Mac-Kamera konnte nicht gestartet werden.';
}

class LocalCameraSession {
  constructor({ getUserMedia = constraints => {
    if (!globalThis.navigator?.mediaDevices?.getUserMedia)
      throw new Error('Dieser Browser erlaubt hier keinen Kamerazugriff. Die Seite im integrierten Browser über localhost öffnen.');
    return navigator.mediaDevices.getUserMedia(constraints);
  }, onStream = () => {}, onStatus = () => {}, onState = () => {} } = {}) {
    Object.assign(this, { getUserMedia, onStream, onStatus, onState });
    this.generation = 0; this.stream = null;
  }
  async start() {
    this.stop();
    const generation = this.generation;
    this.onState('connecting');
    this.onStatus('Mac-Kamera wird angefragt. Kamerazugriff im Browser erlauben.');
    try {
      const stream = await this.getUserMedia({ audio: false, video: {
        width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 }, facingMode: 'user'
      } });
      if (generation !== this.generation) { stream.getTracks().forEach(track => track.stop()); return; }
      if (!stream.getVideoTracks().length || stream.getVideoTracks().every(track => track.readyState === 'ended')) {
        stream.getTracks().forEach(track => track.stop());
        throw new Error('Die Kamera liefert keinen aktiven Videotrack.');
      }
      this.stream = stream;
      for (const track of stream.getVideoTracks()) track.onended = () => {
        if (this.stream !== stream) return;
        this.stop(); this.onStatus('Mac-Kamera wurde getrennt oder die Freigabe beendet.');
      };
      this.onStream(stream);
      this.onState('connected');
      this.onStatus('Mac-Kamera geöffnet. Als Nächstes Analyse einschalten.');
    } catch (error) {
      if (generation !== this.generation) return;
      this.onStream(null); this.onState('error'); this.onStatus(cameraErrorMessage(error));
    }
  }
  stop() {
    this.generation++;
    if (this.stream) {
      for (const track of this.stream.getTracks()) { track.onended = null; track.stop(); }
      this.stream = null;
    }
    this.onStream(null); this.onState('disconnected');
  }
}

async function ensureLocalAnalysis(fetchHealth = signal => fetch('http://127.0.0.1:8082/health', { signal }), timeoutMs = 1500) {
  const controller = new AbortController(); let timer;
  try {
    await Promise.race([
      Promise.resolve().then(async () => {
        let response;
        try { response = await fetchHealth(controller.signal); }
        catch (_) { throw new Error('Liveanalyse ist nicht erreichbar. Auf dem Mac start_live_analysis.sh starten.'); }
        if (!response.ok) throw new Error('Liveanalyse antwortet nicht korrekt. Analysefenster prüfen.');
        const status = await response.json();
        if (status.input_mode === 'mac-camera')
          throw new Error('Die Analyse verwendet bereits die direkte Mac-Kamera. Browserkamera stoppen und im Analysefenster weiterarbeiten.');
        if (!status.supported_sources?.includes(LOCAL_CAMERA_SOURCE))
          throw new Error('Bitte das Analysefenster mit der neuen Version neu starten. Dieser Stand kennt den lokalen Kameratest noch nicht.');
        if (!status.enabled) throw new Error('Die Liveanalyse ist angehalten. Im Analysefenster Analyse starten wählen.');
      }),
      new Promise((resolve, reject) => { timer = setTimeout(() => {
        reject(new Error('Liveanalyse antwortet nicht rechtzeitig. Analysefenster starten oder prüfen.')); controller.abort();
      }, timeoutMs); })
    ]);
  } finally { clearTimeout(timer); }
}

if (typeof module !== 'undefined') module.exports = { LocalCameraSession, LOCAL_CAMERA_SOURCE, ensureLocalAnalysis, cameraErrorMessage };
if (typeof window !== 'undefined') Object.assign(window, { LocalCameraSession, LOCAL_CAMERA_SOURCE, ensureLocalAnalysis });
