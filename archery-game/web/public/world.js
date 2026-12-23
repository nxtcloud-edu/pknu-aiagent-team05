// 3D 장면: 동물의 숲 느낌(툰 셰이딩, 파스텔, 둥근 모양)의 양궁장
import * as THREE from '/vendor/three.module.js';

export const EYE = new THREE.Vector3(0, 1.6, 0);
export const TARGET_Z = -25;
export const TARGET_R = 1.3;               // 점수판 반지름 (점수 계산 기준)
export const BALE_R = TARGET_R + 0.22;     // 짚단 반지름 (여기 맞으면 꽂히지만 0점)
export const X_R = 0.05;                   // 정중앙(X) 원 반지름 (점수판 반지름 대비, 10점 원의 절반)
export const NPC_POS = new THREE.Vector3(3.0, 0, TARGET_Z + 0.3);
const FENCE_X = 3.6;
const POND = { x: -12, z: -14, r: 5 };

export const UP = new THREE.Vector3(0, 1, 0);
const rand = (a, b) => a + Math.random() * (b - a);
const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
const _q = new THREE.Quaternion(), _e = new THREE.Euler();
const M4 = (x, y, z, sx, sy, sz, rx = 0, ry = 0, rz = 0) =>
  new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), _q.setFromEuler(_e.set(rx, ry, rz)), new THREE.Vector3(sx, sy, sz));

// ---------- 렌더러 / 장면 ----------
const HORIZON = 0xe4f6ff, SKY_TOP = 0x58b9f0;
export const renderer = new THREE.WebGLRenderer({ canvas: document.getElementById('c'), antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setClearColor(HORIZON);
export const scene = new THREE.Scene();
scene.fog = new THREE.Fog(HORIZON, 50, 170);
export const camera = new THREE.PerspectiveCamera(55, 1, 0.03, 600);
scene.add(camera);
const resize = () => { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); };
addEventListener('resize', resize); resize();

export const sky = new THREE.Mesh(new THREE.SphereGeometry(400, 32, 16), new THREE.ShaderMaterial({
  side: THREE.BackSide, depthWrite: false, fog: false,
  uniforms: { top: { value: new THREE.Color(SKY_TOP) }, bottom: { value: new THREE.Color(HORIZON) } },
  vertexShader: 'varying vec3 vP;\nvoid main() { vP = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: 'uniform vec3 top;\nuniform vec3 bottom;\nvarying vec3 vP;\nvoid main() {\n  float h = clamp(vP.y, 0.0, 1.0);\n  gl_FragColor = vec4(mix(bottom, top, pow(h, 0.55)), 1.0);\n  #include <colorspace_fragment>\n}',
}));
scene.add(sky);

scene.add(new THREE.HemisphereLight(0xffffff, 0xd6f0b8, 1.3));
const sun = new THREE.DirectionalLight(0xfff1d6, 1.9);
sun.position.set(-18, 30, 22);
scene.add(sun);

// 3단 툰 셰이딩
const grad = new THREE.DataTexture(new Uint8Array([150, 150, 150, 255, 215, 215, 215, 255, 255, 255, 255, 255]), 3, 1);
grad.minFilter = grad.magFilter = THREE.NearestFilter; grad.needsUpdate = true;
const toon = (opts) => new THREE.MeshToonMaterial({ gradientMap: grad, ...opts });
const matCache = new Map();
export const mat = (c) => { if (!matCache.has(c)) matCache.set(c, toon({ color: c })); return matCache.get(c); };
export const SPH = new THREE.SphereGeometry(1, 20, 14);

function canvasTex(size, draw, repeat) {
  const c = document.createElement('canvas'); c.width = c.height = size;
  draw(c.getContext('2d'), size);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = renderer.capabilities.getMaxAnisotropy();
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(repeat[0], repeat[1]); }
  return t;
}
const wrap9 = (n, x, y, f) => { for (const ox of [-n, 0, n]) for (const oy of [-n, 0, n]) f(x + ox, y + oy); };

const grassTex = canvasTex(256, (g, n) => {
  g.fillStyle = '#88d46b'; g.fillRect(0, 0, n, n);
  for (let i = 0; i < 26; i++) {
    const x = rand(0, n), y = rand(0, n), r = rand(14, 34), a = rand(0.05, 0.11);
    wrap9(n, x, y, (px, py) => { g.fillStyle = `rgba(255,255,190,${a})`; g.beginPath(); g.arc(px, py, r, 0, 7); g.fill(); });
  }
  g.strokeStyle = 'rgba(70,150,60,.55)'; g.lineWidth = 2.5; g.lineCap = 'round'; g.lineJoin = 'round';
  for (let i = 0; i < 60; i++) {
    const x = rand(0, n), y = rand(0, n);
    wrap9(n, x, y, (px, py) => { g.beginPath(); g.moveTo(px - 4, py - 5); g.lineTo(px, py); g.lineTo(px + 4, py - 5); g.stroke(); });
  }
}, [55, 55]);

const strawTex = canvasTex(256, (g, n) => {
  g.fillStyle = '#ecc964'; g.fillRect(0, 0, n, n);
  for (let i = 0; i < 500; i++) {
    const x = rand(0, n), y = rand(0, n), l = rand(8, 22), a = rand(-0.5, 0.5);
    g.strokeStyle = pick(['#f7df8f', '#d6ae4c', '#f2d276', '#c99d3f']); g.lineWidth = rand(1.5, 3);
    g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.cos(a) * l, y + Math.sin(a) * l); g.stroke();
  }
}, [3, 1]);

// 점수 링 10개(바깥 1점 ~ 중앙 10점), 2개씩 같은 색
const faceTex = canvasTex(512, (g, n) => {
  const c = n / 2, cols = ['#fffaf0', '#6ec6f5', '#7fd36b', '#ff7b7b', '#ffd54a'];
  for (let i = 0; i < 10; i++) {
    g.beginPath(); g.arc(c, c, (c - 3) * (1 - i / 10), 0, Math.PI * 2);
    g.fillStyle = cols[Math.floor(i / 2)]; g.fill();
    g.lineWidth = i % 2 ? 2 : 4; g.strokeStyle = 'rgba(92,68,44,.5)'; g.stroke();
  }
  // 정중앙(X) 원: 10점 원의 절반 크기 (X_R과 같아야 함)
  g.beginPath(); g.arc(c, c, (c - 3) * X_R, 0, Math.PI * 2);
  g.fillStyle = '#fff3b0'; g.fill();
  g.lineWidth = 2; g.strokeStyle = 'rgba(92,68,44,.55)'; g.stroke();
  g.strokeStyle = 'rgba(92,68,44,.6)'; g.lineWidth = 3;
  g.beginPath(); g.moveTo(c - 6, c); g.lineTo(c + 6, c); g.moveTo(c, c - 6); g.lineTo(c, c + 6); g.stroke();
});

const shadowTex = canvasTex(128, (g, n) => {
  const gr = g.createRadialGradient(n / 2, n / 2, 0, n / 2, n / 2, n / 2);
  gr.addColorStop(0, 'rgba(40,80,30,.4)'); gr.addColorStop(0.6, 'rgba(40,80,30,.22)'); gr.addColorStop(1, 'rgba(40,80,30,0)');
  g.fillStyle = gr; g.fillRect(0, 0, n, n);
});
const shadowMat = new THREE.MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -6 });
const shadowGeo = new THREE.PlaneGeometry(2, 2).rotateX(-Math.PI / 2);
function shadow(x, z, r) { const m = new THREE.Mesh(shadowGeo, shadowMat); m.position.set(x, 0.02, z); m.scale.set(r, 1, r); scene.add(m); }

// ---------- 환경 ----------
const trunkGeo = new THREE.CylinderGeometry(0.2, 0.32, 2.2, 8);
const coneGeo = new THREE.ConeGeometry(1, 1, 10);

function hardwood(x, z, s, fruit) {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(trunkGeo, mat(0x9c6a43)); trunk.scale.setScalar(s); trunk.position.y = 1.1 * s; g.add(trunk);
  const leaf = pick([0x4db35b, 0x58bf66, 0x46a856]);
  [[0, 2.55, 0, 1.5], [0.55, 3.2, 0.25, 1.1], [-0.5, 3.3, -0.15, 1.05], [0.05, 4.0, 0, 0.85]].forEach(([px, py, pz, r]) => {
    const b = new THREE.Mesh(SPH, mat(leaf)); b.scale.setScalar(r * s); b.position.set(px * s, py * s, pz * s); g.add(b);
  });
  if (fruit) for (let i = 0; i < 5; i++) {
    const a = rand(-1.1, 1.1), e = rand(-0.35, 0.45);
    const f = new THREE.Mesh(SPH, mat(fruit)); f.scale.setScalar(0.17 * s);
    f.position.set(Math.sin(a) * Math.cos(e) * 1.48 * s, (2.55 + Math.sin(e) * 1.48) * s, Math.cos(a) * Math.cos(e) * 1.48 * s);
    g.add(f);
  }
  g.position.set(x, 0, z);
  g.rotation.y = Math.atan2(-x, -z);   // 열매가 사대 쪽을 보게
  scene.add(g); shadow(x, z, 1.9 * s);
}
function cedar(x, z, s) {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(trunkGeo, mat(0x8a5d3b)); trunk.scale.setScalar(0.8 * s); trunk.position.y = 0.88 * s; g.add(trunk);
  const col = pick([0x3f9a5c, 0x37905a]);
  [[1.9, 1.6, 2.0], [2.9, 1.25, 1.8], [3.8, 0.9, 1.5]].forEach(([y, r, h]) => {
    const c = new THREE.Mesh(coneGeo, mat(col)); c.scale.set(r * s, h * s, r * s); c.position.y = y * s; g.add(c);
  });
  g.position.set(x, 0, z); scene.add(g); shadow(x, z, 1.7 * s);
}

function buildGround() {
  const ground = new THREE.Mesh(new THREE.CircleGeometry(220, 64), toon({ map: grassTex }));
  ground.rotation.x = -Math.PI / 2; scene.add(ground);

  // 가장자리가 울퉁불퉁한 흙길 (원판을 겹쳐서)
  const disc = new THREE.CircleGeometry(1, 24).rotateX(-Math.PI / 2);
  const spots = [];
  for (let z = 4; z > TARGET_Z + 1; z -= 0.55) spots.push([rand(-0.18, 0.18), z, rand(1.05, 1.3)]);
  spots.push([0, TARGET_Z + 0.4, 2.7], [1.8, TARGET_Z + 1.0, 2.0], [-1.6, TARGET_Z + 0.8, 1.9]);
  [[0xdcc089, 0.14, -1], [0xf3dca4, 0, -2]].forEach(([color, grow, off]) => {
    const m = new THREE.InstancedMesh(disc, toon({ color, polygonOffset: true, polygonOffsetFactor: off, polygonOffsetUnits: off * 2 }), spots.length);
    spots.forEach(([x, z, r], i) => m.setMatrixAt(i, M4(x, 0.01, z, r + grow, 1, r + grow)));
    scene.add(m);
  });

  // 연못
  [[0xe9d39b, POND.r + 0.6, -1], [0x79cdf0, POND.r, -2]].forEach(([color, r, off]) => {
    const m = new THREE.Mesh(disc, toon({ color, polygonOffset: true, polygonOffsetFactor: off, polygonOffsetUnits: off * 2 }));
    m.scale.set(r * 1.3, 1, r); m.position.set(POND.x, 0.012, POND.z); scene.add(m);
  });
  for (let i = 0; i < 4; i++) {
    const pad = new THREE.Mesh(SPH, mat(0x5cbf5a)); pad.scale.set(0.5, 0.03, 0.5);
    pad.position.set(POND.x + rand(-4, 4), 0.03, POND.z + rand(-2.5, 2.5)); scene.add(pad);
  }
  for (let i = 0; i < 7; i++) {
    const a = rand(0, Math.PI * 2), rock = new THREE.Mesh(SPH, mat(pick([0xcfc8b8, 0xbdb6a6])));
    rock.scale.set(rand(0.25, 0.5), rand(0.15, 0.3), rand(0.25, 0.45));
    rock.position.set(POND.x + Math.cos(a) * POND.r * 1.35, 0.05, POND.z + Math.sin(a) * POND.r * 1.05); scene.add(rock);
  }

  // 사대 양옆 나무 울타리
  const posts = [];
  for (let z = 3; z >= -21; z -= 2) for (const x of [-FENCE_X, FENCE_X]) posts.push([x, z]);
  const postM = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.075, 0.085, 0.95, 10), toon({ color: 0xc98d56 }), posts.length);
  const capM = new THREE.InstancedMesh(SPH, toon({ color: 0xc98d56 }), posts.length);
  posts.forEach(([x, z], i) => { postM.setMatrixAt(i, M4(x, 0.475, z, 1, 1, 1)); capM.setMatrixAt(i, M4(x, 0.95, z, 0.078, 0.06, 0.078)); });
  scene.add(postM, capM);
  for (const x of [-FENCE_X, FENCE_X]) for (const y of [0.42, 0.75]) {
    const rail = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.08, 24.2), mat(0xe0a468)); rail.position.set(x, y, -9); scene.add(rail);
  }
}

function buildPlants() {
  const spots = [];
  for (let i = 0; i < 44; i++) spots.push([(i % 2 ? 1 : -1) * rand(6.5, 42), rand(10, -75)]);
  for (let i = 0; i < 9; i++) spots.push([rand(-16, 16), rand(-33, -52)]);   // 과녁 뒤 배경 나무
  spots.forEach(([x, z]) => {
    if (Math.hypot(x - POND.x, z - POND.z) < 8) return;
    if (z > -4 && Math.abs(x) < 14) return;   // 사대 근처는 비워서 시야 확보
    const s = rand(0.85, 1.4);
    if (Math.random() < 0.28) cedar(x, z, s);
    else hardwood(x, z, s, Math.random() < 0.35 ? pick([0xff8a5c, 0xff6b6b, 0xffb3c6]) : null);
  });

  // 꽃밭 (꽃잎 5장 + 가운데 + 줄기, 인스턴싱)
  const FLOWER_COLS = [0xff8fb8, 0xffd84d, 0xffffff, 0xb99bff, 0xff6b6b, 0xffa94d];
  const centers = [];
  for (let i = 0; i < 34; i++) centers.push([(Math.random() < 0.5 ? -1 : 1) * rand(4.4, 26), rand(6, -40)]);
  for (let i = 0; i < 8; i++) centers.push([(Math.random() < 0.5 ? -1 : 1) * rand(2.4, 3.1), rand(2, -20)]);
  const flowers = [];
  centers.forEach(([cx, cz]) => {
    const col = pick(FLOWER_COLS), n = 4 + Math.floor(Math.random() * 7);
    for (let i = 0; i < n; i++) {
      const x = cx + rand(-1.1, 1.1), z = cz + rand(-1.1, 1.1);
      if (Math.hypot(x - POND.x, z - POND.z) < 7) continue;
      flowers.push([x, z, col]);
    }
  });
  const petals = new THREE.InstancedMesh(SPH, toon({ color: 0xffffff }), flowers.length * 5);
  const cores = new THREE.InstancedMesh(SPH, toon({ color: 0xffe066 }), flowers.length);
  const stems = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.012, 0.012, 1, 4), toon({ color: 0x4fa84a }), flowers.length);
  const c = new THREE.Color();
  flowers.forEach(([x, z, col], i) => {
    const h = rand(0.14, 0.24), rot = rand(0, 6.28);
    stems.setMatrixAt(i, M4(x, h / 2, z, 1, h, 1));
    for (let k = 0; k < 5; k++) {
      const a = rot + (k * Math.PI * 2) / 5;
      petals.setMatrixAt(i * 5 + k, M4(x + Math.cos(a) * 0.055, h, z + Math.sin(a) * 0.055, 0.058, 0.022, 0.036, 0, -a, 0));
      petals.setColorAt(i * 5 + k, c.set(col));
    }
    cores.setMatrixAt(i, M4(x, h + 0.012, z, 0.03, 0.022, 0.03));
  });
  scene.add(petals, cores, stems);

  // 풀 덤불
  const tufts = [];
  for (let i = 0; i < 260; i++) tufts.push([(Math.random() < 0.5 ? -1 : 1) * rand(1.8, 30), rand(8, -45)]);
  const blades = new THREE.InstancedMesh(new THREE.ConeGeometry(0.03, 1, 4), toon({ color: 0x62b84d }), tufts.length * 3);
  tufts.forEach(([x, z], i) => {
    for (let k = 0; k < 3; k++) {
      const h = rand(0.14, 0.24);
      blades.setMatrixAt(i * 3 + k, M4(x + rand(-0.06, 0.06), h / 2, z + rand(-0.06, 0.06), 1, h, 1, rand(-0.3, 0.3), 0, rand(-0.3, 0.3)));
    }
  });
  scene.add(blades);

  // 먼 언덕
  [[-50, -85, 30, 0x74c95f], [12, -105, 40, 0x80cf68], [65, -80, 30, 0x6bbf58], [-95, -45, 26, 0x7ccc64], [95, -30, 24, 0x74c95f], [-20, -130, 34, 0x86d26e]]
    .forEach(([x, z, r, col]) => { const h = new THREE.Mesh(SPH, mat(col)); h.scale.set(r, r * 0.6, r); h.position.set(x, -r * 0.15, z); scene.add(h); });
}

export const clouds = [];
function buildSkyStuff() {
  const cloudMat = new THREE.MeshBasicMaterial({ color: 0xffffff, fog: false });
  for (let i = 0; i < 10; i++) {
    const c = new THREE.Group();
    for (let j = 0; j < 5; j++) {
      const p = new THREE.Mesh(SPH, cloudMat); p.scale.setScalar(rand(2, 3.6));
      p.position.set(j * 2.3 - 4.6, rand(-0.3, 0.7), rand(-1, 1)); c.add(p);
    }
    c.scale.y = 0.65;
    c.position.set(rand(-110, 110), rand(30, 50), rand(-150, -40)); c.userData.speed = rand(0.3, 0.8);
    scene.add(c); clouds.push(c);
  }
}

// 과녁 위 축제 깃발
function buildBunting() {
  const z = -21, y = 4.4, sag = 0.6, n = 15;
  for (const x of [-FENCE_X, FENCE_X]) {
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.07, y + 0.2, 8), mat(0xf3e3c3)); pole.position.set(x, (y + 0.2) / 2, z); scene.add(pole);
    const ball = new THREE.Mesh(SPH, mat(0xffc93c)); ball.scale.setScalar(0.1); ball.position.set(x, y + 0.25, z); scene.add(ball);
  }
  const at = (u) => new THREE.Vector3(-FENCE_X + u * FENCE_X * 2, y - sag * 4 * u * (1 - u), z);
  const line = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(Array.from({ length: 11 }, (_, i) => at(i / 10))), 30, 0.012, 4), mat(0xffffff));
  scene.add(line);
  const tri = new THREE.BufferGeometry();
  tri.setAttribute('position', new THREE.Float32BufferAttribute([-0.17, 0, 0, 0.17, 0, 0, 0, -0.34, 0], 3)); tri.computeVertexNormals();
  const flags = new THREE.InstancedMesh(tri, toon({ color: 0xffffff, side: THREE.DoubleSide }), n);
  const cols = [0xff7b7b, 0xffd54a, 0x6ec6f5, 0x7fd36b, 0xff8fb8], c = new THREE.Color();
  for (let i = 0; i < n; i++) { const p = at((i + 0.5) / n); flags.setMatrixAt(i, M4(p.x, p.y, p.z, 1, 1, 1)); flags.setColorAt(i, c.set(cols[i % cols.length])); }
  scene.add(flags);
}

// 바람 방향을 보여주는 깃발 (game.js에서 애니메이션)
export const windFlag = new THREE.Group();
function buildWindFlag() {
  const x = -FENCE_X - 0.3, z = -12, h = 3.2;
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.06, h, 8), mat(0xf3e3c3)); pole.position.set(x, h / 2, z); scene.add(pole);
  const geo = new THREE.PlaneGeometry(0.9, 0.5, 6, 1).translate(0.45, -0.25, 0);
  const flag = new THREE.Mesh(geo, toon({ color: 0xff6b6b, side: THREE.DoubleSide })); windFlag.add(flag);
  windFlag.position.set(x, h - 0.05, z); scene.add(windFlag);
}

// ---------- 과녁 (짚단 + 점수판) ----------
export const targetGroup = new THREE.Group();
function buildTarget() {
  const bale = new THREE.Mesh(new THREE.CylinderGeometry(BALE_R, BALE_R, 0.75, 40), toon({ map: strawTex }));
  bale.rotation.x = Math.PI / 2; bale.position.z = -0.4; targetGroup.add(bale);
  for (const z of [-0.18, -0.62]) { const band = new THREE.Mesh(new THREE.TorusGeometry(BALE_R + 0.01, 0.028, 6, 48), mat(0xb5803e)); band.position.z = z; targetGroup.add(band); }
  targetGroup.add(new THREE.Mesh(new THREE.CircleGeometry(TARGET_R, 64), new THREE.MeshBasicMaterial({ map: faceTex })));
  const pallet = new THREE.Mesh(new THREE.BoxGeometry(BALE_R * 2 + 0.3, 0.14, 1.0), mat(0xb98352)); pallet.position.set(0, -EYE.y + 0.07, -0.4); targetGroup.add(pallet);
  targetGroup.position.set(0, EYE.y, TARGET_Z); scene.add(targetGroup);
  shadow(0, TARGET_Z - 0.4, 2.3);
}

// ---------- NPC: 너구리 코치 ----------
export const npc = new THREE.Group();
export const npcParts = {};
function buildNpc() {
  const add = (parent, color, sx, sy, sz, x, y, z) => { const m = new THREE.Mesh(SPH, mat(color)); m.scale.set(sx, sy, sz); m.position.set(x, y, z); parent.add(m); return m; };
  const FUR = 0xa58566, DARK = 0x4e3b30, CREAM = 0xf6e7cc;
  add(npc, 0x6b4f3a, 0.12, 0.08, 0.15, -0.13, 0.07, 0.03);
  add(npc, 0x6b4f3a, 0.12, 0.08, 0.15, 0.13, 0.07, 0.03);
  const body = new THREE.Group(); npc.add(body); npcParts.body = body;
  add(body, 0x9a7b5f, 0.3, 0.33, 0.27, 0, 0.42, 0);
  add(body, CREAM, 0.2, 0.23, 0.12, 0, 0.4, 0.17);
  const scarf = new THREE.Mesh(new THREE.TorusGeometry(0.19, 0.06, 8, 20), mat(0xff7b7b)); scarf.rotation.x = Math.PI / 2; scarf.position.y = 0.7; body.add(scarf);
  for (const side of [-1, 1]) {
    const pivot = new THREE.Group(); pivot.position.set(side * 0.27, 0.6, 0.04); body.add(pivot);
    add(pivot, 0x8a6b50, 0.085, 0.15, 0.085, 0, -0.14, 0);
    npcParts[side < 0 ? 'armL' : 'armR'] = pivot;
  }
  for (let i = 0; i < 4; i++) add(body, i % 2 ? DARK : FUR, 0.11 - i * 0.012, 0.11 - i * 0.012, 0.13, 0, 0.3 + i * 0.07, -0.28 - i * 0.11);
  const head = new THREE.Group(); head.position.y = 0.98; body.add(head); npcParts.head = head;
  add(head, FUR, 0.38, 0.33, 0.34, 0, 0, 0);
  for (const s of [-1, 1]) {
    add(head, DARK, 0.1, 0.12, 0.06, s * 0.24, 0.27, -0.02);
    add(head, 0xffb3a7, 0.055, 0.07, 0.03, s * 0.24, 0.26, 0.02);
    add(head, DARK, 0.13, 0.08, 0.06, s * 0.13, 0.03, 0.29);
    add(head, 0x1e1a18, 0.045, 0.055, 0.03, s * 0.12, 0.04, 0.335);
    add(head, 0xffffff, 0.015, 0.015, 0.01, s * 0.12 + 0.015, 0.062, 0.362);
    add(head, 0xffa8a8, 0.05, 0.03, 0.02, s * 0.2, -0.07, 0.272);
  }
  add(head, CREAM, 0.14, 0.1, 0.1, 0, -0.09, 0.28);
  add(head, 0x3a2a22, 0.045, 0.035, 0.03, 0, -0.05, 0.37);
  const leaf = new THREE.Mesh(SPH, mat(0x5cc46a)); leaf.scale.set(0.07, 0.015, 0.12); leaf.position.set(0.05, 0.34, 0); leaf.rotation.z = 0.4; head.add(leaf);
  npc.scale.setScalar(1.35);
  npc.position.copy(NPC_POS); scene.add(npc);
  shadow(NPC_POS.x, NPC_POS.z, 0.65);
}

// ---------- 화살 ----------
const shaftGeo = new THREE.CylinderGeometry(0.011, 0.011, 1, 8);
const headGeo = new THREE.ConeGeometry(0.028, 0.1, 8);
const fletchGeo = new THREE.BufferGeometry();
fletchGeo.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, 0, 0.13, 0, 0.045, 0.02, 0], 3)); fletchGeo.computeVertexNormals();
const fletchMat = toon({ color: 0xff8fb8, side: THREE.DoubleSide });
// 로컬 +Y 방향이 화살 앞쪽, 원점이 화살 중심
export function makeArrow(L = 0.8, fletch = 1) {
  const g = new THREE.Group();
  const shaft = new THREE.Mesh(shaftGeo, mat(0xe9c48c)); shaft.scale.y = L; g.add(shaft);
  const head = new THREE.Mesh(headGeo, mat(0xc3ccd8)); head.position.y = L / 2 + 0.05; g.add(head);
  for (let i = 0; i < 3; i++) { const f = new THREE.Mesh(fletchGeo, fletchMat); f.scale.setScalar(fletch); f.position.y = -L / 2 + 0.02; f.rotation.y = (i * Math.PI * 2) / 3; g.add(f); }
  const nock = new THREE.Mesh(SPH, mat(0xff6b8a)); nock.scale.setScalar(0.016 * fletch); nock.position.y = -L / 2; g.add(nock);
  return g;
}

// ---------- 1인칭 활 (카메라에 붙음) ----------
export const bow = new THREE.Group();
const nocked = makeArrow(0.75, 0.55);
const BOW_H = 0.3, TIP_Z = -0.05, DRAW = 0.2, NOCK_X = 0.016;
const strings = [];
export const BOW_Y = -0.14;
function buildBow() {
  const pts = [];
  for (let i = 0; i <= 24; i++) {
    const s = (i / 24) * 2 - 1;
    pts.push(new THREE.Vector3(0, s * BOW_H, -0.15 * (1 - s * s) + TIP_Z * s ** 4));
  }
  bow.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 48, 0.012, 8), mat(0xc27b45)));
  for (const y of [BOW_H, -BOW_H]) { const tip = new THREE.Mesh(SPH, mat(0x8a5531)); tip.scale.setScalar(0.011); tip.position.set(0, y, TIP_Z); bow.add(tip); }
  const grip = new THREE.Mesh(new THREE.CylinderGeometry(0.019, 0.019, 0.12, 10), mat(0xff8fa3)); grip.position.z = -0.15; bow.add(grip);
  const deco = new THREE.Mesh(SPH, mat(0xffe066)); deco.scale.setScalar(0.014); deco.position.set(0.012, 0.08, -0.142); bow.add(deco);
  const strMat = new THREE.MeshBasicMaterial({ color: 0xfffaf0 }), strGeo = new THREE.CylinderGeometry(0.0011, 0.0011, 1, 4);
  for (let i = 0; i < 2; i++) { const s = new THREE.Mesh(strGeo, strMat); bow.add(s); strings.push(s); }
  nocked.rotation.x = -Math.PI / 2; bow.add(nocked);
  bow.position.set(-0.2, BOW_Y, -0.62); bow.rotation.z = -0.2;
  setDraw(0); camera.add(bow);
}
const _a = new THREE.Vector3(), _b = new THREE.Vector3();
// p: 0(안 당김) ~ 1(최대). 줄 가운데가 뒤로 당겨지며 V자로 꺾이고 화살과 손이 같이 이동
export function setDraw(p) {
  const nz = TIP_Z + p * DRAW;
  const nock = _a.set(NOCK_X, 0, nz);
  [BOW_H, -BOW_H].forEach((y, i) => {
    const tip = _b.set(0, y, TIP_Z), s = strings[i];
    s.position.copy(tip).add(nock).multiplyScalar(0.5);
    s.scale.set(1, tip.distanceTo(nock), 1);
    s.quaternion.setFromUnitVectors(UP, tip.sub(nock).negate().normalize());
  });
  nocked.position.set(NOCK_X, 0, nz - 0.375);
}

// ---------- 효과 (꼬리 연기, 꽃가루) ----------
const fx = [];
const confGeo = new THREE.PlaneGeometry(1, 0.6);
export function emit(kind, color, pos, vel, size, life) {
  const m = new THREE.Mesh(kind === 'puff' ? SPH : confGeo, new THREE.MeshBasicMaterial({ color, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  m.position.copy(pos); m.scale.setScalar(size); m.rotation.set(rand(0, 6), rand(0, 6), rand(0, 6)); scene.add(m);
  fx.push({ m, kind, vel, life, max: life, size, spin: new THREE.Vector3(rand(-8, 8), rand(-8, 8), rand(-8, 8)) });
}
export function updateFx(dt) {
  for (let i = fx.length - 1; i >= 0; i--) {
    const p = fx[i]; p.life -= dt;
    if (p.life <= 0) { scene.remove(p.m); p.m.material.dispose(); fx.splice(i, 1); continue; }
    const k = p.life / p.max;
    if (p.kind === 'ring') { p.m.scale.setScalar(p.size + (1 - k) * p.grow); p.m.material.opacity = k * 0.9; continue; }
    if (p.kind === 'conf') { p.vel.y -= 4.5 * dt; p.vel.multiplyScalar(1 - 1.5 * dt); p.m.rotation.x += p.spin.x * dt; p.m.rotation.y += p.spin.y * dt; }
    else p.m.scale.setScalar(p.size * (1 + (1 - k) * 0.8));
    p.m.position.addScaledVector(p.vel, dt);
    p.m.material.opacity = Math.min(1, k * 2) * (p.kind === 'puff' ? 0.55 : 1);
  }
}
export function burst(pos, points) {
  const cols = [0xff8fb8, 0xffd54a, 0x6ec6f5, 0x7fd36b, 0xffffff, 0xff9a5c];
  for (let i = 0; i < 12 + points * 3; i++) {
    emit('conf', pick(cols), new THREE.Vector3(pos.x, pos.y, pos.z + 0.15),
      new THREE.Vector3(rand(-2.2, 2.2), rand(0.8, 3.4), rand(0.6, 2.4)), rand(0.05, 0.09), rand(0.9, 1.5));
  }
}

// 10점: 금색 반짝이가 과녁 면을 따라 퍼짐
export function sparkle(pos, n = 40) {
  const cols = [0xffd54a, 0xfff3b0, 0xffffff, 0xffbf1f];
  for (let i = 0; i < n; i++) {
    const a = rand(0, Math.PI * 2), s = rand(2, 5.5);
    emit('conf', pick(cols), new THREE.Vector3(pos.x, pos.y, pos.z + 0.12),
      new THREE.Vector3(Math.cos(a) * s, Math.sin(a) * s + 1, rand(0.5, 2)), rand(0.035, 0.07), rand(0.5, 0.9));
  }
}
// 과녁 면에서 퍼지는 충격파 고리
const ringGeo = new THREE.RingGeometry(0.85, 1, 48);
export function shockwave(pos, color = 0xffd54a, grow = 1.6, life = 0.6) {
  const m = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  m.position.set(pos.x, pos.y, pos.z + 0.05); m.scale.setScalar(0.05); scene.add(m);
  fx.push({ m, kind: 'ring', vel: new THREE.Vector3(), life, max: life, size: 0.05, grow });
}

buildGround(); buildPlants(); buildSkyStuff(); buildBunting(); buildWindFlag(); buildTarget(); buildNpc(); buildBow();
