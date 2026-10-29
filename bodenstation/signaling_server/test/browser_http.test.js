const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');
const { test } = require('node:test');

test('browser viewer serves only receiver assets and the explicit public Jetson starter sources', { timeout: 10000 }, async (t) => {
  const processHandle = spawn(process.execPath, [path.join(__dirname, '..', 'browser_receiver_server.js')], {
    env: { ...process.env, VIEWER_HOST: '127.0.0.1', VIEWER_PORT: '0' }, stdio: ['ignore', 'pipe', 'pipe'] });
  t.after(async () => {
    if (processHandle.exitCode === null && processHandle.signalCode === null) {
      const exited = once(processHandle, 'exit'); processHandle.kill(); await exited;
    }
  });
  const base = await new Promise((resolve, reject) => {
    let output = '';
    const timer = setTimeout(() => reject(new Error('Viewer startup timed out')), 5000);
    processHandle.once('error', (error) => { clearTimeout(timer); reject(error); });
    processHandle.stdout.on('data', (data) => {
      output += data;
      const found = output.match(/http:\/\/127\.0\.0\.1:\d+/);
      if (found) { clearTimeout(timer); resolve(found[0]); }
    });
  });
  for (const [route, expected] of [['/', 'Jetson Livebild'], ['/receiver.js', 'ReceiverSession'],
      ['/publisher.js', 'AnalysisPublisher'], ['/diagnostics.js', 'DiagnosticsReporter'],
      ['/mac-camera', 'Mac-Kamera'], ['/local_camera.js', 'LocalCameraSession'], ['/local_camera_app.js', 'LOCAL_CAMERA_SOURCE'],
      ['/jetson-start.sh', '640x480'], ['/jetson_sender.py', 'build_pipeline'], ['/jetson_pipeline.py', 'format={args.raw_format}']]) {
    const response = await fetch(base + route);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('cache-control'), 'no-store');
    assert.ok((await response.text()).includes(expected));
  }
  assert.equal((await fetch(base+'/../../package.json')).status, 404);
  assert.equal((await fetch(base+'/connection_config.json')).status, 404);
  assert.equal((await fetch(base+'/', { method: 'POST' })).status, 404);
});
