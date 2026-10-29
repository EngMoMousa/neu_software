const assert = require('node:assert/strict');
const { test } = require('node:test');
const { LocalCameraSession, LOCAL_CAMERA_SOURCE, ensureLocalAnalysis } = require('../browser_receiver/local_camera');
const { AnalysisPublisher } = require('../browser_receiver/publisher');

function fakeStream() {
  const track = { readyState: 'live', stopped: 0, stop() { this.stopped++; this.readyState = 'ended'; } };
  return { track, getTracks: () => [track], getVideoTracks: () => [track] };
}
test('local camera is only requested on start, as video without microphone or WebSocket', async () => {
  const camera = fakeStream(), outputs = [], states = []; let constraints;
  const session = new LocalCameraSession({ getUserMedia: async value => { constraints = value; return camera; },
    onStream: stream => outputs.push(stream), onState: state => states.push(state) });
  assert.equal(constraints, undefined);
  await session.start();
  assert.equal(constraints.audio, false);
  assert.equal(constraints.video.width.ideal, 640);
  assert.equal(outputs.at(-1), camera);
  assert.equal(states.at(-1), 'connected');
  session.stop();
  assert.equal(camera.track.stopped, 1);
  assert.equal(outputs.at(-1), null);
});
test('stopping while permission is pending releases a late camera grant', async () => {
  const camera = fakeStream(), outputs = []; let release;
  const session = new LocalCameraSession({ getUserMedia: () => new Promise(resolve => { release = resolve; }),
    onStream: stream => outputs.push(stream) });
  const pending = session.start();
  session.stop(); release(camera); await pending;
  assert.equal(camera.track.stopped, 1);
  assert.ok(!outputs.includes(camera));
});
test('a previous permission result cannot replace a newly started camera', async () => {
  const old = fakeStream(), current = fakeStream(), releases = [], outputs = [];
  const session = new LocalCameraSession({ getUserMedia: () => new Promise(resolve => releases.push(resolve)),
    onStream: stream => outputs.push(stream) });
  const one = session.start(), two = session.start();
  releases[1](current); await two;
  releases[0](old); await one;
  assert.equal(old.track.stopped, 1);
  assert.equal(session.stream, current);
  assert.equal(outputs.at(-1), current);
  session.stop();
});
test('ending or revoking the camera track releases the stream and reports it', async () => {
  const camera = fakeStream(), messages = [];
  const session = new LocalCameraSession({ getUserMedia: async () => camera, onStatus: text => messages.push(text) });
  await session.start();
  camera.track.onended();
  assert.equal(session.stream, null);
  assert.equal(camera.track.stopped, 1);
  assert.ok(messages.at(-1).includes('Freigabe beendet'));
});
test('denied permission is explained, and does not leave an active camera', async () => {
  const messages = [], states = [];
  const session = new LocalCameraSession({ getUserMedia: async () => { const error = new Error(); error.name = 'NotAllowedError'; throw error; },
    onStatus: text => messages.push(text), onState: state => states.push(state) });
  await session.start();
  assert.equal(session.stream, null);
  assert.equal(states.at(-1), 'error');
  assert.ok(messages.at(-1).includes('macOS'));
});
test('analysis capability check rejects old servers before locally captured images can be mislabeled', async () => {
  await assert.rejects(ensureLocalAnalysis(async () => ({ ok: true, json: async () => ({ enabled: true }) })), /neuen Version/);
  await ensureLocalAnalysis(async () => ({ ok: true, json: async () => ({ enabled: true, supported_sources: [LOCAL_CAMERA_SOURCE] }) }));
  await assert.rejects(ensureLocalAnalysis(async () => ({ ok: true, json: async () => ({ enabled: false, supported_sources: [LOCAL_CAMERA_SOURCE] }) })), /angehalten/);
});
test('missing or unresponsive analysis returns an actionable error instead of waiting indefinitely', async () => {
  await assert.rejects(ensureLocalAnalysis(async () => { throw new Error('connection refused'); }), /start_live_analysis/);
  let signal;
  await assert.rejects(ensureLocalAnalysis(value => { signal = value; return new Promise(() => {}); }, 15), /rechtzeitig/);
  assert.equal(signal.aborted, true);
});
test('the existing publisher marks local frames and diagnostics as local-camera input', async () => {
  const sent = [];
  const publisher = new AnalysisPublisher({ video: { readyState: 2, videoWidth: 640, videoHeight: 480,
      requestVideoFrameCallback: () => 1, cancelVideoFrameCallback() {} },
    canvas: { getContext: () => ({ drawImage() {} }) }, encode: () => 'jpeg', now: () => 1000,
    every: () => 1, clearEvery() {}, makeId: () => 'local-test-stream', send: async data => { sent.push(data); return { ok: true }; } });
  publisher.setStream(fakeStream(), LOCAL_CAMERA_SOURCE); publisher.enable(true);
  await publisher.sample(1000, { mediaTime: 0 });
  assert.equal(sent[0].source_kind, LOCAL_CAMERA_SOURCE);
  assert.equal(publisher.diagnostics().source_kind, LOCAL_CAMERA_SOURCE);
  assert.throws(() => publisher.setStream({}, 'unknown-source'));
  publisher.enable(false);
});
