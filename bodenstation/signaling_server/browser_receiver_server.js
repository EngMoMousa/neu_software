const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const routes = {
  '/': ['browser_receiver/index.html', 'text/html; charset=utf-8'],
  '/receiver.js': ['browser_receiver/receiver.js', 'text/javascript; charset=utf-8'],
  '/app.js': ['browser_receiver/app.js', 'text/javascript; charset=utf-8'],
  '/publisher.js': ['browser_receiver/publisher.js', 'text/javascript; charset=utf-8'],
  '/diagnostics.js': ['browser_receiver/diagnostics.js', 'text/javascript; charset=utf-8'],
  '/mac-camera': ['browser_receiver/local_camera.html', 'text/html; charset=utf-8'],
  '/local_camera.js': ['browser_receiver/local_camera.js', 'text/javascript; charset=utf-8'],
  '/local_camera_app.js': ['browser_receiver/local_camera_app.js', 'text/javascript; charset=utf-8'],
  '/style.css': ['browser_receiver/style.css', 'text/css; charset=utf-8'],
  '/jetson-start.sh': ['../../jetson/sender/start_browser_stream.sh', 'text/plain; charset=utf-8'],
  '/jetson_sender.py': ['../../jetson/sender/jetson_sender.py', 'text/plain; charset=utf-8'],
  '/jetson_pipeline.py': ['../../jetson/sender/jetson_pipeline.py', 'text/plain; charset=utf-8'],
  '/self-test': ['browser_receiver/self_test.html', 'text/html; charset=utf-8'],
};
const server = http.createServer((request, response) => {
  const pathname = new URL(request.url, 'http://localhost').pathname;
  const route = routes[pathname];
  if (!route || !['GET', 'HEAD'].includes(request.method)) {
    response.writeHead(404); response.end('Not found'); return;
  }
  // Development and Mac-camera test pages are only available on this computer.
  if (['/self-test', '/mac-camera'].includes(pathname) && !['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(request.socket.remoteAddress)) {
    response.writeHead(403); response.end('Local test only'); return;
  }
  fs.readFile(path.join(__dirname, route[0]), (error, data) => {
    if (error) { response.writeHead(500); response.end('File unavailable'); return; }
    response.writeHead(200, { 'Content-Type': route[1], 'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff', 'Content-Length': data.length });
    response.end(request.method === 'HEAD' ? undefined : data);
  });
});
server.on('error', (error) => { console.error('Browser-Empfaenger:', error.message); process.exit(1); });
server.listen(Number(process.env.VIEWER_PORT || 8081), process.env.VIEWER_HOST || '0.0.0.0', () => {
  console.log(`Browser-Empfaenger: http://127.0.0.1:${server.address().port}`);
});
