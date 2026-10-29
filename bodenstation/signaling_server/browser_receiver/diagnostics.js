/* Independent, bounded heartbeat: a blocked frame must not also hide its diagnostics. */
function browserEnvironmentHint(userAgent, visibility) {
  if (!userAgent.includes('Code/') || !userAgent.includes('Electron/')) return '';
  return 'Diese Empfangsseite läuft im eingebetteten VS-Code-Browser. '+
    (visibility === 'hidden' ? 'Er meldet die Seite gerade als „hidden“ und kann die Bildübergabe drosseln. ' : '')+
    'Für die Liveanalyse zuerst hier „Trennen“ wählen und dann http://127.0.0.1:8081 in einem eigenen Safari- oder Chrome-Fenster öffnen. Dort verbinden und anschließend den Jetson-Sender neu starten.';
}
class DiagnosticsReporter {
  constructor({ snapshot, send = (data, signal) => fetch('http://127.0.0.1:8082/diagnostics', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal }),
    now = () => performance.now(), onLog = () => {}, timeoutMs = 800 }) {
    Object.assign(this, { snapshot, send, now, onLog, timeoutMs });
    this.inFlight = false; this.lastSummary = -Infinity; this.lastError = null;
  }
  async report() {
    if (this.inFlight) return;
    this.inFlight = true;
    const controller = new AbortController();
    let timer;
    try {
      const data = this.snapshot();
      await Promise.race([
        Promise.resolve().then(async () => {
          const response = await this.send(data, controller.signal);
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
        }),
        new Promise((resolve, reject) => { timer = setTimeout(() => {
          reject(new Error('Diagnosekanal antwortet nicht')); controller.abort();
        }, this.timeoutMs); })
      ]);
      if (this.lastError) this.onLog('Diagnosekanal wieder erreichbar.');
      this.lastError = null;
      if (this.now()-this.lastSummary >= 5000) {
        this.onLog(`Analyse-Diagnose: Phase=${data.phase}, sichtbar=${data.visibility}, `+
          `WebRTC=${data.webrtc_state}, dekodiert=${data.webrtc_frames_decoded ?? data.decoded_frames ?? '?'}, `+
          `gesendet=${data.sent}, Fehler=${data.errors}, JPEG=${data.encode_ms ?? '?'} ms, HTTP=${data.http_ms ?? '?'} ms`);
        this.lastSummary = this.now();
      }
    } catch (error) {
      if (error.message !== this.lastError) this.onLog('Analyse-Diagnose nicht erreichbar: '+error.message);
      this.lastError = error.message;
    } finally {
      clearTimeout(timer); this.inFlight = false;
    }
  }
}
if (typeof module !== 'undefined') module.exports = { DiagnosticsReporter, browserEnvironmentHint };
if (typeof window !== 'undefined') Object.assign(window, { DiagnosticsReporter, browserEnvironmentHint });
