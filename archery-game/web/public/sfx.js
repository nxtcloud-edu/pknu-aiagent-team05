// 효과음: 파일 없이 Web Audio로 합성. 브라우저 정책상 첫 클릭/키 입력 이후에만 소리가 남
let ctx = null, noiseBuf = null, master = null;

function unlock() {
  if (!ctx) {
    const C = window.AudioContext || window.webkitAudioContext;
    if (!C) return;
    ctx = new C();
    master = ctx.createGain(); master.gain.value = 0.6; master.connect(ctx.destination);
    noiseBuf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const d = noiseBuf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  if (ctx.state === 'suspended') ctx.resume();
}
['pointerdown', 'keydown'].forEach((ev) => addEventListener(ev, unlock, true));

const ready = () => ctx && ctx.state === 'running';

function env(t0, attack, peak, decay) {
  const g = ctx.createGain();
  g.gain.setValueAtTime(0.0001, t0);
  g.gain.exponentialRampToValueAtTime(peak, t0 + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, t0 + attack + decay);
  g.connect(master);
  return g;
}
function tone(type, f0, f1, t0, attack, peak, decay) {
  const o = ctx.createOscillator(); o.type = type;
  o.frequency.setValueAtTime(f0, t0);
  if (f1 !== f0) o.frequency.exponentialRampToValueAtTime(f1, t0 + attack + decay);
  o.connect(env(t0, attack, peak, decay));
  o.start(t0); o.stop(t0 + attack + decay + 0.05);
}
function noise(filterType, freq, q, t0, attack, peak, decay, rate = 1) {
  const s = ctx.createBufferSource(); s.buffer = noiseBuf; s.playbackRate.value = rate;
  const f = ctx.createBiquadFilter(); f.type = filterType; f.frequency.value = freq; f.Q.value = q;
  s.connect(f); f.connect(env(t0, attack, peak, decay));
  s.start(t0, Math.random()); s.stop(t0 + attack + decay + 0.05);
  return f;
}

// 화살이 꽂히는 소리. k: 0(약함) ~ 1(10점, 묵직함)
export function thud(k = 0.5) {
  if (!ready()) return;
  const t = ctx.currentTime;
  tone('sine', 140 + k * 40, 45, t, 0.005, 0.5 + k * 0.5, 0.18 + k * 0.25);
  noise('lowpass', 900 + k * 900, 0.7, t, 0.002, 0.35 + k * 0.3, 0.09 + k * 0.08);
}
// 빗나감: 짧은 바람 소리
export function whiff() {
  if (!ready()) return;
  noise('bandpass', 1400, 1.2, ctx.currentTime, 0.04, 0.12, 0.25);
}
// 고득점 반짝임
export function ding(big = false) {
  if (!ready()) return;
  const t = ctx.currentTime;
  const notes = big ? [1047, 1319, 1568, 2093] : [1319, 1976];
  notes.forEach((f, i) => tone('triangle', f, f, t + i * 0.07, 0.005, 0.18, 0.5));
}
// 관중 환호: 대역 잡음에 떨림을 주고 휘파람 몇 번
export function cheer() {
  if (!ready()) return;
  const t = ctx.currentTime;
  const f = noise('bandpass', 1100, 0.6, t, 0.25, 0.5, 1.8, 0.8);
  const lfo = ctx.createOscillator(), lg = ctx.createGain();
  lfo.frequency.value = 7; lg.gain.value = 350; lfo.connect(lg); lg.connect(f.frequency);
  lfo.start(t); lfo.stop(t + 2.2);
  noise('bandpass', 2600, 1.5, t + 0.05, 0.2, 0.18, 1.4);
  for (let i = 0; i < 3; i++) {
    const s = t + 0.15 + i * 0.35 + Math.random() * 0.1, base = 1800 + Math.random() * 600;
    tone('sine', base, base * 1.5, s, 0.03, 0.06, 0.3);
  }
}
// 화살이 쪼개지는 소리
export function crack() {
  if (!ready()) return;
  const t = ctx.currentTime;
  noise('highpass', 2500, 0.8, t, 0.001, 0.6, 0.12);
  noise('bandpass', 700, 2, t + 0.01, 0.002, 0.4, 0.2);
}
// 심장 소리 (쿵-쿵)
export function heartbeat(k = 0.5) {
  if (!ready()) return;
  const t = ctx.currentTime;
  tone('sine', 70, 40, t, 0.01, 0.5 + k * 0.4, 0.14);
  tone('sine', 60, 35, t + 0.18, 0.01, 0.3 + k * 0.3, 0.16);
}
// 돌풍: 휙 지나가는 바람
export function gust() {
  if (!ready()) return;
  const t = ctx.currentTime;
  const f = noise('bandpass', 500, 1, t, 0.15, 0.45, 0.6);
  f.frequency.setValueAtTime(400, t); f.frequency.exponentialRampToValueAtTime(1800, t + 0.5);
}
// 폭풍 바람 소리 (계속 재생, level 0이면 꺼짐)
let windNode = null;
export function stormWind(level) {
  if (!ready()) return;
  if (!windNode) {
    const s = ctx.createBufferSource(); s.buffer = noiseBuf; s.loop = true;
    const f = ctx.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = 700; f.Q.value = 1.5;
    const g = ctx.createGain(); g.gain.value = 0;
    const lfo = ctx.createOscillator(), lg = ctx.createGain();
    lfo.frequency.value = 0.4; lg.gain.value = 350; lfo.connect(lg); lg.connect(f.frequency);
    s.connect(f); f.connect(g); g.connect(master); s.start(); lfo.start();
    windNode = g;
  }
  windNode.gain.setTargetAtTime(level * 0.5, ctx.currentTime, 0.3);
}

// 점수 카운트업
export function tick(i = 0) {
  if (!ready()) return;
  const f = 880 + i * 60;
  tone('square', f, f, ctx.currentTime, 0.002, 0.04, 0.05);
}
