/* Independent, bounded heartbeat: a blocked frame must not also hide its diagnostics. */
function browserEnvironmentHint(userAgent, visibility) {
  if (!userAgent.includes('Code/') || !userAgent.includes('Electron/')) return '';
  return 'Diese Empfangsseite läuft im eingebetteten VS-Code-Browser. '+
    (visibility === 'hidden' ? 'Er meldet die Seite gerade als „hidden“ und kann die Bildübergabe drosseln. ' : '')+
    'Für diesen Projektaufbau den integrierten VS-Code-Browser in einem eigenen Fenster neben der Liveanalyse sichtbar lassen. '+
    'Das Projekt öffnet neue Browserseiten in einem eigenen Fenster; dafür „Browser: Open Integrated Browser“ verwenden. '+
    'Das Fenster offen und die Empfangsseite aktiv lassen.';
}
function videoTransportStats(reports, row) {
  const number = value => Number.isFinite(value) && value >= 0 ? value : null;
  return { webrtc_frames_decoded: number(row.framesDecoded),
    webrtc_bytes_received: number(row.bytesReceived), webrtc_packets_received: number(row.packetsReceived),
    webrtc_frames_received: number(row.framesReceived), webrtc_frames_dropped: number(row.framesDropped),
    webrtc_key_frames_decoded: number(row.keyFramesDecoded), webrtc_nack_count: number(row.nackCount),
    webrtc_pli_count: number(row.pliCount), webrtc_codec: reports.get(row.codecId)?.mimeType || null };
}
function stalledVideoHint(previousBytes, bytesReceived) {
  if (!Number.isFinite(bytesReceived) || !Number.isFinite(previousBytes))
    return 'Keine neuen dekodierten Bilder; der Browser liefert keinen Paketfortschritt.';
  return bytesReceived > previousBytes ?
    'Videodaten kommen an, aber es werden keine neuen Bilder dekodiert. Paket- und Decoderzähler im Protokoll prüfen.' :
    'Keine neuen Videodaten empfangen. Sender und Videoverbindung prüfen.';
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
        this.onLog(`Analyse-Diagnose: Quelle=${data.source_kind || 'live_browser_webrtc'}, Phase=${data.phase}, sichtbar=${data.visibility}, `+
          `WebRTC=${data.webrtc_state}, dekodiert=${data.webrtc_frames_decoded ?? data.decoded_frames ?? '?'}, `+
          `gesendet=${data.sent}, Fehler=${data.errors}, JPEG=${data.encode_ms ?? '?'} ms, HTTP=${data.http_ms ?? '?'} ms`);
        if (data.webrtc_bytes_received !== undefined) this.onLog(`Videotransport: Bytes=${data.webrtc_bytes_received ?? '?'}, `+
          `Pakete=${data.webrtc_packets_received ?? '?'}, Frames=${data.webrtc_frames_received ?? '?'}, `+
          `Keyframes=${data.webrtc_key_frames_decoded ?? '?'}, NACK=${data.webrtc_nack_count ?? '?'}, `+
          `PLI=${data.webrtc_pli_count ?? '?'}, Codec=${data.webrtc_codec ?? '?'}`);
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
if (typeof module !== 'undefined') module.exports = { DiagnosticsReporter, browserEnvironmentHint, videoTransportStats, stalledVideoHint };
if (typeof window !== 'undefined') Object.assign(window, { DiagnosticsReporter, browserEnvironmentHint, videoTransportStats, stalledVideoHint });
