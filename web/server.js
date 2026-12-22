// Web 티어: 정적 파일 제공 + /api 를 App 티어로 프록시 (포트 8080)
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = path.dirname(fileURLToPath(import.meta.url));
const PORT = process.env.WEB_PORT || 8080;
const APP = new URL(process.env.APP_URL || 'http://localhost:3000');
const types = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.woff2': 'font/woff2', '.woff': 'font/woff', '.png': 'image/png', '.json': 'application/json',
};
const roots = [
  ['/vendor/', path.join(dir, 'node_modules/three/build')],
  ['/fonts/', path.join(dir, 'node_modules/@fontsource/jua')],
  ['/', path.join(dir, 'public')],
];

// 루트 밖으로 나가는 경로(../)는 거부
function resolveFile(pathname) {
  for (const [prefix, root] of roots) {
    if (!pathname.startsWith(prefix)) continue;
    const rel = pathname.slice(prefix.length) || 'index.html';
    const file = path.resolve(root, rel);
    return file.startsWith(root + path.sep) ? file : null;
  }
  return null;
}

http.createServer((req, res) => {
  let url;
  try { url = new URL(req.url, 'http://x'); url.pathname = decodeURIComponent(url.pathname); } catch { res.writeHead(400); return res.end(); }
  if (url.pathname.startsWith('/api/')) {
    const p = http.request({ host: APP.hostname, port: APP.port, path: req.url, method: req.method, headers: req.headers }, (r) => {
      res.writeHead(r.statusCode, r.headers);
      r.pipe(res);
    });
    p.on('error', () => { res.writeHead(502); res.end('{"error":"App 서버에 연결할 수 없어요."}'); });
    req.pipe(p);
    return;
  }
  const file = resolveFile(url.pathname);
  if (!file) { res.writeHead(404); return res.end('Not found'); }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); return res.end('Not found'); }
    res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream' });
    res.end(data);
  });
}).listen(PORT, () => console.log(`[web] http://localhost:${PORT}`));
