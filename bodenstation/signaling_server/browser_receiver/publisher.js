/* Browser presentation timestamps are not Jetson capture timestamps. */
class AnalysisPublisher {
  constructor({ video, canvas, send = (message, signal) => fetch('http://127.0.0.1:8082/frame', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(message), signal }),
    encode = (canvas) => new Promise((resolve, reject) => canvas.toBlob(blob => {
      if (!blob) { reject(new Error('Bild konnte nicht kodiert werden.')); return; }
      const reader = new FileReader(); reader.onerror = () => reject(new Error('Bild konnte nicht gelesen werden.'));
      reader.onload = () => resolve(reader.result.split(',')[1]); reader.readAsDataURL(blob);
    }, 'image/jpeg', .8)), now = () => performance.now(),
    makeId = () => crypto.randomUUID(), onStatus = () => {} }) {
    Object.assign(this, { video, canvas, send, encode, now, makeId, onStatus });
    this.enabled = false; this.stream = null; this.generation = 0; this.inFlight = false;
    this.lastSample = -Infinity; this.lastMedia = -1; this.sequence = 0; this.request = null;
  }
  setStream(stream) {
    this.cancel(); this.stream = stream;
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
    if (this.controller) this.controller.abort();
    if (this.request !== null) {
      if (this.video.cancelVideoFrameCallback) this.video.cancelVideoFrameCallback(this.request);
      else cancelAnimationFrame(this.request);
    }
    this.request = null;
  }
  begin() {
    this.streamId = this.makeId(); this.lastSample = -Infinity; this.lastMedia = -1; this.sequence = 0;
    this.onStatus('Analyse bereit: bis zu 5 Browserbilder/s.'); this.schedule();
  }
  schedule() {
    const generation = this.generation;
    const next = (now, metadata) => {
      if (generation !== this.generation || !this.enabled || !this.stream) return;
      this.request = null; this.schedule();
      this.sample(now, metadata || { mediaTime: this.video.currentTime }, generation);
    };
    this.request = this.video.requestVideoFrameCallback ? this.video.requestVideoFrameCallback(next) : requestAnimationFrame(next);
  }
  async sample(now, metadata, generation = this.generation) {
    if (!this.enabled || !this.stream || this.inFlight || now-this.lastSample < 200 ||
        this.video.readyState < 2 || !this.video.videoWidth || !this.video.videoHeight ||
        !Number.isFinite(metadata.mediaTime) || metadata.mediaTime <= this.lastMedia) return;
    this.inFlight = true; this.lastSample = now;
    const streamId = this.streamId, index = this.sequence++;
    const capturedAt = this.now();
    let timeout;
    try {
      const scale = Math.min(1, 640/this.video.videoWidth, 480/this.video.videoHeight);
      this.canvas.width = Math.max(1, Math.round(this.video.videoWidth*scale));
      this.canvas.height = Math.max(1, Math.round(this.video.videoHeight*scale));
      this.canvas.getContext('2d').drawImage(this.video, 0, 0, this.canvas.width, this.canvas.height);
      const jpeg = await this.encode(this.canvas);
      if (generation !== this.generation || !this.enabled || this.now()-capturedAt > 1000) return;
      this.controller = new AbortController();
      timeout = setTimeout(() => this.controller.abort(), 1500);
      const response = await this.send({ stream_id: streamId, frame_index: index,
        media_time_seconds: metadata.mediaTime,
        presented_frames: Number.isInteger(metadata.presentedFrames) ? metadata.presentedFrames : null,
        encode_age_ms: Math.max(0, this.now()-capturedAt), jpeg }, this.controller.signal);
      if (generation !== this.generation || !this.enabled) return;
      if (!response.ok) {
        const detail = await response.json(); throw new Error(detail.error || 'Analyse nimmt keine Bilder an.');
      }
      this.lastMedia = metadata.mediaTime;
      this.onStatus(`An Analyse übergeben: Bild ${index} · bis zu 5 Bilder/s`);
    } catch (error) {
      if (generation === this.generation && this.enabled) {
        this.lastSample = now + 800;
        this.onStatus('Analyse nicht erreichbar oder angehalten. Analysefenster prüfen.');
      }
    } finally {
      clearTimeout(timeout); this.inFlight = false;
    }
  }
}
if (typeof module !== 'undefined') module.exports = { AnalysisPublisher };
if (typeof window !== 'undefined') window.AnalysisPublisher = AnalysisPublisher;
