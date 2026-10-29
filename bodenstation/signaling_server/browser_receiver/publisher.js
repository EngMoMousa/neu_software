/* Browser presentation timestamps are not Jetson capture timestamps. */
class AnalysisPublisher {
  constructor({ video, canvas, send = (message, signal) => fetch('http://127.0.0.1:8082/frame', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(message), signal }),
    encode = (canvas) => {
      const data = canvas.toDataURL('image/jpeg', .8);
      if (!data.startsWith('data:image/jpeg;base64,')) throw new Error('JPEG-Bild konnte nicht erstellt werden.');
      return data.slice(data.indexOf(',')+1);
    }, now = () => performance.now(),
    makeId = () => crypto.randomUUID(), onStatus = () => {}, targetFps = 20,
    encodeTimeoutMs = 400, sendTimeoutMs = 600,
    every = (callback, delay) => setInterval(callback, delay), clearEvery = clearInterval }) {
    Object.assign(this, { video, canvas, send, encode, now, makeId, onStatus, every, clearEvery });
    Object.assign(this, { encodeTimeoutMs, sendTimeoutMs });
    this.enabled = false; this.stream = null; this.generation = 0; this.inFlight = false;
    this.lastSample = -Infinity; this.lastMedia = -1; this.sequence = 0; this.request = null;
    this.setTargetFps(targetFps);
    this.lastReport = -Infinity;
    this.sourceKind = 'live_browser_webrtc';
    this.counters = { sent: 0, errors: 0, skipped_busy: 0, skipped_rate: 0, skipped_not_ready: 0,
      skipped_media_clock: 0, skipped_decoded_static: 0, skipped_no_counter: 0,
      presentation_callbacks: 0, watchdog_ticks: 0 };
  }
  setTargetFps(value) {
    if (!Number.isInteger(value) || value < 1 || value > 30) throw new Error('Analyserate muss zwischen 1 und 30 Bilder/s liegen.');
    this.targetFps = value;
    this.nextSample = -Infinity;
  }
  setStream(stream, sourceKind = 'live_browser_webrtc') {
    if (!['live_browser_webrtc', 'browser_local_camera'].includes(sourceKind)) throw new Error('Unbekannte Bildquelle.');
    this.cancel(); this.stream = stream;
    this.sourceKind = sourceKind;
    if (this.enabled && stream) this.begin();
    else if (this.enabled) this.onStatus('Wartet auf ein neues Livebild.');
  }
  enable(enabled) {
    this.cancel(); this.enabled = enabled;
    if (enabled && this.stream) this.begin();
    else this.onStatus(enabled ? 'Wartet auf Livebild.' : 'Analyse ausgeschaltet.');
  }
  cancel() {
    this.generation++;
    if (this.watchdog !== undefined) this.clearEvery(this.watchdog);
    this.watchdog = undefined;
    if (this.operation) this.operation.controller.abort();
    this.operation = null;
    this.inFlight = false;
    if (this.request !== null) {
      if (this.video.cancelVideoFrameCallback) this.video.cancelVideoFrameCallback(this.request);
      else cancelAnimationFrame(this.request);
    }
    this.request = null;
  }
  begin() {
    this.streamId = this.makeId(); this.lastSample = -Infinity; this.lastMedia = -1; this.sequence = 0;
    this.nextSample = -Infinity;
    this.lastDecoded = null;
    // Compositor callbacks can pause when another window covers the video.
    // Use a separate timer, but only send if the decoded-frame counter advances.
    this.phase = 'waiting'; this.lastSuccessAt = null; this.lastError = null;
    this.watchdog = this.every(() => { this.counters.watchdog_ticks++; this.reportStatus(); return this.sampleDecoded(); }, 20);
    this.lastReport = -Infinity;
    this.onStatus(`Analyse bereit: Ziel ${this.targetFps} Bilder/s.`); this.schedule();
  }
  reportStatus() {
    const now = this.now();
    if (!this.enabled || !this.stream || now-this.lastReport < 500) return;
    this.lastReport = now;
    if (this.lastError) {
      this.onStatus(`Analyse: ${this.lastError} · erneuter Versuch folgt automatisch.`);
    } else if (this.lastSuccessAt !== null && now-this.lastSuccessAt < 800) {
      this.onStatus(`An Analyse übergeben: Bild ${this.lastSuccessIndex} · Ziel ${this.targetFps} Bilder/s`);
    } else if (this.phase === 'encoding') {
      this.onStatus('Bildübergabe: JPEG-Bild wird vorbereitet …');
    } else if (this.phase === 'sending') {
      this.onStatus('Bildübergabe: Antwort der lokalen Analyse steht aus …');
    } else {
      this.onStatus('Bildübergabe wartet auf ein neues Browser-Videobild.');
    }
  }
  bounded(work, milliseconds, operation, message) {
    const signal = operation.controller.signal;
    let timer, abort;
    const deadline = new Promise((resolve, reject) => {
      abort = () => { const error = new Error('Bildübergabe abgebrochen.'); error.name = 'AbortError'; reject(error); };
      signal.addEventListener('abort', abort, { once: true });
      if (signal.aborted) { abort(); return; }
      timer = setTimeout(() => { reject(new Error(message)); operation.controller.abort(); }, milliseconds);
    });
    return Promise.race([Promise.resolve().then(() => {
      if (signal.aborted) { const error = new Error('Bildübergabe abgebrochen.'); error.name = 'AbortError'; throw error; }
      return work();
    }), deadline]).finally(() => {
      clearTimeout(timer); signal.removeEventListener('abort', abort);
    });
  }
  decodedCount() {
    const quality = this.video.getVideoPlaybackQuality?.();
    const count = quality ? quality.totalVideoFrames-quality.droppedVideoFrames : this.video.webkitDecodedFrameCount;
    return Number.isFinite(count) ? count : null;
  }
  sampleDecoded() {
    const count = this.decodedCount();
    if (count === null) { this.counters.skipped_no_counter++; return; }
    if (count <= 0 || (this.lastDecoded !== null && count <= this.lastDecoded)) { this.counters.skipped_decoded_static++; return; }
    return this.sample(this.now(), { mediaTime: this.video.currentTime });
  }
  schedule() {
    const generation = this.generation;
    const next = (now, metadata) => {
      if (generation !== this.generation || !this.enabled || !this.stream) return;
      this.counters.presentation_callbacks++; this.lastCallbackAt = this.now();
      this.lastPresentedMedia = metadata?.mediaTime ?? null;
      this.request = null; this.schedule();
      this.sample(now, metadata || { mediaTime: this.video.currentTime }, generation);
    };
    this.request = this.video.requestVideoFrameCallback ? this.video.requestVideoFrameCallback(next) : requestAnimationFrame(next);
  }
  async sample(now, metadata, generation = this.generation) {
    if (!this.enabled || !this.stream) return;
    if (this.inFlight) { this.counters.skipped_busy++; return; }
    if (now < this.nextSample) { this.counters.skipped_rate++; return; }
    if (this.video.readyState < 2 || !this.video.videoWidth || !this.video.videoHeight) { this.counters.skipped_not_ready++; return; }
    this.lastSampleMedia = metadata.mediaTime;
    if (!Number.isFinite(metadata.mediaTime) || metadata.mediaTime <= this.lastMedia) { this.counters.skipped_media_clock++; return; }
    this.inFlight = true; this.lastSample = now;
    const interval = 1000/this.targetFps;
    this.nextSample = !Number.isFinite(this.nextSample) || now-this.nextSample > interval ? now+interval : this.nextSample+interval;
    this.lastDecoded = this.decodedCount();
    const streamId = this.streamId, index = this.sequence++;
    const capturedAt = this.now();
    const operation = { controller: new AbortController(), started: capturedAt };
    this.operation = operation;
    try {
      const scale = Math.min(1, 640/this.video.videoWidth, 480/this.video.videoHeight);
      const width = Math.max(1, Math.round(this.video.videoWidth*scale));
      const height = Math.max(1, Math.round(this.video.videoHeight*scale));
      if (this.canvas.width !== width) this.canvas.width = width;
      if (this.canvas.height !== height) this.canvas.height = height;
      this.canvas.getContext('2d').drawImage(this.video, 0, 0, this.canvas.width, this.canvas.height);
      this.phase = 'encoding';
      const jpeg = await this.bounded(() => this.encode(this.canvas), this.encodeTimeoutMs, operation,
        'JPEG-Vorbereitung hat zu lange gedauert');
      this.lastEncodeMs = this.now()-capturedAt;
      if (generation !== this.generation || !this.enabled || this.now()-capturedAt > 1000) return;
      this.phase = 'sending';
      const sendStarted = this.now();
      const message = { stream_id: streamId, frame_index: index,
        source_kind: this.sourceKind,
        media_time_seconds: metadata.mediaTime,
        presented_frames: Number.isInteger(metadata.presentedFrames) ? metadata.presentedFrames : null,
        encode_age_ms: Math.max(0, this.now()-capturedAt), jpeg };
      await this.bounded(async () => {
        const result = await this.send(message, operation.controller.signal);
        if (!result.ok) {
          const detail = await result.json(); throw new Error(detail.error || 'Analyse nimmt keine Bilder an.');
        }
        return result;
      }, this.sendTimeoutMs, operation, 'Lokale Analyse antwortet nicht rechtzeitig');
      this.lastHttpMs = this.now()-sendStarted;
      if (generation !== this.generation || !this.enabled) return;
      this.lastMedia = metadata.mediaTime;
      this.lastSuccessAt = this.now(); this.lastSuccessIndex = index; this.lastError = null;
      this.counters.sent++;
      this.phase = 'waiting'; this.reportStatus();
    } catch (error) {
      if (generation === this.generation && this.enabled) {
        this.counters.errors++;
        this.nextSample = this.now()+200;
        this.lastError = error.message; this.lastReport = -Infinity; this.phase = 'waiting';
        this.reportStatus();
      }
    } finally {
      if (this.operation === operation) { this.operation = null; this.inFlight = false; this.phase = 'waiting'; }
    }
  }
  diagnostics() {
    const now = this.now();
    const number = value => Number.isFinite(value) && value >= 0 ? value : null;
    const age = value => value === undefined || value === null ? null : Math.max(0, now-value);
    return { schema_version: 1, source_kind: this.sourceKind, stream_id: this.streamId || null, enabled: this.enabled,
      phase: this.enabled ? this.phase || 'waiting' : 'off', ...this.counters,
      target_fps: this.targetFps, sampled: this.sequence,
      video_paused: !!this.video.paused, video_ready_state: number(this.video.readyState),
      video_width: number(this.video.videoWidth), video_height: number(this.video.videoHeight),
      frame_callback_api: this.video.requestVideoFrameCallback ? 'rvfc' : 'raf',
      decode_counter_api: this.video.getVideoPlaybackQuality ? 'quality' : 'webkitDecodedFrameCount' in this.video ? 'webkit' : 'none',
      decoded_frames: number(this.decodedCount()), media_time_seconds: number(this.video.currentTime),
      last_sent_media_time_seconds: number(this.lastMedia), last_sample_media_time_seconds: number(this.lastSampleMedia),
      last_presented_media_time_seconds: number(this.lastPresentedMedia),
      last_success_age_ms: age(this.lastSuccessAt), last_callback_age_ms: age(this.lastCallbackAt),
      in_flight_age_ms: this.operation ? age(this.operation.started) : null,
      encode_ms: number(this.lastEncodeMs), http_ms: number(this.lastHttpMs),
      last_error: this.lastError ? String(this.lastError).slice(0, 240) : null };
  }
}
if (typeof module !== 'undefined') module.exports = { AnalysisPublisher };
if (typeof window !== 'undefined') window.AnalysisPublisher = AnalysisPublisher;
