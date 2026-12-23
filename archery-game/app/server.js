// App 티어: 게임 규칙(바람, 점수 계산, 대사 선택)과 REST API (포트 3000)
import http from 'node:http';
import crypto from 'node:crypto';

const PORT = process.env.APP_PORT || 3000;
const DB = process.env.DB_URL || 'http://localhost:4000';
const SHOTS = 3;
const rounds = new Map(); // roundId -> { player, winds, shots, createdAt }

const dbCall = async (path, opts = {}) => {
  const r = await fetch(DB + path, {
    ...opts,
    headers: { 'Content-Type': 'application/json' },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  return { status: r.status, data: await r.json() };
};

const send = (res, code, body) => {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(body));
};
const readBody = (req) => new Promise((resolve) => {
  let s = '';
  req.on('data', (c) => { s += c; if (s.length > 10000) req.destroy(); });
  req.on('end', () => { try { resolve(JSON.parse(s || '{}')); } catch { resolve({}); } });
});

// d: 과녁 중심에서의 거리 / 과녁 반지름
const pointsFor = (d) => (d >= 1 ? 0 : 10 - Math.floor(d * 10));
const tierFor = (p) => (p === 0 ? 'miss' : p <= 4 ? 'low' : p <= 7 ? 'mid' : p <= 9 ? 'high' : 'bullseye');

const validNick = (n) => typeof n === 'string' && /^[\p{L}\p{N}_ ]{1,10}$/u.test(n.trim()) && n.trim().length > 0;

setInterval(() => {
  const old = Date.now() - 10 * 60 * 1000;
  for (const [id, r] of rounds) if (r.createdAt < old) rounds.delete(id);
}, 60000).unref();

http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  try {
    if (req.method === 'POST' && url.pathname === '/api/nickname') {
      const { nickname } = await readBody(req);
      if (!validNick(nickname)) return send(res, 400, { error: '닉네임은 한글/영문/숫자 1~10자로 입력해 주세요.' });
      const nick = nickname.trim();
      const r = await dbCall('/players', { method: 'POST', body: { nickname: nick } });
      if (r.status === 409) return send(res, 409, { error: '이미 사용 중인 닉네임이에요. 다른 이름으로 바꿔 주세요.' });
      return send(res, 201, { nickname: nick });
    }

    if (req.method === 'POST' && url.pathname === '/api/round/start') {
      const { nickname } = await readBody(req);
      const p = await dbCall('/players?nickname=' + encodeURIComponent(nickname || ''));
      if (p.status !== 200) return send(res, 404, { error: '닉네임을 먼저 등록해 주세요.' });
      const winds = Array.from({ length: SHOTS }, () => Math.round((Math.random() * 10 - 5) * 10) / 10); // -5~5 m/s, +는 오른쪽
      const roundId = crypto.randomUUID();
      rounds.set(roundId, { player: p.data, winds, shots: [], createdAt: Date.now() });
      return send(res, 201, { roundId, winds, shots: SHOTS });
    }

    const m = url.pathname.match(/^\/api\/round\/([\w-]+)\/shot$/);
    if (req.method === 'POST' && m) {
      const round = rounds.get(m[1]);
      if (!round) return send(res, 404, { error: '라운드를 찾을 수 없어요.' });
      if (round.shots.length >= SHOTS) return send(res, 400, { error: '이미 끝난 라운드예요.' });
      const { dx, dy } = await readBody(req);
      if (typeof dx !== 'number' || typeof dy !== 'number' || !isFinite(dx) || !isFinite(dy)) return send(res, 400, { error: '잘못된 요청' });
      const points = pointsFor(Math.hypot(dx, dy));
      round.shots.push(points);
      const taunt = (await dbCall('/taunts/random?tier=' + tierFor(points))).data.text;
      const total = round.shots.reduce((a, b) => a + b, 0);
      const done = round.shots.length === SHOTS;
      let rank = null, leaderboard = null, finalTaunt = null;
      if (done) {
        rank = (await dbCall('/scores', { method: 'POST', body: { playerId: round.player.id, shots: round.shots, total } })).data.rank;
        leaderboard = (await dbCall('/leaderboard')).data;
        // 1등이면 점수와 상관없이 1등 대사 (final_high에 "1등은 아직 멀었어" 같은 대사가 있어서)
        const ft = rank === 1 ? 'final_first'
          : total <= 9 ? 'final_low' : total <= 19 ? 'final_mid' : total <= 26 ? 'final_high' : 'final_top';
        finalTaunt = (await dbCall('/taunts/random?tier=' + ft)).data.text;
        rounds.delete(m[1]);
      }
      return send(res, 200, { points, total, taunt, done, rank, leaderboard, finalTaunt });
    }

    // 자동 시연용: 점수 저장 없이 대사만 조회
    if (req.method === 'GET' && url.pathname === '/api/taunt') {
      const p = Math.max(0, Math.min(10, parseInt(url.searchParams.get('points'), 10) || 0));
      return send(res, 200, { taunt: (await dbCall('/taunts/random?tier=' + tierFor(p))).data.text });
    }

    if (req.method === 'GET' && url.pathname === '/api/leaderboard') {
      return send(res, 200, (await dbCall('/leaderboard')).data);
    }
    send(res, 404, { error: 'not found' });
  } catch (e) {
    console.error(e);
    send(res, 500, { error: '서버 오류가 발생했어요.' });
  }
}).listen(PORT, () => console.log(`[app] http://localhost:${PORT}`));
