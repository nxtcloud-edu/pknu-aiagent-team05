// 비행 중 카메라와 화살 사이 거리를 프레임마다 기록 (추적 카메라 점검)
import puppeteer from 'puppeteer-core';
const W = 683, H = 384;
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'],
});
const page = await browser.newPage();
await page.setViewport({ width: W, height: H });
page.on('pageerror', (e) => console.log('[pageerror]', e.message));
await page.goto('http://localhost:8080/?debug', { waitUntil: 'networkidle0' });
await page.type('#nickInput', 'tr' + Math.floor(Math.random() * 9999));
await page.click('#nickBtn');
await page.waitForFunction(() => document.body.dataset.state === 'aim', { timeout: 60000, polling: 100 });
await page.evaluate(() => {
  window.__log = [];
  const f = () => {
    const S = window.__S;
    if (S.state === 'flying' && S.arrow) {
      const a = S.arrow.position, c = S.camPos;
      window.__log.push(`arrowZ=${a.z.toFixed(1)} camZ=${c.z.toFixed(1)} 거리=${a.distanceTo(c).toFixed(2)}m`);
    }
    requestAnimationFrame(f);
  };
  requestAnimationFrame(f);
});
await page.mouse.move(W * 0.5, H * 0.714);
await new Promise((r) => setTimeout(r, 800));
await page.mouse.down(); await new Promise((r) => setTimeout(r, 1300)); await page.mouse.up();
await page.waitForFunction(() => document.body.dataset.state === 'closeup', { timeout: 90000, polling: 100 });
const log = await page.evaluate(() => window.__log);
console.log(`비행 프레임 ${log.length}개`);
console.log(log.filter((_, i) => i % Math.max(1, Math.floor(log.length / 12)) === 0 || i === log.length - 1).join('\n'));
await browser.close();
