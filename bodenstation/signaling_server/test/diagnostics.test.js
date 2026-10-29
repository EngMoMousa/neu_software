const assert = require('node:assert/strict');
const { test } = require('node:test');
const { DiagnosticsReporter, browserEnvironmentHint, videoTransportStats, stalledVideoHint } = require('../browser_receiver/diagnostics');
const { AnalysisPublisher } = require('../browser_receiver/publisher');

const snapshot = () => ({ phase: 'sending', visibility: 'visible', webrtc_state: 'connected',
  webrtc_frames_decoded: 40, sent: 12, errors: 0, encode_ms: 3, http_ms: 5 });

test('VS-Code browser hint follows the separate-window workflow without forcing a browser switch', () => {
  const embedded = 'Mozilla/5.0 Code/1.142.0 Chrome/150.0 Electron/43.7.7';
  assert.ok(browserEnvironmentHint(embedded, 'hidden').includes('hidden'));
  assert.ok(browserEnvironmentHint(embedded, 'visible').includes('eigenen Fenster'));
  assert.ok(browserEnvironmentHint(embedded, 'visible').includes('Browser: Open Integrated Browser'));
  assert.ok(!browserEnvironmentHint(embedded, 'visible').includes('Safari'));
  assert.equal(browserEnvironmentHint('Mozilla/5.0 Chrome/150.0 Safari/537.36', 'hidden'), '');
});
test('video transport metrics retain unavailable counters and resolve negotiated codec', () => {
  const reports = new Map([['codec1', { mimeType: 'video/H264' }]]);
  const result = videoTransportStats(reports, { bytesReceived: 1200, packetsReceived: 3, framesDecoded: 2, codecId: 'codec1' });
  assert.equal(result.webrtc_codec, 'video/H264');
  assert.equal(result.webrtc_packets_received, 3);
  assert.equal(result.webrtc_frames_decoded, 2);
  assert.equal(result.webrtc_frames_received, null);
  assert.equal(videoTransportStats(reports, {}).webrtc_frames_decoded, null);
});
test('stalled image messages distinguish incoming video data from missing transport', () => {
  assert.ok(stalledVideoHint(100, 200).includes('Videodaten kommen an'));
  assert.ok(stalledVideoHint(100, 100).includes('Keine neuen Videodaten'));
  assert.ok(stalledVideoHint(100, undefined).includes('keinen Paketfortschritt'));
});

test('independent diagnostic heartbeat sends a snapshot and logs five-second summaries', async () => {
  const received = [], logs = []; let clock = 0;
  const reporter = new DiagnosticsReporter({ snapshot, now: () => clock, onLog: line => logs.push(line),
    send: async value => { received.push(value); return { ok: true }; } });
  await reporter.report(); clock = 1000; await reporter.report(); clock = 5000; await reporter.report();
  assert.equal(received.length, 3);
  assert.equal(logs.length, 2);
  assert.ok(logs[0].includes('dekodiert=40'));
});

test('a blocked diagnostic endpoint does not accumulate requests and can recover', async () => {
  let calls = 0; const logs = [];
  const reporter = new DiagnosticsReporter({ snapshot, timeoutMs: 15, onLog: line => logs.push(line),
    send: () => ++calls === 1 ? new Promise(() => {}) : { ok: true } });
  const pending = reporter.report();
  await reporter.report();
  assert.equal(calls, 1);
  await pending;
  assert.equal(reporter.inFlight, false);
  assert.ok(logs[0].includes('nicht erreichbar'));
  await reporter.report();
  assert.equal(calls, 2);
  assert.ok(logs.some(line => line.includes('wieder erreichbar')));
});

test('HTTP diagnostic rejection is reported without affecting the frame publisher', async () => {
  const logs = [];
  const reporter = new DiagnosticsReporter({ snapshot, onLog: line => logs.push(line), send: () => ({ ok: false, status: 403 }) });
  await reporter.report(); await reporter.report();
  assert.equal(logs.length, 1);
  assert.ok(logs[0].includes('403'));
});

test('publisher counters distinguish clock gating, busy work and successful handoff without image data', async () => {
  let release, clock = 0;
  const publisher = new AnalysisPublisher({ video: { readyState: 2, videoWidth: 640, videoHeight: 480, currentTime: 0,
      requestVideoFrameCallback: () => 1, cancelVideoFrameCallback() {} },
    canvas: { getContext: () => ({ drawImage() {} }) }, now: () => clock, every: () => 1, clearEvery() {},
    makeId: () => 'diagnostic-stream', encode: () => new Promise(resolve => { release = resolve; }), send: async () => ({ ok: true }) });
  publisher.setStream({}); publisher.enable(true);
  const work = publisher.sample(0, { mediaTime: 0 });
  await Promise.resolve();
  await publisher.sample(100, { mediaTime: .1 });
  assert.equal(publisher.diagnostics().phase, 'encoding');
  assert.equal(publisher.diagnostics().skipped_busy, 1);
  release('private-jpeg-payload'); await work;
  clock = 100;
  await publisher.sample(clock, { mediaTime: 0 });
  const report = publisher.diagnostics();
  assert.equal(report.sent, 1);
  assert.equal(report.skipped_media_clock, 1);
  assert.ok(!JSON.stringify(report).includes('private-jpeg-payload'));
  publisher.enable(false);
  assert.equal(publisher.diagnostics().phase, 'off');
});
