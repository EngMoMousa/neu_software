const el = (name) => document.getElementById(name);
const video = el('video');
const publisher = new AnalysisPublisher({ video, canvas: document.createElement('canvas'),
  onStatus: message => { el('analysis-status').textContent = message; } });
el('analysis-fps').onchange = () => publisher.setTargetFps(Number(el('analysis-fps').value));
el('analysis').onclick = () => {
  publisher.enable(!publisher.enabled);
  el('analysis').textContent = publisher.enabled ? 'Analyse ausschalten' : 'Analyse einschalten';
};
let lastFrames = 0, lastAdvance = 0, previousBytes = 0, previousTime = 0;
function log(message) {
  const lines = el('log').textContent.split('\n').filter(Boolean);
  lines.push(new Date().toLocaleTimeString() + '  ' + message);
  el('log').textContent = lines.slice(-70).join('\n');
}
function status(message) { el('status').textContent = message; log(message); }
function updateBrowserEnvironment() {
  const message = browserEnvironmentHint(navigator.userAgent, document.visibilityState);
  el('browser-environment').textContent = message;
  el('browser-environment').hidden = !message;
}
updateBrowserEnvironment();
let decodedForDiagnostics = null;
let transportForDiagnostics = {};
const session = new ReceiverSession({
  onStatus: status, onLog: log,
  onStream(stream) {
    decodedForDiagnostics = null;
    transportForDiagnostics = {};
    video.srcObject = stream;
    publisher.setStream(stream); el('analysis').disabled = !stream;
    lastFrames = 0; lastAdvance = 0; previousBytes = 0; previousTime = 0;
    el('stats').textContent = 'Noch keine Videobilder'; el('play').hidden = !stream;
    el('placeholder').hidden = false; el('badge').dataset.live = 'false';
    if (stream) video.play().then(() => { el('play').hidden = video.paused; }).catch(() => { el('play').hidden = false; });
  },
  onState(state) {
    const idle = ['disconnected', 'error'].includes(state);
    el('connect').disabled = !idle; el('disconnect').disabled = state === 'disconnected';
    for (const name of ['url', 'sender', 'receiver']) el(name).disabled = !idle;
    el('badge').textContent = { disconnected: 'Getrennt', connecting: 'Verbindet', waiting: 'Wartet auf Jetson', error: 'Unterbrochen' }[state];
    if (idle) el('badge').dataset.live = 'false';
  }
});
// Separate IDs allow local transport QA without taking over pcA or pcB.
const parameters = new URLSearchParams(location.search);
for (const name of ['sender', 'receiver']) if (parameters.has(name)) el(name).value = parameters.get(name);
el('connect').onclick = () => {
  try {
    if (!window.RTCPeerConnection) throw new Error('Dieser Browser unterstützt WebRTC nicht.');
    session.connect(el('url').value.trim(), el('receiver').value.trim(), el('sender').value.trim());
  } catch (error) { status(error.message); }
};
el('disconnect').onclick = () => { session.stop(); status('Empfang beendet.'); };
el('play').onclick = () => video.play().then(() => { el('play').hidden = true; }).catch((error) => status(error.message));
window.addEventListener('beforeunload', () => { publisher.enable(false); session.stop(); });
const diagnostics = new DiagnosticsReporter({ onLog: log, snapshot: () => ({ ...publisher.diagnostics(),
  browser_user_agent: navigator.userAgent.slice(0, 240),
  visibility: document.visibilityState === 'visible' ? 'visible' : 'hidden',
  webrtc_state: session.peer?.connectionState || 'unknown', webrtc_frames_decoded: decodedForDiagnostics,
  ...transportForDiagnostics }) });
setInterval(() => diagnostics.report(), 1000);
document.addEventListener('visibilitychange', () => { updateBrowserEnvironment(); log('Browser sichtbar: '+document.visibilityState); diagnostics.report(); });
for (const event of ['playing', 'pause', 'waiting', 'stalled', 'ended', 'error']) {
  video.addEventListener(event, () => { log('Videoereignis: '+event); diagnostics.report(); });
}
setInterval(async () => {
  const peer = session.peer; if (!peer) return;
  try {
    const reports = await peer.getStats(); if (session.peer !== peer) return;
    for (const row of reports.values()) {
      if (row.type !== 'inbound-rtp' || (row.kind || row.mediaType) !== 'video') continue;
      transportForDiagnostics = videoTransportStats(reports, row);
      decodedForDiagnostics = transportForDiagnostics.webrtc_frames_decoded;
      const quality = video.getVideoPlaybackQuality?.();
      const frames = decodedForDiagnostics ?? (quality ? Math.max(0, quality.totalVideoFrames-quality.droppedVideoFrames) : 0);
      if (frames > lastFrames) {
        lastAdvance = Date.now(); el('placeholder').hidden = true;
        el('badge').textContent = 'Live'; el('badge').dataset.live = 'true';
        el('status').textContent = 'Kamerabilder werden empfangen.';
      } else if (lastAdvance && Date.now()-lastAdvance > 3000) {
        el('badge').textContent = 'Bild steht'; el('badge').dataset.live = 'false';
        el('status').textContent = stalledVideoHint(previousBytes, row.bytesReceived);
        el('play').hidden = false;
      }
      const bitrate = previousTime && row.timestamp > previousTime ? Math.max(0, (row.bytesReceived-previousBytes)*8/(row.timestamp-previousTime)) : 0;
      el('stats').textContent = `${video.videoWidth} × ${video.videoHeight} · ${frames} Bilder dekodiert · ${Math.round(bitrate)} kbit/s`;
      lastFrames = frames; previousBytes = row.bytesReceived; previousTime = row.timestamp;
    }
  } catch (error) { log('Videostatistik: ' + error.message); }
}, 1000);
