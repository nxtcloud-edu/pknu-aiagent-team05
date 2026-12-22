// 화면 점검용 스크린샷: node shot.mjs [출력폴더] [--demo]
import puppeteer from 'puppeteer-core';
import fs from 'node:fs';

const out = process.argv[2] || 'shots';
const withDemo = process.argv.includes('--demo');
fs.mkdirSync(out, { recursive: true });
const W = 1366, H = 768;
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', `--window-size=${W},${H}`],
});
const page = await browser.newPage();
await page.setViewport({ width: W, height: H });
const logs = [];
page.on('console', (m) => { if (!m.text().includes('GPU stall')) logs.push(`[${m.type()}] ${m.text()}`); });
page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
page.on('requestfailed', (r) => logs.push(`[requestfailed] ${r.url()}`));
page.on('response', (r) => { if (r.status() >= 400) logs.push(`[http ${r.status()}] ${r.url()}`); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const snap = (name) => page.screenshot({ path: `${out}/${name}.png` });
const waitState = (s, timeout = 90000) => page.waitForFunction((s) => document.body.dataset.state === s, { timeout, polling: 100 }, s);

try {
  await page.goto('http://localhost:8080', { waitUntil: 'networkidle0' });
  // 헤드리스 렌더링이 느려서 대기 중 자동 시연이 켜지지 않도록 입력 시각을 계속 갱신
  if (!withDemo) await page.evaluate(() => setInterval(() => dispatchEvent(new KeyboardEvent('keydown')), 3000));
  await wait(2000);
  await snap('1_nick');

  await page.type('#nickInput', 'shot' + Math.floor(Math.random() * 9999));
  await page.click('#nickBtn');
  for (let i = 0; i < 3; i++) {
    await waitState('aim');
    // 바람 보정해서 조준 (봇과 같은 계산)
    const w = await page.evaluate(() => parseFloat(document.querySelector('#windVal').textContent) * (document.querySelector('#windArrow').classList.contains('left') ? -1 : 1));
    const yaw = -Math.atan((0.5 * w * 3 * 0.25) / 25) + (i === 1 ? 0.03 : 0);
    await page.mouse.move(W * (0.5 + yaw / 0.4), H * 0.714);
    await wait(900);
    if (i === 0) await snap('2_aim');
    await page.mouse.down();
    await wait(1300);
    if (i === 0) await snap('3_draw');
    await page.mouse.up();
    await wait(450);
    if (i === 0) await snap('4_flying');
    await waitState('closeup');
    if (i === 0) { await wait(700); await snap('5_hit_closeup'); }
    if (i === 1) { await page.waitForFunction(() => !document.querySelector('#npc').classList.contains('hidden'), { timeout: 90000, polling: 100 }); await wait(300); await snap('6_npc'); }
  }
  await waitState('result');
  await wait(900);
  await snap('7_result');

  if (withDemo) {
    await page.click('#changeBtn');
    await waitState('nick');
    await page.mouse.move(5, 5);
    await waitState('aim', 25000);
    await wait(2500);
    await snap('8_demo');
  }
} catch (e) {
  logs.push('[script] ' + e.message);
  await snap('error');
}
console.log(logs.join('\n') || '(콘솔 오류 없음)');
await browser.close();
