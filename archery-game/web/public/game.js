import * as THREE from '/vendor/three.module.js';
import {
  EYE, TARGET_Z, TARGET_R, BALE_R, X_R, UP, renderer, scene, camera, sky, clouds, windFlag,
  npc, npcParts, bow, BOW_Y, setDraw, makeArrow, emit, updateFx, burst, sparkle, shockwave,
} from '/world.js';
import * as sfx from '/sfx.js';

// ---------- 상수 ----------
const GRAVITY = 9.8;
const V_MIN = 25, V_MAX = 50;
const WIND_FACTOR = 3;          // 바람 1m/s 당 가로 가속도 (연출용으로 과장)
const CHARGE_TIME = 1.2;        // 초
const MAX_YAW = 0.2, MAX_PITCH_UP = 0.2, MAX_PITCH_DOWN = 0.08;
// 최대 파워로 쐈을 때 조준점에 정확히 맞도록 하는 중력 보정각
const COMP = Math.atan((0.5 * GRAVITY * (-TARGET_Z / V_MAX) ** 2) / -TARGET_Z);
const SLOWMO = 0.4;             // 화살 비행 중 시간 배율
const IDLE_MS = 15000;          // 이 시간 동안 입력이 없으면 자동 시연
const YAW_STORM = 0.4;          // 폭풍일 때 좌우 조준 한계 (18 m/s 바람도 보정 가능)
const SWAY = 0.008;             // 조준 흔들림 크기 (rad)
const BREATH_TIME = 2.5;        // 숨을 끝까지 참을 수 있는 시간 (초)
const BREATH_RECOVER = 2;       // 숨 게이지가 다 차는 시간 (초)
const HITSTOP = 0.3;            // 10점 명중 시 슬로모션 길이 (초, 실제 시간)
const HITSTOP_SCALE = 0.15;     // 슬로모션 중 시간 배율
// 이미 꽂힌 화살과 이 거리(m) 안에 맞으면 화살 쪼개기. 주소에 ?robin 을 붙이면 판정을 크게 넓혀 테스트하기 쉽게 함
const ROBIN_M = location.search.includes('robin') ? 0.5 : 0.06;

const $ = (id) => document.getElementById(id);
const hud = $('hud'), nickScreen = $('nickScreen'), resultScreen = $('resultScreen');
const rand = (a, b) => a + Math.random() * (b - a);
const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
const tmp = new THREE.Vector3(), dirV = new THREE.Vector3(), rightV = new THREE.Vector3();

// ---------- 게임 상태 ----------
const S = {
  state: 'nick', nick: '', roundId: null, winds: [], shot: 0, total: 0, results: [null, null, null],
  mouse: { x: 0.5, y: 0.714 }, charging: false, chargeStart: 0,
  arrow: null, vel: new THREE.Vector3(), prev: new THREE.Vector3(), wind: 0, flightT: 0, resolved: false, missT: 0, trailT: 0,
  placed: [], demo: false, session: 0, botGoal: { x: 0.5, y: 0.714 },
  camPos: new THREE.Vector3(0, 2.4, 3.5), camLook: new THREE.Vector3(0, 1.4, TARGET_Z),
  goalPos: new THREE.Vector3(0, 2.4, 3.5), goalLook: new THREE.Vector3(0, 1.4, TARGET_Z), lerp: 0.05, goalFov: 55, shake: 0,
  slowT: 0, shownTotal: 0, debris: [],
  events: [], ev: { wind: 0, windY: 0, storm: false, gust: null }, yawMax: MAX_YAW, windY: 0, aimStart: 0, gustK: 0,
  sway: { x: 0, y: 0 }, swayAmp: 1, breath: 1, out: false, holdKey: false, clutch: false, beatT: 0, leafT: 0,
};
const npcState = { react: 0, mood: 'laugh' };
if (location.search.includes('debug')) window.__S = S;   // 점검 스크립트용

const aimDir = (extra = 0) => {
  const yaw = (S.mouse.x - 0.5) * 2 * S.yawMax + S.sway.x;
  const pitch = THREE.MathUtils.lerp(-MAX_PITCH_DOWN, MAX_PITCH_UP, 1 - S.mouse.y) + extra + S.sway.y;
  return new THREE.Vector3(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch)).normalize();
};

const api = async (path, body) => {
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  return { ok: r.ok, status: r.status, data: await r.json().catch(() => ({})) };
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- HUD ----------
function renderChips() {
  [...$('chips').children].forEach((el, i) => {
    const p = S.results[i];
    el.className = p == null ? (i === S.shot && S.state === 'aim' ? 'now' : '') : p === 0 ? 'miss' : p >= 9 ? 'gold' : 'hit';
    el.textContent = p == null ? i + 1 : p === 0 ? '✕' : p;
  });
}
function setTotal(n) { S.shownTotal = n; $('hudTotal').textContent = n; }
// 점수가 팝업 위치에서 합계 칸으로 날아가 더해짐
function flyScore(points, total, session) {
  if (points <= 0) { setTotal(total); return; }
  const from = $('popup').getBoundingClientRect(), to = $('hudTotal').getBoundingClientRect();
  const el = document.createElement('div');
  el.className = 'fly' + (points >= 9 ? ' gold' : '');
  el.textContent = '+' + points;
  el.style.left = from.left + from.width / 2 + 'px'; el.style.top = from.top + from.height / 2 + 'px';
  hud.appendChild(el);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    el.style.left = to.left + to.width / 2 + 'px'; el.style.top = to.top + to.height / 2 + 'px';
    el.classList.add('go');
  }));
  setTimeout(() => {
    el.remove();
    if (session !== S.session) return;
    const start = S.shownTotal, steps = total - start;
    for (let i = 1; i <= steps; i++) setTimeout(() => {
      if (session !== S.session) return;
      setTotal(start + i); sfx.tick(i);
      if (i === steps) { const b = $('hudTotalBox'); b.classList.remove('bump'); void b.offsetWidth; b.classList.add('bump'); }
    }, i * 45);
  }, 620);
}
// 바람 표시: 화살표가 360도로 방향을 가리키고, 숫자는 전체 세기
function renderWind(wx, wy) {
  const s = Math.hypot(wx, wy);
  $('windVal').textContent = s.toFixed(1);
  const a = $('windArrow');
  a.textContent = s < 0.3 ? '•' : '➜';
  a.style.transform = s < 0.3 ? '' : `rotate(${(-Math.atan2(wy, wx) * 180) / Math.PI}deg)`;
  const n = Math.round(s);
  [...$('windPips').children].forEach((el, i) => el.classList.toggle('on', i < n));
}
// 돌풍: 조준을 시작한 뒤 경과 시간 tau(초)에 따라 0 → 최대 → 0 으로 반복
function windAt(tau) {
  const g = S.ev.gust;
  const k = g ? 0.5 - 0.5 * Math.cos((tau / g.period) * Math.PI * 2 + g.phase) : 0;
  return [S.ev.wind + (g ? g.x * k : 0), (S.ev.windY || 0) + (g ? g.y * k : 0), k];
}
// fx: { perfect, robin } 연출 종류
function showPopup(p, fx = {}) {
  const el = $('popup');
  let title = p === 0 ? '빗나감…' : p === 10 && !fx.storm ? '명중! 10점' : `${p}점!`, sub = '', cls = p === 0 ? 'miss' : p >= 9 ? 'gold' : 'hit';
  if (fx.perfect) { title = 'PERFECT!'; sub = fx.storm ? '정중앙 · 🌪️ 폭풍 x2 = 20점' : '정중앙 10점'; cls = 'perfect'; }
  else if (fx.storm && p > 0) sub = `🌪️ 폭풍 보너스 x2`;
  if (fx.robin) { sub = (sub ? sub + ' · ' : `${p}점 · `) + '🏹 로빈후드! 화살을 쪼갰다'; if (!fx.perfect) cls += ' robin'; }
  el.textContent = title;
  if (sub) { const s = document.createElement('small'); s.textContent = sub; el.appendChild(s); }
  el.className = cls;
  void el.offsetWidth; el.classList.add('show');
}
function flash(color) {
  const el = $('flash');
  el.style.background = color;
  el.classList.remove('on'); void el.offsetWidth; el.classList.add('on');
}
function showNpc(text, points) {
  $('npcBubble').textContent = text;
  $('npc').classList.remove('hidden');
  document.body.classList.add('talking');
  npcState.react = 1.4; npcState.mood = points >= 7 ? 'wow' : 'laugh';
  placeBubble();
}
function hideNpc() { $('npc').classList.add('hidden'); document.body.classList.remove('talking'); }
// 말풍선 꼬리가 NPC 머리 위를 가리키도록 화면 좌표 계산
const headPos = new THREE.Vector3();
function placeBubble() {
  const el = $('npc');
  headPos.set(npc.position.x, 2.0, npc.position.z).project(camera);
  const hx = ((headPos.x + 1) / 2) * innerWidth, hy = ((1 - headPos.y) / 2) * innerHeight;
  const w = el.offsetWidth, h = el.offsetHeight;
  const left = Math.min(Math.max(hx - 80, 16), innerWidth - w - 16);
  const top = Math.max(hy - h - 34, 96);
  el.style.left = left + 'px'; el.style.top = top + 'px';
  el.style.setProperty('--tail', Math.min(Math.max(hx - left, 40), w - 40) + 'px');
}

// ---------- 닉네임 ----------
async function submitNick() {
  const nick = $('nickInput').value.trim();
  $('nickError').textContent = '';
  if (!nick) { $('nickError').textContent = '닉네임을 입력해 주세요.'; return; }
  const r = await api('/api/nickname', { nickname: nick });
  if (!r.ok) { $('nickError').textContent = r.data.error || '오류가 발생했어요.'; return; }
  S.nick = r.data.nickname;
  nickScreen.classList.add('hidden');
  startRound();
}
$('nickBtn').onclick = submitNick;
$('nickInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') submitNick(); });
$('againBtn').onclick = () => { resultScreen.classList.add('hidden'); startRound(); };
$('changeBtn').onclick = () => { goNick(); $('nickInput').value = ''; };
function goNick() {
  S.session++;
  endShotUi();
  resultScreen.classList.add('hidden'); hud.classList.add('hidden'); hideNpc();
  nickScreen.classList.remove('hidden');
  S.state = 'nick';
}

// ---------- 라운드 ----------
function clearArrows() {
  [S.arrow, ...S.placed, ...S.debris.map((d) => d.m)].forEach((a) => a && scene.remove(a));
  S.arrow = null; S.placed = []; S.debris = [];
}
async function startRound() {
  S.session++;
  // ?storm / ?gust: 서버를 GAME_DEBUG=1 로 띄웠을 때만 적용되는 테스트용 강제 이벤트
  const force = { storm: location.search.includes('storm'), gust: location.search.includes('gust') };
  const r = await api('/api/round/start', { nickname: S.nick, force });
  if (!r.ok) { alert(r.data.error || '라운드를 시작할 수 없어요.'); return; }
  Object.assign(S, { roundId: r.data.roundId, winds: r.data.winds, events: r.data.events, shot: 0, total: 0, results: [null, null, null] });
  clearArrows(); setTotal(0);
  hud.classList.remove('hidden');
  $('hudNick').textContent = S.nick;
  nextShot();
}

// 마지막 화살: 리더보드 기준으로 몇 점이면 몇 위인지 (서버 순위 = 내 점수보다 높은 최고점 수 + 1)
function clutchText(board, total, storm) {
  const maxPts = storm ? 20 : 10;
  for (let r = 1; r <= board.length; r++) {
    const need = board[r - 1].best - total;
    if (need > maxPts) continue;
    if (need <= 0) return `${r}위 확보! 10점이면 더 높이~`;
    return storm ? `${Math.ceil(need / 2)}점 이상(폭풍 x2)이면 ${r}위!` : `${need}점 이상이면 ${r}위!`;
  }
  return board.length ? '마지막 화살! 집중해!' : '첫 기록에 도전! 마지막 화살!';
}
const CLUTCH_MS = 3000;   // 안내 문구가 보이는 시간 (심장 소리와 붉은 테두리는 쏠 때까지 유지)
let clutchTimer = 0;
async function showClutch(session) {
  S.clutch = true; S.beatT = 0;
  document.body.classList.add('clutch');
  const el = $('clutch');
  el.textContent = '마지막 화살!'; el.classList.remove('hidden', 'fade');
  if (!S.demo) {
    const r = await api('/api/leaderboard');
    if (session !== S.session || !S.clutch) return;
    if (r.ok) el.textContent = '🔥 ' + clutchText(r.data, S.total, S.ev.storm);
  }
  clearTimeout(clutchTimer);
  clutchTimer = setTimeout(() => el.classList.add('fade'), CLUTCH_MS);
}
function hideClutch() {
  S.clutch = false; clearTimeout(clutchTimer);
  document.body.classList.remove('clutch'); $('clutch').classList.add('hidden');
}

function nextShot() {
  S.ev = S.events[S.shot] || { wind: S.winds[S.shot], windY: 0, storm: false, gust: null };
  S.aimStart = performance.now();
  [S.wind, S.windY, S.gustK] = windAt(0);
  S.yawMax = S.ev.storm ? YAW_STORM : MAX_YAW;
  Object.assign(S, { breath: 1, out: false, swayAmp: 1, sway: { x: 0, y: 0 } });
  renderWind(S.wind, S.windY);
  hideNpc();
  $('powerFill').style.width = '0%';
  $('hint').classList.toggle('hidden', S.demo);
  $('stormBanner').classList.toggle('hidden', !S.ev.storm);
  document.body.classList.toggle('storm', S.ev.storm);
  $('gustWarn').classList.toggle('hidden', !S.ev.gust);
  if (S.ev.storm) { sfx.stormWind(1); sfx.gust(); }
  if (S.shot === 2) showClutch(S.session); else hideClutch();
  S.state = 'aim'; S.lerp = 0.08;
  renderChips();
  if (S.demo) botShoot();
}
function endShotUi() {
  hideClutch();
  $('stormBanner').classList.add('hidden'); document.body.classList.remove('storm', 'holding');
  sfx.stormWind(0);
}

addEventListener('keydown', (e) => { if (e.key === 'Shift') S.holdKey = true; });
addEventListener('keyup', (e) => { if (e.key === 'Shift') S.holdKey = false; });
addEventListener('blur', () => { S.holdKey = false; });

addEventListener('mousemove', (e) => { if (S.demo) return; S.mouse.x = e.clientX / innerWidth; S.mouse.y = e.clientY / innerHeight; });
addEventListener('mousedown', (e) => {
  if (S.demo || S.state !== 'aim' || e.button !== 0) return;
  S.charging = true; S.chargeStart = performance.now();
});
addEventListener('mouseup', () => { if (!S.demo) release(); });
function release() {
  if (S.state !== 'aim' || !S.charging) return;
  const p = Math.min(1, (performance.now() - S.chargeStart) / 1000 / CHARGE_TIME);
  S.charging = false;
  fire(Math.max(0.1, p));
}

function fire(power) {
  const v = V_MIN + (V_MAX - V_MIN) * power;
  const dir = aimDir(COMP);
  S.vel.copy(dir).multiplyScalar(v);
  S.arrow = makeArrow();
  S.arrow.position.copy(EYE).addScaledVector(dir, 0.6);
  S.prev.copy(S.arrow.position);
  S.arrow.quaternion.setFromUnitVectors(UP, dir);
  scene.add(S.arrow);
  Object.assign(S, { flightT: 0, resolved: false, missT: 0, trailT: 0 });
  $('powerFill').style.width = '0%';
  hideClutch();
  $('gustWarn').classList.add('hidden');
  document.body.classList.remove('holding');
  // 돌풍이 있어도 쏘는 순간 화면에 보이던 바람(S.wind, S.windY)이 비행 내내 그대로 적용됨
  S.state = 'flying';
}

// dt: 시뮬레이션 시간
function stepFlight(dt) {
  const a = S.arrow;
  S.flightT += dt;
  S.prev.copy(a.position);
  S.vel.x += S.wind * WIND_FACTOR * dt;
  S.vel.y += S.windY * WIND_FACTOR * dt - GRAVITY * dt;
  a.position.addScaledVector(S.vel, dt);
  a.quaternion.setFromUnitVectors(UP, tmp.copy(S.vel).normalize());

  if (!S.resolved) {
    if (S.prev.z > TARGET_Z && a.position.z <= TARGET_Z) {
      const t = (S.prev.z - TARGET_Z) / (S.prev.z - a.position.z);
      const hit = S.prev.clone().lerp(a.position, t);
      const dx = hit.x / TARGET_R, dy = (hit.y - EYE.y) / TARGET_R;
      if (Math.hypot(dx, dy) < BALE_R / TARGET_R) { // 짚단에 꽂힘 (점수판 밖이면 서버가 0점 처리)
        a.position.copy(hit).addScaledVector(tmp.copy(S.vel).normalize(), -0.3);
        S.resolved = true; landed(dx, dy, hit);
      } else { S.resolved = 'miss'; S.missDx = dx; S.missDy = dy; }
    } else if (a.position.y <= 0.02 || S.flightT > 5) { // 과녁 앞 땅에 떨어짐
      a.position.y = 0.05; S.resolved = true; landed(9, 9, null);
    }
  } else if (S.resolved === 'miss') {
    S.missT += dt;
    if (a.position.y <= 0.02 || S.missT > 0.9) {
      a.position.y = Math.max(a.position.y, 0.05);
      S.resolved = true; landed(S.missDx, S.missDy, null);
    }
  }
}

function twoShot() { S.goalPos.set(1.2, 1.85, TARGET_Z + 5.4); S.goalLook.set(1.2, 1.3, TARGET_Z); S.goalFov = 50; S.lerp = 0.07; }

// 이미 꽂힌 화살을 두 동강 내서 떨어뜨림
function splitArrow(old) {
  scene.remove(old);
  S.placed = S.placed.filter((a) => a !== old);
  const p = old.userData.hit;
  for (const side of [-1, 1]) {
    const m = makeArrow(0.38);
    m.position.set(p.x + side * 0.06, p.y, p.z + 0.25);
    m.rotation.set(Math.PI / 2 + side * 0.4, 0, side * 0.5);
    scene.add(m);
    S.debris.push({ m, vel: new THREE.Vector3(side * rand(0.6, 1.1), rand(1.2, 2), rand(0.8, 1.4)), spin: new THREE.Vector3(rand(4, 8), 0, side * rand(4, 8)), t: 2 });
  }
  for (let i = 0; i < 18; i++) {
    emit('conf', i % 3 ? 0xe9c48c : 0xff8fb8, new THREE.Vector3(p.x, p.y, p.z + 0.2),
      new THREE.Vector3(rand(-1.8, 1.8), rand(0.5, 2.5), rand(0.5, 2)), rand(0.02, 0.045), rand(0.6, 1.1));
  }
}

// 꽂히는 순간의 손맛. 점수는 서버가 정하지만 반응을 기다리지 않도록 같은 공식으로 미리 계산
function impact(dx, dy, hit) {
  const d = Math.hypot(dx, dy);
  const pts = d >= 1 ? 0 : 10 - Math.floor(d * 10);
  const fx = { perfect: pts === 10 && d < X_R, robin: false };
  if (!hit) { sfx.whiff(); return fx; }
  const near = S.placed.find((a) => a !== S.arrow && a.userData.hit && a.userData.hit.distanceTo(hit) < ROBIN_M);
  if (near) { fx.robin = true; splitArrow(near); sfx.crack(); }
  sfx.thud(pts / 10);
  if (pts === 10) {
    S.slowT = HITSTOP; S.shake = fx.perfect ? 0.9 : 0.7;
    shockwave(hit, 0xffd54a, 1.6);
    if (fx.perfect) { shockwave(hit, 0xffffff, 2.4, 0.8); flash('rgba(255,244,190,.85)'); }
    else flash('rgba(255,255,255,.55)');
  } else S.shake = pts >= 7 ? 0.45 : 0.3;
  return fx;
}

async function landed(dx, dy, hit) {
  const session = S.session;
  S.state = 'closeup';
  if (hit) S.arrow.userData.hit = hit.clone();
  S.placed.push(S.arrow);
  const post = S.demo ? demoShot(dx, dy) : api(`/api/round/${S.roundId}/shot`, { dx, dy });
  const fx = impact(dx, dy, hit);
  if (hit) { // 1단계: 맞은 곳 클로즈업
    S.goalPos.set(hit.x + 0.85, hit.y + 0.3, TARGET_Z + 1.7);   // 비스듬히 봐서 꽂힌 화살이 보이게
    S.goalLook.set(hit.x, hit.y, TARGET_Z);
    S.goalFov = 45; S.lerp = 0.12;
  } else twoShot();
  const [r] = await Promise.all([post, sleep(400)]);
  if (session !== S.session) return;
  if (!r.ok) { alert(r.data.error || '오류가 발생했어요.'); return; }
  const d = r.data;
  const base = d.base ?? d.points;
  fx.storm = !!d.storm;
  if (base !== 10) fx.perfect = false;   // 서버 점수 기준
  S.total = d.total; S.results[S.shot] = d.points;
  renderChips();
  showPopup(d.points, fx);
  if (hit && d.points > 0) burst(hit, d.points);
  if (hit && base === 10) { sparkle(hit, fx.perfect ? 60 : 40); sfx.ding(fx.perfect); }
  if (fx.perfect || fx.robin || (fx.storm && base > 0)) sfx.cheer();
  setTimeout(() => flyScore(d.points, d.total, session), 700);
  await sleep(hit ? 1200 : 500);
  if (session !== S.session) return;
  twoShot();                // 2단계: 과녁 + NPC
  endShotUi();
  await sleep(450);
  if (session !== S.session) return;
  showNpc(d.taunt, base);
  await sleep(d.done ? 2600 : 2900);
  if (session !== S.session) return;
  if (d.done) { hideNpc(); return S.demo ? demoRound() : showResult(d); }
  S.shot++;
  nextShot();
}

function showResult(d) {
  S.state = 'result';
  $('resultTitle').textContent = `${S.nick}님의 결과`;
  const stormed = S.events.some((e) => e.storm);
  $('resultScore').innerHTML = `${Number(d.total)}<small>${stormed ? '점 (🌪️ 폭풍 보너스 포함)' : ' / 30점'}</small>`;
  $('resultRank').textContent = `현재 ${d.rank}위!`;
  $('resultNpcBubble').textContent = d.finalTaunt || '';
  const board = $('board'); board.innerHTML = '';
  d.leaderboard.forEach((row, i) => {
    const li = document.createElement('li');
    if (row.nickname.toLowerCase() === S.nick.toLowerCase()) li.className = 'me';
    const rk = document.createElement('span'); rk.className = 'rk'; rk.textContent = ['🥇', '🥈', '🥉'][i] || i + 1;
    const name = document.createElement('span'); name.textContent = row.nickname;
    const b = document.createElement('b'); b.textContent = row.best + '점';
    li.append(rk, name, b); board.appendChild(li);
  });
  resultScreen.classList.remove('hidden');
}

// ---------- 자동 시연 (어트랙트 모드) ----------
let lastInput = performance.now();
function startDemo() {
  S.demo = true; S.session++;
  nickScreen.classList.add('hidden'); resultScreen.classList.add('hidden');
  hud.classList.remove('hidden'); $('demoBanner').classList.remove('hidden');
  $('hudNick').textContent = '데모 플레이';
  demoRound();
}
async function demoRound() {
  const session = S.session;
  clearArrows();
  const r = await api('/api/demo/events');
  if (session !== S.session || !S.demo) return;
  S.events = r.ok ? r.data.events : [0, 0, 0].map(() => ({ wind: 0, windY: 0, storm: false, gust: null }));
  S.winds = S.events.map((e) => e.wind);
  Object.assign(S, { shot: 0, total: 0, results: [null, null, null] });
  setTotal(0);
  nextShot();
}
function stopDemo() {
  S.demo = false; S.charging = false;
  clearArrows();
  $('demoBanner').classList.add('hidden');
  goNick();
  lastInput = performance.now();
}
const gauss = () => (Math.random() + Math.random() + Math.random() - 1.5) / 1.5;
function botShoot() {
  const session = S.session;
  const hold = CHARGE_TIME + 0.1;
  // 돌풍이 있으면 바람이 가장 약해지는 순간에 놓도록 발사 시점을 고름
  let fireAt = 2.8;
  const g = S.ev.gust;
  if (g) { const n = Math.ceil(2.4 / g.period + g.phase / (Math.PI * 2)); fireAt = g.period * (n - g.phase / (Math.PI * 2)); }
  const [wx, wy] = windAt(fireAt);
  const drift = (w) => 0.5 * w * WIND_FACTOR * 0.25;        // 바람에 밀리는 거리(대략)
  const yaw = -Math.atan(drift(wx) / -TARGET_Z) + gauss() * 0.03;
  const pitch = -Math.atan(drift(wy) / -TARGET_Z) + gauss() * 0.025;
  S.botGoal = { x: 0.5 + yaw / (2 * S.yawMax), y: 1 - (pitch + MAX_PITCH_DOWN) / (MAX_PITCH_UP + MAX_PITCH_DOWN) };
  setTimeout(() => {
    if (session !== S.session || S.state !== 'aim') return;
    S.charging = true; S.chargeStart = performance.now();
    setTimeout(() => { if (session === S.session) release(); }, hold * 1000);
  }, (fireAt - hold) * 1000);
}
async function demoShot(dx, dy) {
  const d = Math.hypot(dx, dy);
  const base = d >= 1 ? 0 : 10 - Math.floor(d * 10);
  const storm = !!S.ev.storm, points = storm ? base * 2 : base;
  const r = await api('/api/taunt?points=' + base);
  return { ok: true, data: { points, base, storm, total: S.total + points, taunt: r.data.taunt || '', done: S.shot === 2 } };
}
const onInput = () => { lastInput = performance.now(); if (S.demo) stopDemo(); };
['mousedown', 'keydown', 'touchstart'].forEach((ev) => addEventListener(ev, onInput, true));

// ---------- 애니메이션 ----------
function animateNpc(t, dt) {
  const r = (npcState.react = Math.max(0, npcState.react - dt));
  let hop = 0, tilt = Math.sin(t * 1.4) * 0.05, arm = 0.15 + Math.sin(t * 2) * 0.05;
  if (r > 0) {
    if (npcState.mood === 'laugh') { hop = Math.abs(Math.sin(r * 12)) * 0.06; tilt = Math.sin(r * 16) * 0.16; arm = 0.5 + Math.sin(r * 22) * 0.35; }
    else { const k = Math.min(1, (1.4 - r) / 0.5); hop = Math.sin(k * Math.PI) * 0.3; arm = 2.4 * Math.min(1, (1.4 - r) * 4); tilt = 0.1; }
  }
  npcParts.body.position.y = hop + Math.sin(t * 2.4) * 0.01;
  npcParts.head.rotation.z = tilt;
  npcParts.armL.rotation.z = -arm; npcParts.armR.rotation.z = arm;
  npc.rotation.y = Math.atan2(camera.position.x - npc.position.x, camera.position.z - npc.position.z);
}
function animateWindFlag(t) {
  const w = S.state === 'nick' ? 2.5 : S.wind, wy = S.state === 'nick' ? 0 : S.windY;
  const st = Math.min(1, Math.hypot(w, wy) / 5);
  const storm = S.state !== 'nick' && S.ev.storm;
  const freq = 4 + st * 6 + (storm ? 14 : 0), amp = 0.18 * (0.3 + st) * (storm ? 2.2 : 1);
  // 좌우는 깃발 방향, 위아래 성분은 깃발 끝이 들리거나 처지는 각도로
  const elev = Math.atan2(wy, Math.abs(w) + 0.01) * 0.8;
  windFlag.rotation.set(0, (w >= 0 ? 0 : Math.PI) + Math.sin(t * freq) * amp, -(1 - st) * 1.15 + st * elev + Math.sin(t * 3) * 0.04);
}

let last = performance.now();
function loop(now) {
  requestAnimationFrame(loop);
  let dt = Math.min((now - last) / 1000, 0.05); last = now;
  const t = now / 1000;
  const realDt = dt;
  if (S.slowT > 0) { S.slowT -= realDt; dt *= HITSTOP_SCALE; }   // 10점 히트스톱
  const storming = S.ev.storm && (S.state === 'aim' || S.state === 'flying' || S.state === 'closeup');
  const cloudK = storming ? Math.sign(S.wind) * 12 : 1;
  clouds.forEach((c) => {
    c.position.x += c.userData.speed * cloudK * dt;
    if (c.position.x > 120) c.position.x = -120; else if (c.position.x < -120) c.position.x = 120;
  });
  if (storming) {   // 폭풍: 나뭇잎이 바람 방향으로 날아감
    S.leafT -= dt;
    while (S.leafT <= 0) {
      S.leafT += 0.04;
      const from = -Math.sign(S.wind) * 9;
      emit('conf', pick([0x5cc46a, 0x4db35b, 0xa5d86b, 0xffb3c6]),
        new THREE.Vector3(from + rand(-2, 2), rand(0.5, 4), rand(-3, -22)),
        new THREE.Vector3(S.wind * rand(0.9, 1.4), rand(1, 3), rand(-1, 1)), rand(0.05, 0.09), rand(1.2, 2));
    }
  }
  animateWindFlag(t);
  animateNpc(t, dt);
  updateFx(dt);
  for (let i = S.debris.length - 1; i >= 0; i--) {
    const p = S.debris[i];
    p.t -= dt; p.vel.y -= GRAVITY * dt;
    p.m.position.addScaledVector(p.vel, dt);
    p.m.rotation.x += p.spin.x * dt; p.m.rotation.z += p.spin.z * dt;
    if (p.m.position.y < 0.04) { p.m.position.y = 0.04; p.vel.set(0, 0, 0); p.spin.set(0, 0, 0); }
    if (p.t <= 0) { scene.remove(p.m); S.debris.splice(i, 1); }
  }
  bow.visible = S.state === 'aim';
  if ((S.state === 'nick' || S.state === 'result') && !S.demo && now - lastInput > IDLE_MS) startDemo();

  if (S.state === 'nick') {
    S.goalPos.set(Math.sin(t / 5) * 2.2, 2.4, 3.5); S.goalLook.set(0, 1.4, TARGET_Z); S.goalFov = 55; S.lerp = 0.04;
  } else if (S.state === 'aim') {
    if (S.ev.gust) {   // 돌풍: 바람 수치, 화살표, 깃발이 실시간으로 오르내림
      const prevK = S.gustK;
      [S.wind, S.windY, S.gustK] = windAt((performance.now() - S.aimStart) / 1000);
      renderWind(S.wind, S.windY);
      $('gustWarn').style.setProperty('--k', S.gustK.toFixed(3));
      if (prevK < 0.35 && S.gustK >= 0.35) sfx.gust();
    }
    if (S.demo) {
      S.mouse.x += (S.botGoal.x - S.mouse.x) * 0.05;
      S.mouse.y += (S.botGoal.y - S.mouse.y) * 0.05;
    }
    // 숨 참기: 누르는 동안 흔들림 감소, 게이지가 바닥나면 절반 찰 때까지 손이 떨림
    const holding = !S.out && (S.demo ? S.charging : S.holdKey) && S.breath > 0;
    if (holding) { S.breath = Math.max(0, S.breath - realDt / BREATH_TIME); if (S.breath === 0) S.out = true; }
    else { S.breath = Math.min(1, S.breath + realDt / BREATH_RECOVER); if (S.out && S.breath >= 0.5) S.out = false; }
    const mult = S.out ? 2.5 : holding ? 0.15 : 1;
    S.swayAmp += (mult - S.swayAmp) * Math.min(1, realDt * 6);
    const A = SWAY * (S.ev.storm ? 2 : 1) * S.swayAmp;
    S.sway.x = A * (Math.sin(t * 1.3) + 0.5 * Math.sin(t * 2.9 + 1)) + (S.out ? (Math.random() - 0.5) * A * 0.8 : 0);
    S.sway.y = A * 0.7 * (Math.sin(t * 1.7 + 2) + 0.5 * Math.sin(t * 3.3));
    $('breathFill').style.width = S.breath * 100 + '%';
    $('breathWrap').classList.toggle('holding', holding);
    $('breathWrap').classList.toggle('out', S.out);
    document.body.classList.toggle('holding', holding);
    // 마지막 화살: 심장 소리 (당기는 중엔 빨라짐)
    if (S.clutch) {
      S.beatT -= realDt;
      if (S.beatT <= 0) { S.beatT = S.charging ? 0.5 : 0.9; sfx.heartbeat(S.charging ? 1 : 0.5); }
      $('clutch').classList.toggle('fast', S.charging);
    }
    S.goalPos.copy(EYE); S.goalLook.copy(EYE).addScaledVector(aimDir(), 20);
    S.goalFov = 60; S.lerp = Math.min(0.3, S.lerp + 0.01);
    const p = S.charging ? Math.min(1, (performance.now() - S.chargeStart) / 1000 / CHARGE_TIME) : 0;
    if (S.charging) $('powerFill').style.width = p * 100 + '%';
    setDraw(p);
    bow.position.y = BOW_Y + Math.sin(t * 1.6) * 0.003 + (Math.random() - 0.5) * 0.003 * p * p;
  } else if (S.state === 'flying') {
    const simDt = dt * (S.resolved === 'miss' ? 1 : SLOWMO);
    const steps = Math.max(1, Math.ceil(simDt / (1 / 240)));
    for (let i = 0; i < steps && S.state === 'flying'; i++) stepFlight(simDt / steps);
    if (S.state === 'flying') {
      const a = S.arrow.position, d = dirV.copy(S.vel).normalize();
      S.trailT -= dt;
      if (S.trailT <= 0 && S.flightT > 0.08) {   // 발사 직후엔 카메라 바로 앞이라 생략
        S.trailT = 0.025;
        emit('puff', 0xffffff, tmp.copy(a).addScaledVector(d, -0.45), new THREE.Vector3(rand(-0.1, 0.1), rand(0, 0.15), rand(-0.1, 0.1)), 0.018, 0.3);
      }
      rightV.crossVectors(d, UP).normalize();
      S.goalPos.copy(a).addScaledVector(d, -1.5).addScaledVector(UP, 0.32).addScaledVector(rightV, 0.15);
      S.goalLook.copy(a).addScaledVector(d, 5);
      S.lerp = 0.22; S.goalFov = 70;
    }
  }

  const k = 1 - Math.pow(1 - S.lerp, dt * 60);
  S.camPos.lerp(S.goalPos, k); S.camLook.lerp(S.goalLook, k);
  camera.position.copy(S.camPos);
  if (S.shake > 0) {
    S.shake = Math.max(0, S.shake - realDt);
    camera.position.x += (Math.random() - 0.5) * S.shake * 0.12;
    camera.position.y += (Math.random() - 0.5) * S.shake * 0.12;
  }
  camera.lookAt(S.camLook);
  camera.fov += (S.goalFov - camera.fov) * (1 - Math.pow(0.92, dt * 60));
  camera.updateProjectionMatrix();
  sky.position.copy(camera.position);
  if (!$('npc').classList.contains('hidden')) placeBubble();
  document.body.dataset.state = S.state;
  renderer.render(scene, camera);
}
requestAnimationFrame(loop);
