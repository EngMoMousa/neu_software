const el = id => document.getElementById(id);
const video = el('video');
function log(message) {
  const lines = el('log').textContent.split('\n').filter(Boolean);
  lines.push(new Date().toLocaleTimeString()+'  '+message);
  el('log').textContent = lines.slice(-100).join('\n');
}
function status(message) { el('status').textContent = message; log(message); }
const publisher = new AnalysisPublisher({ video, canvas: document.createElement('canvas'),
  onStatus: message => { el('analysis-status').textContent = message; } });
let previousFrames = 0, lastAdvance = 0;
const camera = new LocalCameraSession({ onStatus: status,
  onStream(stream) {
    publisher.enable(false); el('analysis').textContent = 'Analyse einschalten';
    video.srcObject = stream; publisher.setStream(stream, LOCAL_CAMERA_SOURCE);
    el('analysis').disabled = !stream; el('play').hidden = !stream;
    el('placeholder').hidden = false; el('badge').dataset.live = 'false';
    previousFrames = 0; lastAdvance = 0;
    if (stream) video.play().then(() => { el('play').hidden = video.paused; }).catch(() => { el('play').hidden = false; });
  },
  onState(state) {
    el('connect').disabled = state === 'connecting' || state === 'connected';
    el('disconnect').disabled = state === 'disconnected' || state === 'error';
    el('badge').textContent = { disconnected: 'Kamera aus', connecting: 'Freigabe ausstehend', connected: 'Kamera bereit', error: 'Kamera nicht verfügbar' }[state];
  }
});
el('connect').onclick = () => camera.start();
el('disconnect').onclick = () => { camera.stop(); status('Mac-Kamera beendet.'); };
el('play').onclick = () => video.play().then(() => { el('play').hidden = video.paused; }).catch(error => status(error.message));
el('analysis-fps').onchange = () => publisher.setTargetFps(Number(el('analysis-fps').value));
el('analysis').onclick = async () => {
  if (publisher.enabled) {
    publisher.enable(false); el('analysis').textContent = 'Analyse einschalten'; return;
  }
  const requestedStream = camera.stream;
  if (!requestedStream) return;
  el('analysis').disabled = true;
  try {
    await ensureLocalAnalysis();
    if (camera.stream !== requestedStream) return;
    publisher.enable(true); el('analysis').textContent = 'Analyse ausschalten';
  } catch (error) { el('analysis-status').textContent = error.message; log(error.message); }
  finally { el('analysis').disabled = !camera.stream; }
};
const diagnostics = new DiagnosticsReporter({ onLog: log, snapshot: () => ({ ...publisher.diagnostics(),
  source_kind: LOCAL_CAMERA_SOURCE, browser_user_agent: navigator.userAgent.slice(0, 240),
  visibility: document.visibilityState === 'visible' ? 'visible' : 'hidden',
  webrtc_state: 'unknown', webrtc_frames_decoded: null }) });
function environment() {
  const text = browserEnvironmentHint(navigator.userAgent, document.visibilityState);
  el('browser-environment').textContent = text; el('browser-environment').hidden = !text;
}
environment();
document.addEventListener('visibilitychange', () => { environment(); diagnostics.report(); });
setInterval(() => {
  diagnostics.report();
  if (!camera.stream) return;
  const quality = video.getVideoPlaybackQuality?.();
  const frames = quality ? Math.max(0, quality.totalVideoFrames-quality.droppedVideoFrames) : null;
  if (frames !== null && frames > previousFrames) {
    lastAdvance = Date.now(); el('placeholder').hidden = true;
    el('badge').textContent = 'Lokale Kamera live'; el('badge').dataset.live = 'true';
  } else if (lastAdvance && Date.now()-lastAdvance > 3000) {
    el('badge').textContent = 'Bild steht'; el('badge').dataset.live = 'false';
  } else if (frames === null && video.readyState >= 2) {
    el('placeholder').hidden = true;
    el('badge').textContent = 'Kameravorschau'; el('badge').dataset.live = 'false';
  }
  previousFrames = frames || 0;
  const label = camera.stream.getVideoTracks()[0]?.label || 'Mac-Kamera';
  el('stats').textContent = `${label} · ${video.videoWidth} × ${video.videoHeight} · ${frames ?? '?'} dargestellte Bilder`;
}, 1000);
for (const event of ['playing', 'pause', 'waiting', 'stalled', 'error']) video.addEventListener(event, () => log('Lokale Kamera: '+event));
window.addEventListener('beforeunload', () => { publisher.enable(false); camera.stop(); });
