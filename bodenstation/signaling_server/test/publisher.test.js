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
    makeId: () => 'test-stream-'+(++ids), encode: async () => 'jpeg-base64',
    send: async message => { sent.push(message); return { ok: true }; }, ...overrides });
  publisher.setStream({ id: 'camera' }); publisher.enable(true);
  return { publisher, sent, canvas };
}
test('browser samples carry media clock and presentation metadata, downscaled without stretching', async () => {
  const { publisher, sent, canvas } = setup();
  await publisher.sample(0, { mediaTime: 12.3, presentedFrames: 74 });
  assert.equal(canvas.width, 640); assert.equal(canvas.height, 360);
  assert.deepEqual(sent[0], { stream_id: 'test-stream-1', frame_index: 0,
    media_time_seconds: 12.3, presented_frames: 74, encode_age_ms: 0, jpeg: 'jpeg-base64' });
  publisher.enable(false);
});
test('five-FPS limit and unchanged browser media time suppress duplicate samples', async () => {
  const { publisher, sent } = setup();
  await publisher.sample(0, { mediaTime: 0 });
  await publisher.sample(100, { mediaTime: .1 });
  await publisher.sample(210, { mediaTime: 0 });
  await publisher.sample(220, { mediaTime: .2 });
  assert.equal(sent.length, 2);
  assert.deepEqual(sent.map(row => row.frame_index), [0, 1]);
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
