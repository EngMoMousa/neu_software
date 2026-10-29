const assert = require('node:assert/strict');
const { test } = require('node:test');
const { AnalysisPublisher } = require('../browser_receiver/publisher');

function setup(overrides = {}) {
  const sent = [];
  let ids = 0;
  const video = { readyState: 2, videoWidth: 1280, videoHeight: 720,
    requestVideoFrameCallback: () => 1, cancelVideoFrameCallback: () => {} };
  const canvas = { getContext: () => ({ drawImage() {} }) };
  const publisher = new AnalysisPublisher({ video, canvas, now: () => 1000,
    every: () => 1, clearEvery: () => {},
    makeId: () => 'test-stream-'+(++ids), encode: async () => 'jpeg-base64',
    send: async message => { sent.push(message); return { ok: true }; }, ...overrides });
  publisher.setStream({ id: 'camera' }); publisher.enable(true);
  return { publisher, sent, canvas };
}
test('browser samples carry media clock and presentation metadata, downscaled without stretching', async () => {
  const { publisher, sent, canvas } = setup();
  await publisher.sample(0, { mediaTime: 12.3, presentedFrames: 74 });
  assert.equal(canvas.width, 640); assert.equal(canvas.height, 360);
  assert.deepEqual(sent[0], { stream_id: 'test-stream-1', frame_index: 0, source_kind: 'live_browser_webrtc',
    media_time_seconds: 12.3, presented_frames: 74, encode_age_ms: 0, jpeg: 'jpeg-base64' });
  publisher.enable(false);
});
test('five-FPS limit and unchanged browser media time suppress duplicate samples', async () => {
  const { publisher, sent } = setup({ targetFps: 5 });
  await publisher.sample(0, { mediaTime: 0 });
  await publisher.sample(100, { mediaTime: .1 });
  await publisher.sample(210, { mediaTime: 0 });
  await publisher.sample(220, { mediaTime: .2 });
  assert.equal(sent.length, 2);
  assert.deepEqual(sent.map(row => row.frame_index), [0, 1]);
  publisher.enable(false);
});
test('default 20-FPS cadence uses a 30-FPS source without falling back to 15 FPS', async () => {
  const { publisher, sent } = setup();
  for (let i = 0; i < 30; i++) await publisher.sample(i*1000/30, { mediaTime: i/30 });
  assert.equal(sent.length, 20);
  assert.ok(sent.length > 5);
  publisher.enable(false);
});
test('rate changes apply without resetting the stream, and invalid rates are rejected', async () => {
  const { publisher, sent } = setup();
  await publisher.sample(0, { mediaTime: 0 });
  publisher.setTargetFps(10);
  for (let i = 1; i <= 10; i++) await publisher.sample(i*50, { mediaTime: i*.05 });
  assert.equal(sent.length, 6);
  assert.equal(new Set(sent.map(row => row.stream_id)).size, 1);
  for (const rate of [0, 31, 10.5, NaN]) assert.throws(() => publisher.setTargetFps(rate));
  publisher.enable(false);
});
test('only one frame is encoded at a time and disabling analysis discards pending work', async () => {
  let release;
  const { publisher, sent } = setup({ encode: () => new Promise(resolve => { release = resolve; }) });
  const pending = publisher.sample(0, { mediaTime: 0 });
  await publisher.sample(300, { mediaTime: .3 });
  publisher.enable(false);
  release('delayed-jpeg'); await pending;
  assert.equal(sent.length, 0); assert.equal(publisher.inFlight, false);
});
test('new camera stream restarts sample counter under a distinct stream ID', async () => {
  const { publisher, sent } = setup();
  await publisher.sample(0, { mediaTime: 10 });
  publisher.setStream({ id: 'new-camera' });
  await publisher.sample(250, { mediaTime: 0 });
  assert.deepEqual(sent.map(row => row.stream_id), ['test-stream-1', 'test-stream-2']);
  assert.deepEqual(sent.map(row => row.frame_index), [0, 0]);
  publisher.enable(false);
});
test('frames delayed in JPEG encoding are dropped before transport', async () => {
  let clock = 1000;
  const { publisher, sent } = setup({ now: () => clock,
    encode: async () => { clock = 2101; return 'old-jpeg'; } });
  await publisher.sample(0, { mediaTime: 0 });
  assert.equal(sent.length, 0);
  publisher.enable(false);
});
test('timer transfers newly decoded frames when compositor callbacks stop, without resending a frozen frame', async () => {
  let callback, frames = 10, clock = 1000, cleared = 0;
  const { publisher, sent } = setup({ now: () => clock,
    every: fn => { callback = fn; return 17; }, clearEvery: id => { assert.equal(id, 17); cleared++; } });
  publisher.video.currentTime = 1;
  publisher.video.getVideoPlaybackQuality = () => ({ totalVideoFrames: frames, droppedVideoFrames: 0 });
  await callback();
  clock += 250; publisher.video.currentTime = 1.25;
  await callback();
  assert.equal(sent.length, 1, 'an advancing playback clock alone is not a new frame');
  frames++; clock += 250; publisher.video.currentTime = 1.5;
  await callback();
  assert.equal(sent.length, 2);
  publisher.enable(false);
  assert.equal(cleared, 1);
  frames++; clock += 250; await callback();
  assert.equal(sent.length, 2);
});
test('compositor and timer share rate limit and decoded-frame deduplication', async () => {
  const { publisher, sent } = setup();
  publisher.video.currentTime = 1;
  publisher.video.getVideoPlaybackQuality = () => ({ totalVideoFrames: 10, droppedVideoFrames: 1 });
  await publisher.sample(1000, { mediaTime: 1 });
  publisher.video.currentTime = 1.5;
  await publisher.sampleDecoded();
  assert.equal(sent.length, 1);
  publisher.enable(false);
});
test('HTTP rejection is shown with the bridge reason and a subsequent new frame can recover', async () => {
  const statuses = []; let calls = 0, clock = 0;
  const { publisher } = setup({ now: () => clock, onStatus: message => statuses.push(message),
    send: async () => ++calls === 1 ? { ok: false, json: async () => ({ error: 'Analyse wurde angehalten.' }) } : { ok: true } });
  await publisher.sample(0, { mediaTime: 0 });
  assert.ok(statuses.at(-1).includes('Analyse wurde angehalten.'));
  clock = 1001;
  await publisher.sample(1001, { mediaTime: 1 });
  assert.equal(calls, 2);
  publisher.enable(false);
});
test('default JPEG path does not wait for toBlob or FileReader callbacks', async () => {
  const { publisher, sent, canvas } = setup({ encode: undefined });
  canvas.toDataURL = (type, quality) => { assert.equal(type, 'image/jpeg'); assert.equal(quality, .8); return 'data:image/jpeg;base64,actual-jpeg'; };
  await publisher.sample(0, { mediaTime: 0 });
  assert.equal(sent[0].jpeg, 'actual-jpeg');
  publisher.enable(false);
});
test('an encoder promise that never resolves cannot block subsequent frames', async () => {
  let clock = 1000, attempts = 0, release;
  const statuses = [];
  const { publisher, sent } = setup({ now: () => clock, encodeTimeoutMs: 15,
    onStatus: status => statuses.push(status),
    encode: () => ++attempts === 1 ? new Promise(resolve => { release = resolve; }) : 'new-jpeg' });
  await publisher.sample(clock, { mediaTime: 1 });
  assert.equal(publisher.inFlight, false);
  assert.ok(statuses.at(-1).includes('JPEG-Vorbereitung'));
  clock += 250;
  await publisher.sample(clock, { mediaTime: 1.25 });
  assert.equal(sent.length, 1);
  assert.equal(sent[0].jpeg, 'new-jpeg');
  release('expired-jpeg'); await Promise.resolve();
  assert.equal(sent.length, 1);
  publisher.enable(false);
});
test('a stalled transport is aborted and retried without holding the in-flight slot', async () => {
  let clock = 1000, attempts = 0, firstSignal;
  const { publisher } = setup({ now: () => clock, sendTimeoutMs: 15,
    send: (message, signal) => { attempts++; if (attempts > 1) return { ok: true }; firstSignal = signal; return new Promise(() => {}); } });
  await publisher.sample(clock, { mediaTime: 1 });
  assert.equal(firstSignal.aborted, true);
  assert.equal(publisher.inFlight, false);
  clock += 250;
  await publisher.sample(clock, { mediaTime: 1.25 });
  assert.equal(attempts, 2);
  publisher.enable(false);
});
test('disable and immediate re-enable isolate old pending work from the new stream', async () => {
  const releases = [];
  const { publisher, sent } = setup({ encode: () => new Promise(resolve => releases.push(resolve)) });
  const previous = publisher.sample(0, { mediaTime: 0 });
  await Promise.resolve();
  publisher.enable(false); publisher.enable(true);
  const current = publisher.sample(1000, { mediaTime: 1 });
  await Promise.resolve();
  await previous;
  assert.equal(publisher.inFlight, true);
  releases[1]('current-jpeg'); await current;
  releases[0]('old-jpeg'); await Promise.resolve();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].stream_id, 'test-stream-2');
  publisher.enable(false);
});
test('watchdog status identifies the stage even if video presentation callbacks stop', async () => {
  let clock = 1000, release, callback;
  const statuses = [];
  const { publisher } = setup({ now: () => clock, onStatus: value => statuses.push(value),
    every: fn => { callback = fn; return 1; }, encode: () => new Promise(resolve => { release = resolve; }) });
  const pending = publisher.sample(clock, { mediaTime: 1 });
  await Promise.resolve();
  clock += 550; callback();
  assert.ok(statuses.at(-1).includes('JPEG-Bild wird vorbereitet'));
  release('jpeg'); await pending;
  publisher.enable(false);
});
