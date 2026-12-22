// DB 티어: SQLite 파일을 HTTP로 감싼 독립 데이터 서비스 (포트 4000)
// App 티어만 이 서버에 접근한다.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { DatabaseSync } from 'node:sqlite';

const dir = path.dirname(fileURLToPath(import.meta.url));
const PORT = process.env.DB_PORT || 4000;
fs.mkdirSync(path.join(dir, 'data'), { recursive: true });
const db = new DatabaseSync(path.join(dir, 'data', 'game.db'));

db.exec(`
CREATE TABLE IF NOT EXISTS players (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nickname TEXT NOT NULL UNIQUE COLLATE NOCASE,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS scores (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  player_id INTEGER NOT NULL REFERENCES players(id),
  shot1 INTEGER, shot2 INTEGER, shot3 INTEGER,
  total INTEGER NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS taunts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tier TEXT NOT NULL,
  text TEXT NOT NULL UNIQUE
);
`);

// 도발 대사는 미리 생성된 목록을 DB에 적재한다. (이미 있는 대사는 건너뜀)
{
  const seed = JSON.parse(fs.readFileSync(path.join(dir, 'taunts.json'), 'utf8'));
  const ins = db.prepare('INSERT OR IGNORE INTO taunts (tier, text) VALUES (?, ?)');
  let added = 0;
  for (const [tier, list] of Object.entries(seed)) for (const t of list) added += Number(ins.run(tier, t).changes);
  if (added) console.log(`[db] 도발 대사 ${added}개 적재`);
}

const send = (res, code, body) => {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(body));
};
const readBody = (req) => new Promise((resolve) => {
  let s = '';
  req.on('data', (c) => (s += c));
  req.on('end', () => { try { resolve(JSON.parse(s || '{}')); } catch { resolve({}); } });
});

http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  try {
    if (req.method === 'POST' && url.pathname === '/players') {
      const { nickname } = await readBody(req);
      try {
        const r = db.prepare('INSERT INTO players (nickname) VALUES (?)').run(nickname);
        return send(res, 201, { id: Number(r.lastInsertRowid), nickname });
      } catch (e) {
        if (String(e.message).includes('UNIQUE')) return send(res, 409, { error: 'duplicate' });
        throw e;
      }
    }
    if (req.method === 'GET' && url.pathname === '/players') {
      const row = db.prepare('SELECT id, nickname FROM players WHERE nickname = ?').get(url.searchParams.get('nickname') || '');
      return row ? send(res, 200, row) : send(res, 404, { error: 'not found' });
    }
    if (req.method === 'POST' && url.pathname === '/scores') {
      const { playerId, shots, total } = await readBody(req);
      db.prepare('INSERT INTO scores (player_id, shot1, shot2, shot3, total) VALUES (?,?,?,?,?)')
        .run(playerId, shots[0], shots[1], shots[2], total);
      const rank = db.prepare('SELECT COUNT(*) + 1 AS r FROM (SELECT MAX(total) m FROM scores GROUP BY player_id) WHERE m > ?').get(total).r;
      return send(res, 201, { rank });
    }
    if (req.method === 'GET' && url.pathname === '/leaderboard') {
      const rows = db.prepare(`
        SELECT p.nickname, MAX(s.total) AS best FROM scores s
        JOIN players p ON p.id = s.player_id
        GROUP BY p.id ORDER BY best DESC, MIN(s.created_at) ASC LIMIT 5`).all();
      return send(res, 200, rows);
    }
    if (req.method === 'GET' && url.pathname === '/taunts/random') {
      const row = db.prepare('SELECT text FROM taunts WHERE tier = ? ORDER BY RANDOM() LIMIT 1').get(url.searchParams.get('tier'));
      return row ? send(res, 200, row) : send(res, 404, { error: 'no taunt' });
    }
    send(res, 404, { error: 'not found' });
  } catch (e) {
    console.error(e);
    send(res, 500, { error: 'db error' });
  }
}).listen(PORT, () => console.log(`[db] http://localhost:${PORT}`));
