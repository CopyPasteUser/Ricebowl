// bild.mjs – zeichnet jedes Bild: Schauplätze, Figuren, Karten, Chat, Simulation, Anzeige, Untertitel. Look umschaltbar.
import { createCanvas, loadImage, GlobalFonts, Path2D } from '@napi-rs/canvas';
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
const req = createRequire(import.meta.url);
const paket = n => path.dirname(req.resolve(n + '/package.json'));
GlobalFonts.registerFromPath(path.join(paket('@fontsource/baloo-2'), 'files/baloo-2-latin-800-normal.woff2'), 'Baloo');
const ICONS = JSON.parse(fs.readFileSync(path.join(paket('@iconify-json/fluent-emoji-flat'), 'icons.json'))).icons;

export const W = 1080, H = 1920;
export const P = { tinte: '#1b1a24', papier: '#f4ead6', kraft: '#d2a066', kraft2: '#b27f49', koralle: '#ee5a3f', gelb: '#ffc53d', blau: '#5aa9e6', gruen: '#3f9e62', rot: '#d8392f', nacht: '#131a2e', petrol: '#2f7d86', lila: '#7a5ba6', grau: '#8b93a7', weiss: '#fffaf0', braun: '#6d4a30' };
const farbe = (n, d) => P[n] || (n?.startsWith('#') ? n : P[d]);

// ---------- kleine Helfer ----------
const R = s => { const x = Math.sin(s * 12.9898 + 4.1) * 43758.5453; return x - Math.floor(x); };
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), lp = (a, b, k) => a + (b - a) * k;
const ease = k => (k = cl(k)) * k * (3 - 2 * k), back = k => { k = cl(k) - 1; return 1 + 2.7 * k * k * k + 1.7 * k * k; };
const TAU = Math.PI * 2, GRAD = Math.PI / 180;

function schnitt(pts, amp = 3, seed = 1) { // „mit der Schere geschnittene“ Fläche
  const p = new Path2D(); let i = 0;
  pts.forEach(([x, y], n) => {
    const [X, Y] = pts[(n + 1) % pts.length], L = Math.hypot(X - x, Y - y) || 1, k = Math.max(1, Math.round(L / 85));
    for (let q = 0; q < k; q++) {
      const u = q / k, j = (R(seed + i++) - .5) * 2 * amp * (q ? 1 : .4), a = lp(x, X, u) - (Y - y) / L * j, b = lp(y, Y, u) + (X - x) / L * j;
      i === 1 ? p.moveTo(a, b) : p.lineTo(a, b);
    }
  });
  p.closePath(); return p;
}
const kreis = (x, y, r, ry = r) => { const p = new Path2D(); p.ellipse(x, y, r, ry, 0, 0, TAU); return p; };
const rund = (x, y, w, h, r) => { const p = new Path2D(); p.roundRect(x, y, w, h, r); return p; };
const kapsel = (x, y, X, Y, w) => { const a = Math.atan2(Y - y, X - x), p = new Path2D(); p.arc(x, y, w / 2, a + Math.PI / 2, a - Math.PI / 2); p.arc(X, Y, w / 2, a - Math.PI / 2, a + Math.PI / 2); p.closePath(); return p; };
let LOOK = 'papier'; export const LOOKS = ['papier', 'comic', 'skizze', 'neon', 'pixel', 'vhs'];
export const look = n => { LOOK = n; for (const k in gebaut) delete gebaut[k]; };
const NEON = ['#35d6ff', '#ff4fa3', '#b07bff', '#7dff6a', '#ffd23f'], leucht = f => { const m = /^#(..)(..)(..)$/.exec(f); if (!m) return '#35d6ff'; const [r, g, b] = m.slice(1).map(x => parseInt(x, 16)); return r * .3 + g * .59 + b * .11 > 120 ? f : NEON[(r + g * 3 + b * 7) % 5]; };
function papier(c, p, fill, { sh = 1, rand = .4, bunt } = {}) { // jede Fläche läuft hier durch – der Look entscheidet, wie sie aussieht
  if (LOOK === 'neon') { c.save(); c.fillStyle = 'rgba(9,10,26,.93)'; c.fill(p); c.strokeStyle = c.shadowColor = leucht(fill); c.shadowBlur = 20; c.lineWidth = 5; c.stroke(p); c.restore(); return; }
  if (LOOK === 'skizze' || LOOK === 'comic') { c.fillStyle = LOOK === 'comic' || bunt ? fill : '#fffdf6'; c.fill(p); c.strokeStyle = '#1c1a24'; c.lineWidth = 7; c.lineJoin = 'round'; c.stroke(p); return; }
  if (sh) for (const k of [16, 10, 5]) { c.save(); c.translate(k * .5 * sh, k * sh); c.fillStyle = 'rgba(6,6,22,.13)'; c.fill(p); c.restore(); }
  c.fillStyle = fill; c.fill(p);
  if (rand) { c.strokeStyle = `rgba(255,255,255,${rand})`; c.lineWidth = 2.5; c.stroke(p); }
}
function schein(c, x, y, r, col, a = .5) { // warmes Licht
  c.save(); c.globalCompositeOperation = 'lighter'; const g = c.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, col); g.addColorStop(1, 'rgba(0,0,0,0)'); c.globalAlpha = a; c.fillStyle = g; c.fillRect(x - r, y - r, 2 * r, 2 * r); c.restore();
}
function text(c, s, x, y, size, col, { al = 'center', um = 0, umcol = P.tinte } = {}) {
  c.font = `${size}px Baloo`; c.textAlign = al; c.textBaseline = 'middle'; c.lineJoin = 'round';
  if (um) { c.strokeStyle = umcol; c.lineWidth = um; c.strokeText(s, x, y); }
  c.fillStyle = col; c.fillText(s, x, y);
}
function passend(c, s, w, h, max = 120, min = 30) { // Text umbrechen und Größe anpassen
  for (let z = max; z >= min; z -= 4) {
    c.font = `${z}px Baloo`; const L = ['']; let ok = true;
    for (const wd of s.split(' ')) { const n = L.at(-1) ? L.at(-1) + ' ' + wd : wd; if (c.measureText(wd).width > w) ok = false; if (c.measureText(n).width <= w) L[L.length - 1] = n; else L.push(wd); }
    if (ok && L.length * z * 1.02 <= h) return { L, z };
  }
  return { L: [s], z: min };
}
const block = (c, s, x, y, w, h, col, o = {}) => { const { L, z } = passend(c, s, w, h, o.max, o.min); L.forEach((l, i) => text(c, l, x, y + (i - (L.length - 1) / 2) * z * 1.02 + z * .06, z, col, o)); };

// ---------- Symbole (3174 Stück, MIT) als Papier-Aufkleber ----------
const cache = new Map();
export const iconDa = n => !!ICONS[n];
export const iconSuche = q => { const t = q.toLowerCase().split('-').filter(x => x.length > 2); return Object.keys(ICONS).filter(k => !/-(light|dark|medium)/.test(k)).map(k => [t.filter(x => k.includes(x)).length * 10 - Math.abs(k.length - q.length) * .1, k]).filter(x => x[0] > 5).sort((a, b) => b[0] - a[0]).slice(0, 6).map(x => x[1]); };
export async function ladeFoto(f) { cache.set(f, await loadImage(f)); }
// Berufs-Symbole (man-cook, woman-pilot, prince …) zeigen den Oberkörper: als Figurenkopf nur Kopf samt Mütze nehmen
function ohneGesicht(body) { // nimmt gedruckte Augen, Brauen und Mund weg; Haare, Hüte, Brillen, Bärte und Nase bleiben
  const teile = [...body.matchAll(/<path[^>]*\/>/g)].map(([x]) => { const d = x.match(/ d="([^"]+)"/)?.[1], [l, o, r, u] = d ? new Path2D(d).computeTightBounds() : [0, 0, 0, 0]; return { x, f: x.match(/fill="([^"]+)"/)?.[1].toLowerCase(), l, o, r, u }; });
  const a = teile.find((p, i) => p.f === '#fff' && p.u - p.o < 4 && teile[i + 1]?.f === '#7d4533'); if (!a) return { body }; const e = (a.r - a.l) / 14; // das Augenweiß liegt immer direkt vor der Iris
  for (const p of teile) if (p.u - p.o < 4 && p.l > a.l - 3 * e && p.r < a.r + 3 * e && (/^#(99083[89]|290118)$/.test(p.f) && p.o > a.o || /^#(fff|7d4533|000)$/.test(p.f) && p.o > a.o - 1.5 * e && p.u < a.o + 4 * e || /^#(d37034|212121|372128|a56953|593b39|9b9b9b|e6e6e6|000)$/.test(p.f) && p.o > a.o - 4.5 * e && p.u < a.o + 1.5 * e)) body = body.replace(p.x, '');
  return { body, x: (a.l + a.r) / 2, y: (a.o + a.u) / 2, e };
}
function nurKopf(im, n, g) {
  const t = createCanvas(64, 64), y = t.getContext('2d'); y.drawImage(im, 0, 0, 64, 64); const d = y.getImageData(0, 0, 64, 64).data, b = r => { let a = 64, e = -1; for (let q = 0; q < 64; q++) if (d[(r * 64 + q) * 4 + 3] > 100) { a = Math.min(a, q); e = q; } return e < 0 ? 0 : e - a + 1; };
  const tafel = /teacher/.test(n); if (!tafel && (b(58) < 42 || b(20) > 43)) return null;
  const von = g.e ? Math.round(2 * (g.y + 10 * g.e)) : 30; let hals = von; for (let r = von; r <= von + 8 * (g.e || 1); r++) if (b(r) < b(hals)) hals = r; let w = 0; for (let r = 0; r < hals; r++) w = Math.max(w, b(r));
  const e = 560 / 64, q = tafel ? 1.75 : Math.min(1.75, 70 / w, 530 / ((hals + 1) * e)), k = createCanvas(640, 640), x = k.getContext('2d'); x.translate(40 + 32 * e, 540); x.scale(q, q); x.translate(-32 * e, -(hals + 1) * e); x.beginPath(); x.rect(tafel ? 18 * e : 0, tafel ? 5 * e : 0, (tafel ? 28 : 64) * e, (hals + 1 - (tafel ? 5 : 0)) * e); x.clip(); x.drawImage(im, 0, 0); k.q = q; k.hals = hals + 1; return k;
}
export async function lade(namen) {
  for (const n of new Set(namen)) if (!cache.has(n) && ICONS[n]) {
    const svg = b => Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="560" height="560">${b}</svg>`), im = await loadImage(svg(ICONS[n].body));
    const aufkleber = (bild, o) => {
      const sil = col => { const k = createCanvas(640, 640), x = k.getContext('2d'); x.drawImage(bild, o, o); x.globalCompositeOperation = 'source-in'; x.fillStyle = col; x.fillRect(0, 0, 640, 640); return k; };
      const w = sil('#fffaf0'), k = createCanvas(640, 640), x = k.getContext('2d'); for (let i = 0; i < 28; i++) x.drawImage(w, Math.cos(i / 28 * TAU) * 15, Math.sin(i / 28 * TAU) * 15);
      const s = createCanvas(640, 640), y = s.getContext('2d'); y.drawImage(k, 0, 0); y.globalCompositeOperation = 'source-in'; y.fillStyle = 'rgba(6,6,22,1)'; y.fillRect(0, 0, 640, 640);
      x.drawImage(bild, o, o); return { k, s };
    };
    cache.set(n, aufkleber(im, 40)); if (/^(man|woman|person|mx|boy|girl|child|baby|old|older|santa|mrs|prince|princess|ninja)(-|$)/.test(n)) { // Kopf ohne gedruckte Augen, Brauen und Mund: das Gesicht zeichnet gesicht()
      const g = ohneGesicht(ICONS[n].body), leer = await loadImage(svg(g.body)), k = nurKopf(leer, n, g), q = k?.q || 1; cache.set('kopf:' + n, k ? aufkleber(k, 0) : aufkleber(leer, 40));
      if (g.e) { const y = ((k ? 540 + q * (g.y * 17.5 - k.hals * 8.75) : 40 + g.y * 17.5) - 320) * .516 - 7.6, m = Math.max(.75, Math.min(1.1, g.e * q)), hoch = Math.max(0, Math.min(20, y + 58 * m - 54)); cache.set('sitz:' + n, [((g.x - 16) * 17.5 * q) * .516, y - hoch, m, hoch]); } } // Augen genau dorthin, wo das Symbol sie hatte; Mund bleibt über dem Schal
  }
}
function icon(c, n, x, y, size, rot = 0, sc = 1) {
  const e = cache.get(n); if (!e) return; const z = size * sc * 640 / 560;
  c.save(); c.translate(x, y); c.rotate(rot);
  for (const q of [14, 8, 4]) { c.globalAlpha = .14; c.drawImage(e.s, -z / 2 + q * .5, -z / 2 + q, z, z); }
  c.globalAlpha = 1; c.drawImage(e.k, -z / 2, -z / 2, z, z); c.restore();
}

// ---------- Sets: jede Ebene wird einmal gemalt und dann nur noch verschoben ----------
const OX = 300;
const ebene = (d, f, vorn = false) => { const k = createCanvas(W + 2 * OX, H + 400), c = k.getContext('2d'); c.translate(OX, 200); f(c); return { d, k, vorn }; };
const huegel = (c, y, amp, col, seed, spitz) => { const p = []; for (let x = -OX; x <= W + OX; x += spitz ? 130 : 80) p.push([x, y + (spitz ? (R(seed + x) - .5) * 2 * amp : Math.sin(x * .0045 + seed) * amp + Math.sin(x * .011 + seed * 2) * amp * .35)]); p.push([W + OX, H + 200], [-OX, H + 200]); papier(c, schnitt(p, spitz ? 5 : 2, seed), col); };
const sterne = (c, n, seed, y = 900) => { for (let i = 0; i < n; i++) { c.fillStyle = `rgba(255,250,235,${.35 + R(seed + i) * .6})`; c.fill(kreis(-OX + R(seed + i * 3) * (W + 2 * OX), -180 + R(seed + i * 7) * (y + 180), 2 + R(i + seed * 5) * 4)); } };
const mond = (c, x, y, r, col = '#f6ecc9') => { schein(c, x, y, r * 4, 'rgba(255,240,190,.55)', .6); papier(c, kreis(x, y, r), col); for (const [a, b, q] of [[-.35, -.2, .2], [.25, .3, .26], [.3, -.4, .12]]) { c.fillStyle = 'rgba(150,130,90,.25)'; c.fill(kreis(x + a * r, y + b * r, q * r)); } };
const tanne = (c, x, y, s, col, seed = 1) => { papier(c, schnitt([[x - 9 * s, y - 34 * s], [x + 9 * s, y - 34 * s], [x + 9 * s, y], [x - 9 * s, y]], 1, seed), '#4a3526'); for (let i = 0; i < 3; i++) { const b = (92 - i * 23) * s, h = y - 30 * s - i * 56 * s; papier(c, schnitt([[x - b, h], [x, h - 108 * s], [x + b, h]], 4, seed + i * 7), col); } };
const haus = (c, x, y, w, h, col, seed) => { papier(c, schnitt([[x, y - h], [x + w, y - h], [x + w, y], [x, y]], 2, seed), col); for (let a = x + 22; a < x + w - 34; a += 46) for (let b = y - h + 30; b < y - 40; b += 62) { c.fillStyle = R(seed + a * 3 + b) > .62 ? '#ffd36b' : 'rgba(255,255,255,.07)'; c.fillRect(a, b, 24, 34); } };
const dielen = (c, y, col, lin) => { papier(c, schnitt([[-OX, y], [W + OX, y], [W + OX, H + 200], [-OX, H + 200]], 1, 3), col); c.strokeStyle = lin; c.lineWidth = 4; for (let i = -9; i < 20; i++) { c.beginPath(); c.moveTo(540 + (i * 120 - 600) * .8, y); c.lineTo(540 + (i * 120 - 600) * 1.9, H + 200); c.stroke(); } };
const wellen = (c, y, col, seed) => { const p = new Path2D(); p.moveTo(-OX, H + 200); p.lineTo(-OX, y); for (let x = -OX; x < W + OX; x += 110) p.quadraticCurveTo(x + 55, y - 62 - R(seed + x) * 26, x + 110, y); p.lineTo(W + OX, H + 200); p.closePath(); papier(c, p, col); };
const fenster = (c, x, y, w, h, f) => { papier(c, rund(x - 18, y - 18, w + 36, h + 36, 8), '#e9dcc0'); c.save(); c.clip(rund(x, y, w, h, 3)); f(); c.restore(); c.fillStyle = '#e9dcc0'; c.fillRect(x + w / 2 - 7, y, 14, h); c.fillRect(x, y + h / 2 - 7, w, 14); };

const raster = (c, col, q) => { c.strokeStyle = col; c.lineWidth = 3; for (let x = -OX; x < W + OX; x += q) { c.beginPath(); c.moveTo(x, -200); c.lineTo(x, 1440); c.stroke(); } for (let y = -200; y < 1440; y += q) { c.beginPath(); c.moveTo(-OX, y); c.lineTo(W + OX, y); c.stroke(); } };
const wolken = (c, seed, y0 = 380) => { for (let i = 0; i < 6; i++) { const x = -200 + i * 290 + R(seed + i) * 120, y = y0 + R(seed + i * 3) * 330, q = .7 + R(i * 7 + seed) * .7, p = new Path2D(); p.moveTo(x - 110 * q, y); for (const [a, b, r] of [[-60, -10, 52], [0, -40, 66], [62, -8, 50]]) p.addPath(kreis(x + a * q, y + b * q, r * q)); p.addPath(rund(x - 112 * q, y - 14 * q, 226 * q, 56 * q, 28 * q)); if (LOOK === 'papier' || LOOK === 'pixel' || LOOK === 'vhs') papier(c, p, '#ffffff', { rand: 0, sh: .5 }); else papier(c, rund(x - 112 * q, y - 40 * q, 226 * q, 82 * q, 40 * q), '#ffffff'); } };
const tagblick = (c, x, y, w, h) => { const g = c.createLinearGradient(0, y, 0, y + h); g.addColorStop(0, '#7cc4ea'); g.addColorStop(1, '#e2f4f8'); c.fillStyle = g; c.fillRect(x, y, w, h); };
const SETBAU = {
  schnee: () => ({ h: ['#13203c', '#46709a'], fx: 'schnee', e: [ebene(.12, c => { sterne(c, 60, 3); mond(c, 830, 470, 88); }), ebene(.3, c => huegel(c, 1000, 150, '#2f5079', 5, 1)), ebene(.5, c => { huegel(c, 1190, 55, '#5c86ac', 9); for (const [x, s] of [[-180, 1.3], [-40, 1.7], [130, 1.2], [930, 1.8], [1090, 1.3], [1230, 1.6]]) tanne(c, x, 1260, s, '#1d4055', x); }), ebene(1, c => huegel(c, 1445, 22, '#e3ecf2', 2))] }),
  auto: () => ({ ...SETBAU.schnee(), drin: c => { papier(c, schnitt([[250, 690], [830, 690], [950, 1130], [130, 1130]], 2, 4), '#0e1424'); schein(c, 540, 760, 420, 'rgba(255,190,110,.8)', .45); papier(c, rund(400, 900, 280, 320, 40), '#2b3350'); }, extra: ebene(1, c => {
    const p = new Path2D(); p.roundRect(70, 1090, 940, 420, 70); papier(c, rund(120, 1440, 170, 130, 30), '#20222e'); papier(c, rund(790, 1440, 170, 130, 30), '#20222e'); papier(c, p, '#c94b3b');
    const r = new Path2D(); r.moveTo(205, 640); r.lineTo(875, 640); r.lineTo(1010, 1150); r.lineTo(70, 1150); r.closePath(); r.moveTo(258, 702); r.lineTo(138, 1118); r.lineTo(942, 1118); r.lineTo(822, 702); r.closePath();
    c.fillStyle = '#b23f31'; c.fill(r, 'evenodd'); c.strokeStyle = 'rgba(255,255,255,.35)'; c.lineWidth = 3; c.stroke(r);
    c.fillStyle = 'rgba(180,215,240,.10)'; c.fill(schnitt([[258, 702], [420, 702], [250, 1118], [138, 1118]], 0, 1));
    papier(c, rund(300, 1330, 480, 90, 20), '#2a2c3a'); for (const x of [175, 905]) { papier(c, kreis(x, 1350, 62), '#fff1b8'); schein(c, x, 1350, 330, 'rgba(255,225,140,.9)', .6); }
    const s = new Path2D(); s.moveTo(180, 650); s.quadraticCurveTo(300, 540, 540, 560); s.quadraticCurveTo(800, 540, 900, 650); s.quadraticCurveTo(700, 690, 540, 668); s.quadraticCurveTo(350, 690, 180, 650); papier(c, s, '#eef4f8');
    const q = new Path2D(); q.moveTo(80, 1150); q.quadraticCurveTo(300, 1070, 560, 1128); q.quadraticCurveTo(820, 1070, 1005, 1150); q.quadraticCurveTo(800, 1225, 540, 1190); q.quadraticCurveTo(260, 1230, 80, 1150); papier(c, q, '#eef4f8'); huegel(c, 1530, 26, '#e3ecf2', 6); }, true) }),
  wueste: () => ({ h: ['#ef8f45', '#fbe0a6'], fx: 'staub', e: [ebene(.12, c => { schein(c, 760, 470, 520, 'rgba(255,240,170,.9)', .6); papier(c, kreis(760, 470, 120), '#fff2c4'); }), ebene(.3, c => huegel(c, 1080, 70, '#e39a55', 3)), ebene(.55, c => { huegel(c, 1240, 60, '#d07a40', 8); for (const [x, s] of [[130, 1], [980, 1.3]]) { papier(c, kapsel(x, 1270, x, 1270 - 190 * s, 52 * s), '#4b8a57'); papier(c, kapsel(x + 58 * s, 1270 - 130 * s, x + 58 * s, 1270 - 175 * s, 30 * s), '#4b8a57'); papier(c, kapsel(x + 58 * s, 1270 - 100 * s, x, 1270 - 90 * s, 30 * s), '#4b8a57'); } }), ebene(1, c => huegel(c, 1450, 20, '#f0c077', 4))] }),
  meer: () => ({ h: ['#1d2f55', '#ef8d64'], fx: 'staub', e: [ebene(.12, c => { schein(c, 540, 1010, 600, 'rgba(255,190,120,.9)', .7); papier(c, kreis(540, 1010, 130), '#ffd98a'); }), ebene(.4, c => wellen(c, 1100, '#2f6d93', 1)), ebene(.7, c => wellen(c, 1260, '#245a80', 5)), ebene(1, c => wellen(c, 1470, '#1a4566', 9))] }),
  tiefsee: () => ({ h: ['#0d4a70', '#04101f'], fx: 'blasen', e: [ebene(.2, c => { for (let i = 0; i < 6; i++) { c.fillStyle = 'rgba(160,220,255,.05)'; c.fill(schnitt([[150 + i * 150, -200], [250 + i * 150, -200], [100 + i * 210, 1500], [-80 + i * 210, 1500]], 0, i)); } }), ebene(.5, c => huegel(c, 1290, 120, '#0a2d47', 6, 1)), ebene(1, c => { huegel(c, 1450, 30, '#0d3a4e', 2); for (const x of [40, 110, 960, 1040, 1120]) papier(c, schnitt([[x - 16, 1500], [x - 30 + R(x) * 30, 1200], [x, 980 + R(x) * 200], [x + 24, 1230], [x + 16, 1500]], 8, x), '#1c6b5b'); })] }),
  wald: () => ({ h: ['#0f1b2b', '#2f5a55'], fx: 'funken', e: [ebene(.12, c => { sterne(c, 40, 8, 700); mond(c, 300, 430, 80); }), ebene(.35, c => { huegel(c, 1200, 30, '#1f423f', 4); for (let i = 0; i < 9; i++) tanne(c, -200 + i * 190, 1250, 2 + R(i) * .8, '#1b3b3c', i * 9); }), ebene(.7, c => { huegel(c, 1330, 20, '#17302f', 7); for (const x of [-60, 60, 1010, 1130]) papier(c, schnitt([[x - 38, -200], [x + 38, -200], [x + 56, 1420], [x - 56, 1420]], 7, x + 2), '#241d22'); }), ebene(1, c => huegel(c, 1450, 18, '#2c4a36', 3))] }),
  stadt: () => ({ h: ['#151833', '#6a4a78'], fx: null, e: [ebene(.12, c => { sterne(c, 45, 2, 800); mond(c, 820, 420, 74); }), ebene(.35, c => { for (let i = 0; i < 10; i++) haus(c, -280 + i * 165, 1330, 150, 380 + R(i * 3) * 380, '#262a4d', i + 1); }), ebene(.65, c => { for (let i = 0; i < 7; i++) haus(c, -300 + i * 250, 1420, 215, 260 + R(i * 7 + 2) * 300, '#1a1d38', i * 5 + 2); }), ebene(1, c => { papier(c, schnitt([[-OX, 1430], [W + OX, 1430], [W + OX, H + 200], [-OX, H + 200]], 2, 5), '#3a3d55'); c.fillStyle = '#ffd36b'; for (let x = -OX; x < W + OX; x += 220) c.fillRect(x, 1640, 120, 16); })] }),
  zimmer: () => ({ h: ['#2b3558', '#39456e'], fx: null, e: [ebene(.85, c => { c.fillStyle = 'rgba(255,255,255,.035)'; for (let x = -OX; x < W + OX; x += 90) c.fillRect(x, -200, 44, H); fenster(c, 700, 480, 260, 330, () => { c.fillStyle = '#121a36'; c.fillRect(700, 480, 260, 330); sterne(c, 80, 3); mond(c, 885, 560, 40); for (let i = 0; i < 5; i++) haus(c, 690 + i * 60, 820, 56, 70 + R(i) * 110, '#0c1126', i); }); papier(c, rund(110, 560, 210, 160, 6), '#e9dcc0'); papier(c, rund(128, 578, 174, 124, 3), '#6f93a8', { sh: 0 }); papier(c, schnitt([[128, 702], [200, 620], [240, 665], [270, 640], [302, 702]], 1, 2), '#3e6b63', { sh: 0 }); }), ebene(1, c => { papier(c, rund(-OX, 1395, W + 2 * OX, 40, 0), '#e9dcc0'); dielen(c, 1432, '#7a5237', 'rgba(40,20,10,.35)'); papier(c, rund(60, 1230, 130, 210, 10), '#5a3b28'); papier(c, schnitt([[85, 1090], [165, 1090], [195, 1190], [55, 1190]], 1, 1), '#ffd98a'); schein(c, 125, 1150, 420, 'rgba(255,200,120,.9)', .5); })] }),
  weltall: () => ({ h: ['#05060f', '#1c1546'], fx: null, e: [ebene(.1, c => sterne(c, 260, 5, H)), ebene(.3, c => { schein(c, 200, 520, 380, 'rgba(255,140,90,.5)', .5); papier(c, kreis(200, 520, 120), '#d97b4f'); c.strokeStyle = '#f0c691'; c.lineWidth = 16; c.beginPath(); c.ellipse(200, 520, 215, 44, -.3, 0, TAU); c.stroke(); }), ebene(1, c => { schein(c, 540, 2300, 1250, 'rgba(110,180,255,.8)', .6); papier(c, kreis(540, 2560, 1120), '#2f74b5'); for (const [x, y, r] of [[260, 1540, 150], [700, 1520, 190], [980, 1660, 130]]) papier(c, schnitt([[x - r, y + 40], [x - r * .3, y - 30], [x + r * .7, y], [x + r, y + 90], [x, y + 130]], 16, x), '#4f9a5b', { sh: 0 }); })] }),
  berg: () => ({ h: ['#3f7fb8', '#d6e9f5'], fx: 'schnee', e: [ebene(.15, c => { papier(c, kreis(250, 420, 80), '#fff6d8'); }), ebene(.35, c => { for (const [x, y, s] of [[100, 600, 1], [900, 520, 1.2], [520, 720, .9]]) { papier(c, schnitt([[x - 520 * s, 1500], [x, y], [x + 520 * s, 1500]], 12, x), '#6f8fae'); papier(c, schnitt([[x - 130 * s, y + 225 * s], [x, y], [x + 130 * s, y + 225 * s], [x + 60 * s, y + 180 * s], [x + 10, y + 250 * s], [x - 50 * s, y + 175 * s]], 5, x + 1), '#f3f8fb', { sh: 0 }); } }), ebene(1, c => huegel(c, 1440, 40, '#eaf2f7', 6))] }),
  hoehle: () => ({ h: ['#191017', '#3b2630'], fx: 'funken', e: [ebene(.4, c => { huegel(c, 1250, 120, '#33212b', 4, 1); schein(c, 860, 1080, 520, 'rgba(255,150,70,.9)', .5); }), ebene(1, c => huegel(c, 1445, 26, '#4a323b', 8)), ebene(1.25, c => { const p = [[-OX, -200], [W + OX, -200]]; for (let x = W + OX; x >= -OX; x -= 90) p.push([x, 60 + R(x) * 260 + Math.abs(x - 540) * .35]); papier(c, schnitt(p, 6, 3), '#120b10'); }, true)] }),
  labor: () => ({ h: ['#b9d3d0', '#d8e8e4'], fx: null, e: [ebene(.8, c => { c.strokeStyle = 'rgba(40,90,90,.14)'; c.lineWidth = 3; for (let x = -OX; x < W + OX; x += 110) { c.beginPath(); c.moveTo(x, -200); c.lineTo(x, 1420); c.stroke(); } for (let y = -200; y < 1420; y += 110) { c.beginPath(); c.moveTo(-OX, y); c.lineTo(W + OX, y); c.stroke(); } papier(c, rund(640, 560, 380, 250, 14), '#22303d'); c.strokeStyle = '#59e08a'; c.lineWidth = 7; c.beginPath(); for (let x = 0; x < 340; x += 8) c.lineTo(660 + x, 690 + Math.sin(x * .09) * 16 + (x % 110 < 16 ? -70 : 0)); c.stroke(); papier(c, rund(60, 640, 360, 26, 6), '#7c8f94'); for (const [x, q] of [[90, '#ee5a3f'], [170, '#5aa9e6'], [250, '#ffc53d'], [330, '#3f9e62']]) { papier(c, rund(x, 545, 52, 95, 12), 'rgba(255,255,255,.75)'); c.fillStyle = q; c.fill(rund(x + 5, 590, 42, 45, 8)); } }), ebene(1, c => { papier(c, schnitt([[-OX, 1430], [W + OX, 1430], [W + OX, H + 200], [-OX, H + 200]], 1, 5), '#8fa9a8'); })] }),
  kueche: () => ({ h: ['#e9bd8d', '#f5dcb4'], fx: null, e: [ebene(.85, c => { raster(c, 'rgba(150,90,50,.15)', 90); fenster(c, 90, 470, 280, 300, () => tagblick(c, 90, 470, 280, 300)); for (const x of [470, 700, 930]) { papier(c, rund(x, 440, 215, 230, 8), '#b8613f'); c.fillStyle = '#f4ead6'; c.fill(kreis(x + 180, 640, 9)); } }), ebene(1, c => { papier(c, rund(-OX, 1150, W + 2 * OX, 300, 0), '#8f4a35'); for (let x = -260; x < 1300; x += 220) papier(c, rund(x, 1195, 195, 215, 8), '#a4573f', { sh: .3 }); papier(c, rund(-OX, 1122, W + 2 * OX, 44, 6), '#f4ead6'); papier(c, rund(800, 1040, 150, 84, 14), '#8b93a7'); dielen(c, 1440, '#d9c7a5', 'rgba(90,60,30,.25)'); })] }),
  schule: () => ({ h: ['#e6dcc0', '#f1e9d2'], fx: null, e: [ebene(.85, c => { papier(c, rund(90, 470, 900, 500, 10), '#8a5a35'); papier(c, rund(115, 495, 850, 450, 4), '#2c5a4a', { sh: 0 }); c.strokeStyle = 'rgba(255,255,255,.55)'; c.lineWidth = 6; c.beginPath(); c.arc(260, 640, 70, 0, TAU); c.moveTo(420, 600); c.lineTo(860, 600); c.moveTo(420, 660); c.lineTo(780, 660); c.moveTo(420, 720); c.lineTo(830, 720); c.stroke(); }), ebene(1, c => { papier(c, rund(-OX, 1400, W + 2 * OX, 36, 0), '#b98a5a'); dielen(c, 1432, '#c89a68', 'rgba(80,45,20,.28)'); papier(c, rund(730, 1170, 330, 40, 6), '#a06a3e'); papier(c, rund(760, 1208, 26, 240, 4), '#7a4e2c'); papier(c, rund(1000, 1208, 26, 240, 4), '#7a4e2c'); })] }),
  buero: () => ({ h: ['#cfd9e4', '#e7edf2'], fx: null, e: [ebene(.85, c => { fenster(c, 130, 430, 820, 480, () => { tagblick(c, 130, 430, 820, 480); for (let i = 0; i < 9; i++) haus(c, 120 + i * 95, 920, 86, 150 + R(i * 4) * 230, '#7f96b5', i + 3); }); }), ebene(1, c => { papier(c, rund(-OX, 1420, W + 2 * OX, 700, 0), '#6d7a90'); papier(c, rund(-40, 1190, 330, 34, 6), '#b98a5a'); papier(c, rund(-20, 1222, 24, 230, 3), '#8a6238'); papier(c, rund(245, 1222, 24, 230, 3), '#8a6238'); papier(c, rund(40, 1050, 180, 120, 8), '#22303d'); papier(c, rund(115, 1168, 30, 26, 2), '#22303d'); papier(c, schnitt([[930, 1330], [1030, 1330], [1015, 1440], [945, 1440]], 1, 2), '#b8613f'); for (const a of [-.7, -.25, .2, .65]) papier(c, kapsel(980, 1330, 980 + Math.sin(a) * 210, 1330 - Math.cos(a) * 210, 40), '#3f9e62'); })] }),
  strasse: () => ({ h: ['#7cc4ea', '#d9f0f7'], fx: null, e: [ebene(.15, c => { papier(c, kreis(860, 420, 85), '#ffd86b'); wolken(c, 5); }), ebene(.65, c => { ['#e2725b', '#f2b84b', '#5fa8a0', '#c98bb0', '#7f9fd0', '#e59a5f'].forEach((q, i) => { const x = -260 + i * 270, h = 420 + R(i * 5) * 170; papier(c, schnitt([[x - 14, 1430 - h], [x + 125, 1300 - h], [x + 264, 1430 - h]], 2, i), '#7c4a3a'); papier(c, rund(x, 1430 - h, 250, h, 2), q); for (let b = 1470 - h; b < 1250; b += 130) for (const a of [40, 150]) papier(c, rund(x + a, b, 62, 80, 4), '#fff3cf', { sh: .4 }); papier(c, rund(x + 92, 1305, 66, 125, 6), '#5a3b28', { sh: .4 }); }); }), ebene(1, c => { papier(c, rund(-OX, 1420, W + 2 * OX, 90, 0), '#c9c4b8'); papier(c, rund(-OX, 1505, W + 2 * OX, 700, 0), '#4b4f63'); c.fillStyle = '#f4ead6'; for (let x = -OX; x < W + OX; x += 220) c.fillRect(x, 1690, 120, 16); })] }),
  strand: () => ({ h: ['#4db4e6', '#cdeff7'], fx: null, e: [ebene(.12, c => { papier(c, kreis(250, 430, 95), '#ffe07a'); wolken(c, 9); }), ebene(.4, c => { papier(c, rund(-OX, 1130, W + 2 * OX, 500, 0), '#2f94c4'); wellen(c, 1240, '#3fa9d6', 4); }), ebene(1, c => { huegel(c, 1420, 16, '#f2d79c', 7); papier(c, schnitt([[930, 1450], [975, 1450], [1010, 1000], [985, 780], [950, 1010]], 6, 3), '#9a6a3f'); for (const a of [-1.9, -1.3, -.6, .1, .8]) { const p = new Path2D(); p.moveTo(988, 790); p.quadraticCurveTo(988 + Math.sin(a) * 170, 690 - Math.cos(a) * 60, 988 + Math.sin(a) * 290, 850 - Math.cos(a) * 90); p.quadraticCurveTo(988 + Math.sin(a) * 160, 790 - Math.cos(a) * 60, 988, 790); papier(c, p, '#3f9e62'); } })] }),
  himmel: () => ({ h: ['#3f8fd6', '#cfe9fb'], fx: null, e: [ebene(.2, c => { papier(c, kreis(820, 430, 95), '#fff0b8'); wolken(c, 3); }), ebene(.6, c => wolken(c, 21, 900)), ebene(1, c => { for (let x = -260; x < 1400; x += 190) papier(c, kreis(x, 1600 + R(x) * 40, 190, 130), '#ffffff'); })] }),
  gericht: () => ({ h: ['#5b3a28', '#7a4e33'], fx: null, e: [ebene(.85, c => { for (const x of [-120, 90, 850, 1060]) { papier(c, rund(x, 420, 110, 860, 6), '#e9dcc0'); papier(c, rund(x - 18, 400, 146, 44, 6), '#f4ead6'); } papier(c, kreis(540, 560, 92), '#c79a3e'); papier(c, rund(330, 800, 420, 330, 8), '#8a5a35'); papier(c, rund(300, 770, 480, 44, 6), '#a06a3e'); }), ebene(1, c => { papier(c, rund(-OX, 1230, 520, 210, 6), '#6a4128'); papier(c, rund(860, 1230, 560, 210, 6), '#6a4128'); dielen(c, 1430, '#4e3020', 'rgba(20,8,0,.4)'); })] }),
  gefaengnis: () => ({ h: ['#3a3d4c', '#565a6b'], fx: null, e: [ebene(.85, c => { for (let y = 380; y < 1430; y += 88) for (let x = -OX + (y / 88 & 1) * 90; x < W + OX; x += 184) papier(c, rund(x, y, 172, 76, 6), R(x + y) > .5 ? '#5d6174' : '#666a7e', { sh: .3, rand: .12 }); fenster(c, 720, 520, 170, 170, () => { c.fillStyle = '#121a36'; c.fillRect(720, 520, 170, 170); mond(c, 820, 590, 34); }); }), ebene(1, c => { papier(c, rund(-OX, 1430, W + 2 * OX, 700, 0), '#2d3040'); papier(c, rund(-60, 1290, 380, 44, 6), '#8b93a7'); }), ebene(1.2, c => { for (let x = -240; x < 1400; x += 210) papier(c, rund(x, -200, 30, H + 400, 12), '#1d202c'); }, true)] }),
  burg: () => ({ h: ['#2b2540', '#8a5a6a'], fx: 'funken', e: [ebene(.3, c => { sterne(c, 50, 6, 700); mond(c, 800, 420, 80); for (const [x, h] of [[60, 620], [330, 460], [620, 700], [930, 520]]) { papier(c, rund(x, 1300 - h, 190, h + 100, 2), '#3b3350'); for (let i = 0; i < 3; i++) papier(c, rund(x + i * 70, 1262 - h, 48, 50, 2), '#3b3350'); papier(c, rund(x + 72, 1370 - h, 44, 84, 22), '#ffd36b', { sh: 0 }); } }), ebene(1, c => { for (let y = 1240; y < 1440; y += 70) for (let x = -OX + (y / 70 & 1) * 70; x < W + OX; x += 150) papier(c, rund(x, y, 140, 62, 6), R(x * y) > .5 ? '#6f6880' : '#7b7390', { sh: .25, rand: .15 }); papier(c, rund(-OX, 1435, W + 2 * OX, 700, 0), '#544d63'); for (const x of [120, 960]) { papier(c, kapsel(x, 1130, x, 1250, 22), '#5a3b28'); schein(c, x, 1090, 330, 'rgba(255,160,70,.9)', .6); papier(c, schnitt([[x - 34, 1130], [x, 1020], [x + 34, 1130]], 4, x), '#ffb03b'); } })] }),
  hoelle: () => ({ h: ['#1d070c', '#8d1f1a'], fx: 'funken', e: [ebene(.35, c => { huegel(c, 1120, 190, '#3a0f14', 4, 1); schein(c, 540, 1250, 800, 'rgba(255,90,30,.9)', .5); }), ebene(.7, c => wellen(c, 1310, '#ff6a2b', 2)), ebene(1, c => { huegel(c, 1450, 20, '#2a0d12', 6); for (const x of [-80, 60, 1010, 1150]) papier(c, schnitt([[x - 60, 1480], [x, 1060 + R(x) * 120], [x + 60, 1480]], 9, x), '#401419'); })] }),
  buehne: () => ({ h: ['#1a1030', '#3a1d58'], fx: null, e: [ebene(.6, c => { for (let i = 0; i < 12; i++) papier(c, schnitt([[-280 + i * 140, -200], [-140 + i * 140, -200], [-150 + i * 140, 1440], [-270 + i * 140, 1440]], 3, i), i % 2 ? '#a3273a' : '#8c1f33', { sh: .3, rand: .1 }); }), ebene(1, c => { papier(c, kreis(540, 1500, 760, 110), '#c9944f'); papier(c, rund(-OX, 1500, W + 2 * OX, 700, 0), '#7a4e2c'); }), ebene(1, c => { for (const [x, q] of [[200, 330], [880, -330]]) { c.fillStyle = 'rgba(255,240,190,.13)'; c.fill(schnitt([[x - 40, -200], [x + 40, -200], [x + q + 230, 1520], [x + q - 230, 1520]], 0, 1)); } }, true)] }),
  flur: () => ({ h: ['#0b0f1d', '#1a2036'], fx: null, e: [ebene(1, c => { papier(c, schnitt([[-OX, -200], [230, 420], [230, 1400], [-OX, H + 200]], 0, 1), '#1c2440'); papier(c, schnitt([[W + OX, -200], [850, 420], [850, 1400], [W + OX, H + 200]], 0, 2), '#1c2440'); papier(c, rund(230, 420, 620, 980, 0), '#232c4d'); papier(c, schnitt([[230, 1400], [850, 1400], [W + OX, H + 200], [-OX, H + 200]], 0, 3), '#2f2430'); papier(c, rund(345, 640, 390, 762, 6), '#3d2a20'); papier(c, rund(370, 665, 340, 735, 4), '#5a3b28'); for (const [y, h] of [[710, 260], [1010, 320]]) papier(c, rund(410, y, 260, h, 6), '#4a3021', { sh: .3 }); papier(c, kreis(672, 1050, 17), '#c79a3e'); schein(c, 540, 1405, 420, 'rgba(255,190,90,.9)', .55); c.fillStyle = '#ffd98a'; c.fillRect(372, 1396, 336, 9); })] }),
  papier: () => ({ h: ['#1c2545', '#131a2e'], fx: null, e: [ebene(.2, c => { for (let i = 0; i < 18; i += 2) { const a = i / 18 * TAU, b = (i + 1) / 18 * TAU; c.fillStyle = 'rgba(255,255,255,.035)'; c.fill(schnitt([[540, 860], [540 + Math.cos(a) * 1900, 860 + Math.sin(a) * 1900], [540 + Math.cos(b) * 1900, 860 + Math.sin(b) * 1900]], 0, i)); } })] }),
};
export const SETS = Object.keys(SETBAU);
const gebaut = {}; const set = n => gebaut[n] ||= (() => { const b = SETBAU[n](); if (LOOK === 'skizze') { b.h = ['#fbf6e9', '#fbf6e9']; for (const e of [...b.e, b.extra].filter(Boolean)) { const o = createCanvas(e.k.width, e.k.height); o.getContext('2d').drawImage(e.k, 0, 0); const x = e.k.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'saturation'; x.fillStyle = '#888'; x.fillRect(0, 0, o.width, o.height); x.globalCompositeOperation = 'destination-in'; x.drawImage(o, 0, 0); } } if (LOOK === 'neon') b.h = ['#05050f', '#12082a']; return b; })();

function teilchen(c, fx, t) {
  const n = { schnee: 95, staub: 40, blasen: 34, funken: 30 }[fx]; if (!n) return;
  for (let i = 0; i < n; i++) {
    const r1 = R(i * 3 + 1), r2 = R(i * 5 + 2), r3 = R(i * 7 + 3);
    if (fx === 'schnee') { const y = (r2 * 2100 + t * (260 + r3 * 420)) % 2100 - 90, x = ((r1 * 1500 - t * (120 + r3 * 260) + Math.sin(t * 2 + i) * 24) % 1500 + 1500) % 1500 - 200; c.fillStyle = `rgba(255,255,255,${.55 + r3 * .4})`; c.fill(kreis(x, y, 4 + r3 * 11)); }
    if (fx === 'staub') { const x = ((r1 * 1400 + t * (60 + r3 * 130)) % 1400) - 160; c.fillStyle = `rgba(255,240,205,${.14 + r3 * .2})`; c.fill(kreis(x, 300 + r2 * 1300 + Math.sin(t + i) * 26, 3 + r3 * 6)); }
    if (fx === 'blasen') { const y = 1960 - (r2 * 2050 + t * (90 + r3 * 190)) % 2050; c.strokeStyle = `rgba(200,240,255,${.35 + r3 * .4})`; c.lineWidth = 4; c.stroke(kreis(r1 * 1080 + Math.sin(t * 1.6 + i) * 22, y, 7 + r3 * 20)); }
    if (fx === 'funken') { const a = .5 + .5 * Math.sin(t * 2.2 + i * 1.7), x = r1 * 1080 + Math.sin(t * .6 + i) * 60, y = 500 + r2 * 1000 + Math.cos(t * .5 + i * 2) * 50; schein(c, x, y, 34, 'rgba(255,215,110,.9)', a * .7); c.fillStyle = `rgba(255,235,160,${a})`; c.fill(kreis(x, y, 5)); }
  }
}

// ---------- Figur „Knick“: Papiermännchen mit Eselsohr; jede Folge ein Pflaster mehr ----------
const MOOD = { ok: { o: .9, m: 'laecheln' }, froh: { o: 1, br: -.1, bh: -10, m: 'lachen' }, frech: { o: .58, br: .25, m: 'schief', bl: .5 }, sorge: { o: 1, br: -.35, bh: -8, m: 'welle', sw: 1 }, panik: { o: 1.2, br: -.5, bh: -20, m: 'schrei', pu: .55, z: 5, sw: 2 }, muede: { o: .4, br: -.2, bh: 8, m: 'strich', ri: 1 }, wut: { o: .75, br: .5, bh: 12, m: 'zaehne' }, schock: { o: 1.25, br: -.1, bh: -28, m: 'oh', pu: .6 }, schlaf: { o: 0, br: -.1, bh: 6, m: 'oh2', zz: 1 }, denk: { o: .7, br: .2, bh: -8, m: 'schief', bl: -.6 }, kalt: { o: .85, br: -.35, bh: -4, m: 'klapper', z: 4, ka: 1 }, tot: { o: 0, x: 1, m: 'strich', ka: 1 } };
const POSE = { steht: { a: [[-14, -6], [14, 6]] }, hoch: { a: [[-158, -172], [158, 172]] }, friert: { a: [[-30, 66], [30, -66]] }, zeigt: { a: [[-14, -6], [100, 92]] }, haelt: { a: [[-34, 48], [34, -48]] }, denkt: { a: [[-14, -6], [42, -150]] }, sitzt: { a: [[-32, 40], [32, -40]], b: [[-60, -4], [60, 4]], y: 58 }, lenkt: { a: [[-44, 24], [44, -24]], b: [[-60, -4], [60, 4]] }, laeuft: { lauf: 1 }, liegt: { a: [[-14, -6], [14, 6]], rot: 1 }, trinkt: { a: [[-14, -6], [58, -128]] } };
export const MOODS = Object.keys(MOOD), POSEN = Object.keys(POSE);
const PFLASTER = [[-58, -92, -.6, 0], [66, 58, .5, 0], [36, 1080, .3, 1], [-84, 30, 1.3, 0], [-48, 1150, -.4, 1], [6, -104, .1, 0], [52, 1190, -.2, 1], [-20, 1040, .7, 1], [92, -20, 1.4, 0], [-62, 88, .2, 0], [10, 1120, -.9, 1], [-60, 1060, 1, 1]];

function gesicht(c, M, t, nurAugen, mund) {
  const zu = !M.x && M.o > 0 && (t % 2.7) > 2.58 ? 0 : M.o;
  for (const s of [-1, 1]) {
    const x = s * 52;
    if (M.x) { c.strokeStyle = P.tinte; c.lineWidth = 11; c.lineCap = 'round'; c.beginPath(); c.moveTo(x - 22, -28); c.lineTo(x + 22, 12); c.moveTo(x + 22, -28); c.lineTo(x - 22, 12); c.stroke(); continue; }
    if (zu <= .05) { c.strokeStyle = P.tinte; c.lineWidth = 9; c.lineCap = 'round'; c.beginPath(); c.arc(x, -14, 28, .25, Math.PI - .25); c.stroke(); }
    else { papier(c, kreis(x, -8, 36, 36 * Math.min(1.15, .35 + zu * .7)), P.weiss, { sh: .4, rand: 0 }); c.save(); c.clip(kreis(x, -8, 36, 36 * Math.min(1.15, .35 + zu * .7))); c.fillStyle = P.tinte; c.fill(kreis(x + (M.bl || 0) * 18 + Math.sin(t * .9) * 4, -6, 16 * (M.pu || 1))); c.fillStyle = '#fff'; c.fill(kreis(x + (M.bl || 0) * 18 + 6, -13, 5 * (M.pu || 1))); c.restore(); }
    if (nurAugen) continue;
    if (M.ri) { c.strokeStyle = 'rgba(80,50,90,.55)'; c.lineWidth = 6; c.beginPath(); c.arc(x, 4, 32, .5, Math.PI - .5); c.stroke(); }
    c.save(); c.translate(x, -62 + (M.bh || 0)); c.rotate((M.br || 0) * -s); papier(c, rund(-32, -8, 64, 16, 5), '#3a2a22', { sh: .3, rand: 0 }); c.restore();
  }
  if (nurAugen) return;
  if (M.ka) { c.fillStyle = 'rgba(70,140,225,.42)'; c.fill(kreis(0, 30, 17)); c.fill(kreis(-88, 40, 24)); c.fill(kreis(88, 40, 24)); }
  c.strokeStyle = P.tinte; c.fillStyle = '#4a1f22'; c.lineWidth = 10; c.lineCap = 'round'; c.beginPath();
  if (mund != null) { const p = kreis(0, 72, 30 - mund * 5, 7 + mund * 27); c.fill(p); c.save(); c.clip(p); c.fillStyle = '#e0605a'; c.fill(kreis(0, 100, 24, 16)); c.fillStyle = '#fff'; c.fillRect(-30, 40, 60, 14); c.restore(); return; }
  const m = M.m, k = m === 'klapper' ? Math.sin(t * 60) * 4 : 0;
  if (m === 'laecheln') { c.moveTo(-34, 56); c.quadraticCurveTo(0, 84, 34, 56); c.stroke(); }
  if (m === 'schief') { c.moveTo(-26, 70); c.quadraticCurveTo(10, 78, 36, 52); c.stroke(); }
  if (m === 'strich') { c.moveTo(-28, 68); c.lineTo(28, 68); c.stroke(); }
  if (m === 'welle') { for (let x = -36; x <= 36; x += 4) c.lineTo(x, 68 + Math.sin(x * .17 + t * 8) * 7); c.stroke(); }
  if (m === 'oh') c.fill(kreis(0, 74, 19, 25)); if (m === 'oh2') c.fill(kreis(0, 72, 10, 12 + Math.sin(t * 2) * 3));
  if (m === 'schrei') { const p = kreis(0, 78, 40, 42); c.fill(p); c.save(); c.clip(p); c.fillStyle = '#fff'; c.fillRect(-40, 34, 80, 17); c.fillStyle = '#e0605a'; c.fill(kreis(0, 118, 30, 18)); c.restore(); }
  if (m === 'lachen') { const p = new Path2D(); p.moveTo(-48, 46); p.lineTo(48, 46); p.quadraticCurveTo(42, 106, 0, 106); p.quadraticCurveTo(-42, 106, -48, 46); c.fill(p); c.save(); c.clip(p); c.fillStyle = '#fff'; c.fillRect(-48, 44, 96, 17); c.fillStyle = '#e0605a'; c.fill(kreis(0, 108, 28, 18)); c.restore(); }
  if (m === 'zaehne' || m === 'klapper') { c.fillStyle = P.weiss; const p = rund(-44, 50 + k, 88, 34, 10); c.fill(p); c.lineWidth = 6; c.stroke(p); c.lineWidth = 4; for (let x = -26; x < 40; x += 18) { c.moveTo(x, 52 + k); c.lineTo(x, 82 + k); } c.moveTo(-42, 67 + k); c.lineTo(42, 67 + k); c.stroke(); }
}
function figur(c, s, o, t, mund) {
  const g = parseFloat(o.gross) || 1, a = Math.floor(t * 12) / 12, b = k => R(Math.floor(t * 7) + k) - .5, M = { ...(MOOD[s.mood] || MOOD.ok) }, Q = POSE[s.pose] || POSE.steht, kl = farbe(o.farbe, 'petrol'), haut = farbe(o.haut, 'kraft'), schal = farbe(o.schal, 'koralle');
  const sw = Math.sin(a * 9), A = Q.lauf ? [[-34 * sw, -34 * sw + 20], [34 * sw, 34 * sw + 20]] : Q.a, B = Q.lauf ? [[30 * sw, 30 * sw - 18], [-30 * sw, -30 * sw - 18]] : Q.b || [[-5, -2], [5, 2]];
  if (s.blick && !M.bl) M.bl = s.blick;
  c.save(); c.translate((s.x ?? 540) - 540, 0); if (g !== 1) { c.translate(540, 1490); c.scale(g, g); c.translate(-540, -1490); }
  if (Q.rot) { c.translate(560, 1345); c.rotate(-Math.PI / 2); c.translate(-540, -1100); } else { c.fillStyle = 'rgba(5,5,20,.28)'; c.fill(kreis(545, 1492, 150, 20)); }
  c.translate((M.z ? Math.sin(a * 75) * M.z : 0) + b(1) * 2.5, (Q.y || 0) + b(2) * 2.5 + (Q.lauf ? -Math.abs(sw) * 14 : 0));
  const glied = (x, y, [w1, w2], l1, l2, br, col, ende) => { const j = b(x) * 2.4, X = x + Math.sin((w1 + j) * GRAD) * l1, Y = y + Math.cos((w1 + j) * GRAD) * l1, U = X + Math.sin((w2 + j) * GRAD) * l2, V = Y + Math.cos((w2 + j) * GRAD) * l2; ende(U, V); papier(c, kapsel(X, Y, U, V, br * .92), col); papier(c, kapsel(x, y, X, Y, br), col); for (const [p, q] of [[x, y], [X, Y]]) { c.fillStyle = '#c79a3e'; c.fill(kreis(p, q, 9)); c.fillStyle = 'rgba(255,255,255,.6)'; c.fill(kreis(p - 3, q - 3, 3)); } };
  const schuh = d => (x, y) => { const p = new Path2D(); p.ellipse(x + d * 14, y + 14, 48, 28, 0, Math.PI, TAU); p.closePath(); papier(c, p, '#25222e'); };
  glied(500, 1225, B[0], 118, 112, 60, '#3c4366', schuh(-1)); glied(580, 1225, B[1], 118, 112, 60, '#3c4366', schuh(1));
  papier(c, schnitt([[462, 992], [618, 992], [642, 1246], [438, 1246]], 2, 5), kl, { bunt: 1 }); c.strokeStyle = 'rgba(0,0,0,.18)'; c.lineWidth = 5; c.beginPath(); c.moveTo(540, 1010); c.lineTo(540, 1240); c.stroke();
  if (s.hand) icon(c, s.hand, 540, 1125, 210, Math.sin(a * 2) * .06);
  const hand = (x, y) => papier(c, kreis(x, y, 28), haut); glied(470, 1022, A[0], 112, 104, 50, kl, hand); glied(610, 1022, A[1], 112, 104, 50, kl, hand);
  if (s.pose === 'trinkt' && s.trink) icon(c, s.trink, 640, 935, 170, -.9);
  const wx = Math.sin(a * 6) * 16; papier(c, schnitt([[600, 982], [636, 976], [730 + wx, 1050 + wx * .6], [700 + wx, 1092]], 3, 2), schal, { bunt: 1 });
  c.save(); c.translate(540, 870); c.rotate(b(5) * .02 + (s.mood === 'muede' ? .09 : 0));
  if (o.kopf) { const [sx, sy, sk, hoch] = cache.get('sitz:' + o.kopf) || [0, 0, 1, 0]; icon(c, o.gesicht !== 'nein' && cache.has('kopf:' + o.kopf) ? 'kopf:' + o.kopf : o.kopf, 0, -14 - hoch, 330); c.save(); c.translate(sx, sy); c.scale(.8 * sk, .8 * sk); if (o.gesicht !== 'nein') gesicht(c, M, t, false, mund); c.restore(); } else {
  const kopf = schnitt([[-108, -122], [52, -122], [118, -56], [118, 104], [92, 126], [-92, 126], [-118, 100], [-118, -104]], 2.5, 9); papier(c, kopf, haut);
  papier(c, schnitt([[52, -122], [118, -56], [58, -50]], 1, 4), '#eccb98', { sh: .5 }); c.strokeStyle = 'rgba(110,70,30,.22)'; c.lineWidth = 4; c.beginPath(); c.moveTo(-118, 60); c.lineTo(-40, 126); c.stroke();
  gesicht(c, M, t, false, mund); }
  if (o.hut) icon(c, o.hut, 0, -178, 190);
  const tape = ([x, y, r]) => { c.save(); c.translate(x, y); c.rotate(r); papier(c, schnitt([[-42, -15], [42, -15], [36, 0], [42, 15], [-42, 15], [-36, 0]], 0, 1), '#f3dfae', { sh: .4, rand: .5 }); c.fillStyle = 'rgba(200,150,90,.35)'; c.fill(rund(-13, -11, 26, 22, 3)); c.restore(); };
  const n = PFLASTER.slice(0, o.pflaster || 0); n.filter(p => !p[3]).forEach(tape);
  for (let i = 0; i < (M.sw || 0) * 2; i++) { const u = (a * .9 + i * .37) % 1; c.fillStyle = '#8fd3f4'; c.globalAlpha = 1 - u; c.fill(kreis((i % 2 ? 1 : -1) * (128 + u * 26), -70 + u * 90, 9, 14)); c.globalAlpha = 1; }
  if (M.zz) for (let i = 0; i < 3; i++) { const u = (t * .45 + i / 3) % 1; c.globalAlpha = 1 - u; text(c, 'Z', 120 + u * 90, -110 - u * 150, 44 + u * 36, '#fff', { um: 10 }); c.globalAlpha = 1; }
  c.restore();
  papier(c, rund(446, 966, 190, 50, 22), schal, { bunt: 1 }); n.filter(p => p[3]).forEach(p => tape([540 + p[0], p[1], p[2]])); c.restore();
}

// ---------- Einschübe (bildfüllende Elemente) ----------
const EIN = {
  gross(c, v, u) { const n = v.length, z = [620, 430, 330, 300][n - 1] || 260, pos = [[[540, 880]], [[300, 880], [780, 880]], [[540, 660], [290, 1040], [790, 1040]], [[300, 660], [780, 660], [300, 1050], [780, 1050]]][n - 1]; v.forEach((i, k) => { const q = u - k * .22; if (q > 0) { if (n === 1) schein(c, 540, 880, 620, 'rgba(255,190,110,.6)', .5); icon(c, i, ...pos[k], z, Math.sin(u * 1.7 + k) * .05, back(q / .3)); } }); },
  karte(c, [kopf, txt, ic], u) { const k = back(u / .32); c.save(); c.translate(540, 860 + (1 - ease(u / .3)) * 260); c.rotate(-.035 + Math.sin(u * 1.3) * .008); c.scale(k, k); papier(c, schnitt([[-430, -270], [430, -270], [430, 270], [-430, 270]], 4, 3), P.papier); papier(c, schnitt([[-430, -270], [430, -270], [430, -158], [-430, -158]], 2, 7), P.koralle, { sh: .4 }); text(c, kopf, -390, -210, 78, P.weiss, { al: 'left' }); if (ic) { icon(c, ic, 275, 55, 250, .06); block(c, txt, -150, 58, 500, 330, P.tinte, { max: 104 }); } else block(c, txt, 0, 58, 780, 330, P.tinte, { max: 124 }); c.restore(); },
  zahl(c, [z, unt], u) { const m = z.match(/^([\d.,]+)(.*)$/); let s = z; if (m && u < .7) { const d = (m[1].split(',')[1] || '').length, w = parseFloat(m[1].replace(/\./g, '').replace(',', '.')); s = (w * ease(u / .7)).toFixed(d).replace('.', ',') + m[2]; } const k = back(u / .3); c.save(); c.translate(540, 850); c.scale(k, k); c.rotate(-.03); papier(c, schnitt([[-470, -210], [470, -225], [455, 215], [-455, 200]], 13, 11), P.gelb); c.font = '290px Baloo'; const br = c.measureText(z).width; text(c, s, 0, 12, Math.min(290, 290 * 850 / br), P.tinte); c.restore(); if (unt && u > .35) { c.save(); c.translate(540, 1135); c.scale(back((u - .35) / .3), back((u - .35) / .3)); c.font = '66px Baloo'; const w = Math.min(960, c.measureText(unt).width + 90); papier(c, rund(-w / 2, -52, w, 104, 18), P.koralle); block(c, unt, 0, 0, w - 50, 100, P.weiss, { max: 66 }); c.restore(); } },
  balken(c, v, u) { const d = v.map(x => { const [n, w] = x.split('='); return [n, parseFloat(w.replace(',', '.')), w]; }), mx = Math.max(...d.map(x => x[1])), b = Math.min(230, 860 / d.length - 40); d.forEach(([n, w, l], i) => { const x = 540 + (i - (d.length - 1) / 2) * (b + 60), h = 640 * w / mx * ease((u - i * .25) / .7); papier(c, schnitt([[x - b / 2, 1150 - h], [x + b / 2, 1150 - h], [x + b / 2, 1150], [x - b / 2, 1150]], 3, i + 2), [P.blau, P.koralle, P.gelb, P.gruen][i % 4]); if (u > i * .25 + .4) text(c, l, x, 1150 - h - 56, 84, P.weiss, { um: 18 }); text(c, n, x, 1205, 54, P.weiss, { um: 14 }); }); },
  koerper(c, v, u, s, t) {
    const k = '#26345e', st = { sh: 1, rand: .55 }; c.save(); c.translate(540, 0); c.scale(1.12, 1.12); c.translate(-540, -70);
    for (const q of [-1, 1]) { papier(c, kapsel(540 + q * 115, 640, 540 + q * 215, 960, 78), k, st); papier(c, kapsel(540 + q * 52, 930, 540 + q * 74, 1260, 96), k, st); } papier(c, rund(410, 580, 260, 400, 90), k, st); papier(c, kreis(540, 455, 118), k, st);
    const ziel = [[540, 440], [330, 950], [750, 950], [468, 1240], [612, 1240]], farb = s.f.blau ? '#6bb8ff' : '#ff6a4d'; if (s.mv === 'raus' || s.mv === 'rein') for (let i = 0; i < 60; i++) { const [x, y] = ziel[i % 5], w = (R(i) + t * .55) % 1, z = s.mv === 'raus' ? w : 1 - w; c.fillStyle = farb; c.globalAlpha = Math.sin(w * Math.PI); c.fill(kreis(lp(560, x, z) + (R(i + 9) - .5) * 34, lp(720, y, z) + (R(i + 5) - .5) * 30, 10)); c.globalAlpha = 1; }
    const ort = { brain: [540, 440, 180], 'anatomical-heart': [562, 720, 170], lungs: [540, 700, 250], bone: [650, 1120, 170], ear: [650, 455, 120], eye: [540, 450, 130], tooth: [540, 520, 90], hand: [330, 960, 130] }; v.forEach((n, i) => { const [x, y, z] = ort[n] || [540, 860, 190]; schein(c, x, y, z * 1.5, s.f.blau ? 'rgba(90,170,255,.9)' : 'rgba(255,120,80,.9)', .5 + .25 * Math.sin(t * 5)); icon(c, n, x, y, z, 0, back((u - i * .3) / .3) * (1 + .05 * Math.max(0, Math.sin(t * 7)))); }); c.restore();
  },
  chat(c, v, u, s) { // v[0] = Gegenüber, dann Nachrichten; „>“ davor = eigene Nachricht (rechts)
    c.fillStyle = '#0d1120'; c.fillRect(-100, -100, W + 200, H + 200); const neu = s.chatAb ?? 1, ms = v.slice(1).map((m, i) => { const ich = m[0] === '>', t = ich ? m.slice(1) : m, { L, z } = passend(c, t, 610, 420, 70, 46); return { ich, L, z, h: L.length * z * 1.05 + 56, w: Math.max(...L.map(l => { c.font = `${z}px Baloo`; return c.measureText(l).width; })) + 80, q: i + 1 < neu ? 1 : (u - .05 - (i + 1 - neu) * .85) / .22 }; }).filter(m => m.q > 0);
    let y = 1290; for (let i = ms.length - 1; i >= 0 && y > 460; i--) { const m = ms[i], q = cl(m.q); y -= (m.h + 26) * (i === ms.length - 1 ? ease(q) : 1); c.save(); c.translate(m.ich ? 960 : 90, y + m.h / 2); c.scale(back(q), back(q)); papier(c, rund(m.ich ? -m.w : 0, -m.h / 2, m.w, m.h, 40), m.ich ? '#2f7df6' : '#2b3353', { sh: .3, rand: .08, bunt: 1 }); m.L.forEach((l, j) => text(c, l, (m.ich ? -m.w : 0) + 40, (j - (m.L.length - 1) / 2) * m.z * 1.05 + 4, m.z, P.weiss, { al: 'left' })); c.restore(); }
    c.fillStyle = '#171d33'; c.fillRect(-100, -100, W + 200, 530); papier(c, kreis(540, 262, 62), P.koralle, { sh: .3, bunt: 1 }); text(c, v[0][0].toUpperCase(), 540, 268, 72, P.weiss); text(c, v[0], 540, 372, 54, P.weiss);
  },
  arena(c, v, u, s) { // Simulation: wer durch die Lücke im Ring fliegt, ist raus
    const S = s.sim, i = Math.min(S.f.length - 1, Math.floor(u * 30)), F = S.f[i], g = S.g[i]; c.strokeStyle = P.weiss; c.lineWidth = 20; c.lineCap = 'round'; c.shadowColor = P.gelb; c.shadowBlur = 26; c.beginPath(); c.arc(540, 860, 440, g[0] + g[1] / 2, g[0] - g[1] / 2 + TAU); c.stroke(); c.shadowBlur = 0;
    S.n.forEach(([n, ic], k) => { const [x, y, raus] = F[k]; if (raus < 1) { c.globalAlpha = 1 - raus; icon(c, ic, 540 + x, 860 + y, S.r * 2.1, x * .004); c.globalAlpha = 1; } const q = Math.min(150, 900 / S.n.length), X = 540 + (k - (S.n.length - 1) / 2) * q; c.globalAlpha = raus ? .3 : 1; icon(c, ic, X, 1420, q * .72); text(c, n, X, 1420 + q * .56, Math.min(34, q * .24), P.weiss, { um: 8 }); c.globalAlpha = 1; if (raus) text(c, '✕', X, 1424, q * .9, P.rot, { um: 10 }); });
  },
  groesse(c, v, u, s) { // Größenvergleich: Kamera fährt vom Kleinsten zum Größten
    const d = v.map(x => { const [n, r] = x.split('='), [w, ic] = r.split('~'); return { n, w, ic, h: parseFloat(w.replace(',', '.')) }; }); let x = 0; d.forEach((e, i) => { if (i) x += (d[i - 1].h + e.h) * .62; e.x = x; }); const p = cl(u / (s.d * .92)) * (d.length - 1), i = Math.min(d.length - 2, Math.floor(p)), k = ease(p - i), A = d[i], B = d[i + 1] || A, hh = Math.exp(lp(Math.log(A.h), Math.log(B.h), k)), z = 640 / hh, X = lp(A.x, B.x, k);
    papier(c, rund(-200, 1190, 1480, 14, 6), P.papier, { sh: 0 }); d.forEach((e, j) => { const q = e.h * z, xx = 540 + (e.x - X) * z; if (q < 3 || xx + q < -100 || xx - q > 1180) return; icon(c, e.ic, xx, 1190 - q / 2, q); if (q > 130) { text(c, e.n, xx, 1190 - q - 110, 64, P.weiss, { um: 16 }); text(c, e.w, xx, 1190 - q - 46, 52, P.gelb, { um: 14 }); } });
  },
  wahl(c, v, u, s, t) { const h = Math.min(230, 720 / v.length - 24); v.forEach((x, i) => { const [nr, r] = x.split('='), [txt, ic] = r.split('~'), q = back((u - i * .28) / .3); if (u < i * .28) return; c.save(); c.translate(540, 520 + (i + .5) * (h + 28)); c.scale(q, q); c.rotate((R(i + 3) - .5) * .03); papier(c, schnitt([[-455, -h / 2], [455, -h / 2], [455, h / 2], [-455, h / 2]], 3, i + 4), P.papier); papier(c, kreis(-372, 0, h * .36), [P.koralle, P.petrol, P.lila, P.gelb][i % 4], { sh: .5 }); text(c, nr, -372, h * .03, h * .5, P.weiss); if (ic) icon(c, ic, 356, 0, h * .78); block(c, txt, ic ? -5 : 60, 4, ic ? 540 : 700, h - 40, P.tinte, { max: 76 }); c.restore(); }); if (s.f.zaehler) { const r = cl(1 - (t - s.t0) / s.d), n = Math.ceil(r * 3); c.save(); c.translate(900, 380); papier(c, kreis(0, 0, 92), P.nacht); c.strokeStyle = P.gelb; c.lineWidth = 18; c.lineCap = 'round'; c.beginPath(); c.arc(0, 0, 74, -Math.PI / 2, -Math.PI / 2 + TAU * r); c.stroke(); text(c, String(Math.max(1, n)), 0, 8, 110, P.weiss); c.restore(); } },
  teaser(c, v, u) { c.fillStyle = 'rgba(8,8,20,.6)'; c.fillRect(0, 0, W, H); const k = back(u / .35); text(c, v[0], 540, 640, 74 * k, P.weiss, { um: 16 }); block(c, v[1] || '', 540, 850, 940, 330, P.koralle, { max: 210, um: 26, umcol: '#fffaf0' }); if (v[2]) block(c, v[2], 540, 1085, 860, 130, P.weiss, { max: 66, um: 14 }); if (u > .5) { c.save(); c.translate(540, 1500); const q = back((u - .5) / .3) * (1 + .03 * Math.sin(u * 7)); c.scale(q, q); papier(c, rund(-330, -58, 660, 116, 58), P.koralle); text(c, v[3] || 'Folgen für die nächste Folge', 0, 5, 46, P.weiss); c.restore(); } },
};
function stempel(c, s, u, gut) { const k = u < .14 ? lp(2.6, 1, ease(u / .14)) : 1; c.save(); c.translate(540, 900); c.rotate(-.2); c.scale(k, k); c.globalAlpha = cl(u / .08); c.font = '190px Baloo'; const w = Math.min(960, c.measureText(s).width + 90), col = gut ? P.gruen : P.rot; c.fillStyle = 'rgba(255,250,240,.93)'; c.fill(schnitt([[-w / 2, -125], [w / 2, -125], [w / 2, 125], [-w / 2, 125]], 5, 8)); c.strokeStyle = col; c.lineWidth = 16; c.stroke(rund(-w / 2 + 16, -109, w - 32, 218, 20)); text(c, s, 0, 14, Math.min(190, 190 * 860 / (w - 90)), col); c.restore(); }

// ---------- Kamera + Gesamtbild ----------
const KAM = { weit: [1010, 1], halb: [960, 1.5], nah: [905, 2.15], gesicht: [885, 3] };
export const KAMERA = Object.keys(KAM), FAHRT = ['rein', 'raus', 'links', 'rechts', 'wackel'];
const hk = {}, hilf = (w, h) => hk[w] ||= createCanvas(w, h);
const weltK = createCanvas(W, H), weltC = weltK.getContext('2d');
let koern; const korn = () => koern ||= [0, 1, 2].map(q => { const k = createCanvas(300, 300), c = k.getContext('2d'), d = c.createImageData(300, 300); for (let i = 0; i < d.data.length; i += 4) { const v = R(i * .37 + q * 91) * 255; d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 26; } c.putImageData(d, 0, 0); return k; });

function welt(c, s, t, cast) {
  const u = t - s.t0, p = cl(u / s.d), B = set(s.set), liegt = s.fig && s.leute.length === 1 && s.leute[0].pose === 'liegt';
  const n = s.fig ? s.leute.length : 0, XS = n < 2 ? [540] : n === 2 ? [365, 715] : n === 3 ? [235, 540, 845] : [170, 415, 665, 910], fx0 = XS[Math.min(s.fokus || 0, XS.length - 1)], eng = ['nah', 'gesicht'].includes(s.cam), weg = i => eng && n === 2 && i !== (s.fokus || 0); // Dialog nah: nur wer dran ist, sonst ragt der andere halb ins Bild
  let [cy, z] = KAM[s.cam] || KAM.halb, cx = n > 1 && eng ? fx0 : 540; if (n > 2 && s.cam === 'halb') { cy = 940; z = 1.1; } if (s.ein) { cy = 960; z = 1.04; } if (liegt) { cy = lp(1200, 1330, cl((z - 1) / 1.5)); cx = lp(540, 330, cl((z - 1) / .8)); }
  z *= s.mv === 'raus' && !s.ein ? 1.12 - .12 * ease(p) : 1 + (s.mv === 'rein' ? .16 : .045) * ease(p); if (s.mv === 'links') cx -= 90 * (p - .5); if (s.mv === 'rechts') cx += 90 * (p - .5);
  if (s.mv === 'wackel' || s.stamp && u < .3) { const w = s.stamp ? 16 * (1 - u / .3) : 9; cx += (R(Math.floor(t * 24)) - .5) * w * 2 / z; cy += (R(Math.floor(t * 24) + 7) - .5) * w * 2 / z; }
  const auf = d => { const q = 1 + (z - 1) * d, fx = 540 + (cx - 540) * d, fy = lp(960, cy, d); c.setTransform(q, 0, 0, q, 540 - fx * q, 960 - fy * q); };
  c.setTransform(1, 0, 0, 1, 0, 0); const g = c.createLinearGradient(0, 0, 0, 1400); g.addColorStop(0, B.h[0]); g.addColorStop(1, B.h[1]); c.fillStyle = g; c.fillRect(0, 0, W, H);
  if (s.foto && cache.get(s.foto)) { const im = cache.get(s.foto), q = Math.max(W / im.width, H / im.height) * (1 + .1 * p); c.drawImage(im, 540 - im.width * q / 2, 960 - im.height * q / 2, im.width * q, im.height * q); } else for (const e of B.e) if (!e.vorn) { auf(e.d); c.drawImage(e.k, -OX, -200); }
  auf(1); if (!s.foto) B.drin?.(c);
  const tg = Math.floor(t * 12) / 12;
  if (n) {
    const kl = back(u / .22), seite = n > 1 ? [[540, 1230, 180], [540, 960, 170], [130, 1130, 190], [950, 1130, 190]] : [[835, 1120, 270], [245, 1130, 250], [840, 790, 220], [240, 800, 210]], ww = s.woerter?.find(w => t >= w.a && t < w.b);
    if (s.neu && u < .22) { c.translate(540, 1480); c.scale(1, lp(.86, 1, kl)); c.translate(-540, -1480); }
    s.leute.forEach((f, i) => weg(i) || figur(c, { ...f, x: XS[i], blick: n > 1 ? [.6, n > 2 ? .2 : -.6, -.6, -.6][i] : 0 }, cast[f.wer] || {}, t + i * .37, ww && s.redet === f.wer ? .25 + .75 * Math.abs(Math.sin((t - ww.a) * 19)) : null));
    // Dinge liegen in Bildschirm-Koordinaten: bei jeder Kamera ganz im Bild, über den Untertiteln und nicht unter der Anzeige
    c.setTransform(1, 0, 0, 1, 0, 0); const rein = (v, a, b) => Math.max(a, Math.min(b, v)), auftritt = d => back((u - d) / .3) * (u > d ? 1 : 0);
    s.props.forEach((k, i) => { const [x, y, q] = seite[i % 4], g = Math.min(q * z, 300), h = g * .56; icon(c, k, rein(540 + (x - cx) * z, h + 24, W - 40 - h), rein(960 + (y - cy) * z, 440 + h, 1240 - h) + Math.sin(tg * 2.2 + i) * 9, g, Math.sin(tg * 1.6 + i * 2) * .07, auftritt(.12 + i * .15)); });
    s.ueber.forEach((k, i) => { const g = Math.min(190 * z, 290), h = g * .56; icon(c, k, rein(540 + (fx0 - cx) * z + (eng ? 170 : 0) + (i - (s.ueber.length - 1) / 2) * g * 1.08, h + 24, W - 24 - h), rein(960 + (640 - cy) * z, 250 + h, 900) + Math.sin(tg * 2.4 + i) * 10, g, Math.sin(tg * 2 + i) * .08, auftritt(.1)); });
  }
  if (B.extra && !s.foto) { auf(1); c.drawImage(B.extra.k, -OX, -200); }
  if (!s.foto) for (const e of B.e) if (e.vorn) { auf(e.d); c.drawImage(e.k, -OX, -200); }
  c.setTransform(1, 0, 0, 1, 0, 0); if (!s.foto) teilchen(c, B.fx, t); if (s.f.nacht) { c.save(); c.globalCompositeOperation = 'multiply'; c.fillStyle = '#39437f'; c.fillRect(0, 0, W, H); c.restore(); }
  if (s.f.dunkel) { c.fillStyle = 'rgba(4,5,16,.84)'; c.fillRect(0, 0, W, H); if (n && !s.ein) s.leute.forEach((f, i) => { if (weg(i)) return; auf(1); c.translate(XS[i], 870 + (POSE[f.pose]?.y || 0)); gesicht(c, MOOD[f.mood] || MOOD.ok, t, true); c.setTransform(1, 0, 0, 1, 0, 0); }); }
  if (s.ein) { if (s.set !== 'papier') { c.fillStyle = 'rgba(10,13,32,.62)'; c.fillRect(0, 0, W, H); } const fest = ['chat', 'arena', 'groesse'].includes(s.ein), q = fest ? 1 : .95 * (1 + .03 * p); c.setTransform(q, 0, 0, q, (fest ? 540 : 527) - 540 * q, 880 * (1 - q)); EIN[s.ein](c, s.wert, s.steht ? u + 9 : u, s, t); c.setTransform(1, 0, 0, 1, 0, 0); }
  if (s.stamp) stempel(c, s.stamp, u, s.f.gut);
  if (s.jahr) { c.save(); c.globalCompositeOperation = 'color'; c.fillStyle = '#a8814a'; c.fillRect(0, 0, W, H); c.restore(); c.strokeStyle = '#efe2c2'; c.lineWidth = 70; c.strokeRect(0, 0, W, H); c.save(); c.translate(780, 330); c.rotate(.05); papier(c, rund(-150, -60, 300, 120, 8), P.papier); text(c, s.jahr, 0, 6, 96, P.tinte); c.restore(); }
  const vg = c.createRadialGradient(540, 900, 620, 540, 960, 1300); vg.addColorStop(0, 'rgba(0,0,0,0)'); vg.addColorStop(1, 'rgba(0,0,10,.5)'); c.fillStyle = vg; c.fillRect(0, 0, W, H);
  c.save(); c.globalCompositeOperation = 'overlay'; c.fillStyle = c.createPattern(korn()[Math.floor(t * 4) % 3], 'repeat'); if (LOOK !== 'comic' && LOOK !== 'neon') c.fillRect(0, 0, W, H); c.restore();
  if (LOOK === 'pixel') { const k = hilf(216, 384), x = k.getContext('2d'); x.drawImage(weltK, 0, 0, 216, 384); c.save(); c.imageSmoothingEnabled = false; c.drawImage(k, 0, 0, W, H); c.restore(); }
  if (LOOK === 'vhs') {
    const k = hilf(W, H), x = k.getContext('2d'); for (const [col, dx] of [['#ff2a2a', 9], ['#1ad0ff', -9]]) { x.globalCompositeOperation = 'source-over'; x.drawImage(weltK, 0, 0); x.globalCompositeOperation = 'multiply'; x.fillStyle = col; x.fillRect(0, 0, W, H); c.save(); c.globalCompositeOperation = 'screen'; c.globalAlpha = .26; c.drawImage(k, dx, 0); c.restore(); }
    for (let i = 0; i < 3; i++) { const y = R(Math.floor(t * 6) + i * 9) * H, h = 20 + R(i + Math.floor(t * 6)) * 60; c.drawImage(weltK, 0, y, W, h, (R(y) - .5) * 40, y, W, h); } c.fillStyle = 'rgba(0,0,0,.2)'; for (let y = Math.floor(t * 30) % 6; y < H; y += 6) c.fillRect(0, y, W, 2); if (t % 1 < .6) { c.fillStyle = '#ff3b30'; c.fill(kreis(800, 236, 13)); } text(c, 'REC', 826, 240, 46, '#fff', { al: 'left', um: 8 });
  }
}
function anzeige(c, tl, t) { // Zähler oben links: der „rote Faden“, der durch das Video zieht
  const i = tl.hud.findLastIndex(h => h.t <= t + 1e-6), h = tl.hud[i]; if (!h?.wert && !tl.marke) return; if (!h?.wert) { c.save(); c.translate(70, 300); c.font = '34px Baloo'; papier(c, rund(0, -96, c.measureText(tl.marke).width + 36, 50, 10), P.koralle, { sh: .5, bunt: 1 }); text(c, tl.marke, 18, -69, 34, P.weiss, { al: 'left' }); c.restore(); return; } const v = tl.hud[i - 1], u = t - h.t; let w = h.wert;
  const zahl = x => { const m = x?.match(/^(-?\d[\d.,]*)(.*)$/); if (!m) return null; const tsd = /^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(m[1]); return [parseFloat((tsd ? m[1].replace(/\./g, '') : m[1]).replace(',', '.')), m[2], (m[1].split(',')[1] || '').length, tsd]; }, a = zahl(v?.wert), b = zahl(h.wert);
  if (a && b && a[1] === b[1] && u < .8) { w = lp(a[0], b[0], ease(u / .8)).toFixed(b[2]).replace('.', ','); if (a[3] || b[3]) w = w.replace(/\B(?=(\d{3})+(?!\d))/g, '.'); w += b[1]; } // zählt sichtbar hoch oder runter
  const k = 1 + .22 * Math.max(0, 1 - u / .35), st = h.stand, col = st == null ? P.weiss : st > .66 ? '#7ddc9a' : st > .33 ? P.gelb : '#ff6b57';
  c.save(); c.translate(70, 300); c.scale(k, k); if (tl.marke) { c.font = '34px Baloo'; const b2 = c.measureText(tl.marke).width + 36; papier(c, rund(0, -96, b2, 50, 10), P.koralle, { sh: .5 }); text(c, tl.marke, 18, -69, 34, P.weiss, { al: 'left' }); }
  text(c, w, 0, 22, 104, col, { al: 'left', um: 20 }); if (h.name) text(c, h.name, 4, 92, 38, P.weiss, { al: 'left', um: 12 }); if (st != null) { const v0 = v?.stand ?? st, q = lp(v0, st, ease(u / .8)); papier(c, rund(0, 122, 330, 26, 13), 'rgba(10,12,28,.75)', { sh: 0, rand: .5 }); c.fillStyle = col; c.fill(rund(4, 126, Math.max(18, 322 * q), 18, 9)); } c.restore();
}
function untertitel(c, tl, t) { const k = tl.cap.find(k => t >= k.a && t < k.b); if (!k) return; const u = t - k.a, z = (k.hl ? 112 : 92) * (k.hl ? lp(.8, 1, back(u / .16)) : lp(.92, 1, back(u / .12))), s = k.hl ? k.s.toUpperCase() : k.s; c.font = `${z}px Baloo`; const w = c.measureText(s).width, q = w > 860 ? z * 860 / w : z; text(c, s, 540, 1318, q, k.hl ? P.gelb : '#fff', { um: 24 }); }

let letzte = -1;
export function zeichne(c, tl, t) {
  const tw = Math.floor(t * 15 + 1e-6) / 15; let s = tl.shots.findLast(s => s.t0 <= tw + 1e-6) || tl.shots[0];
  if (tw !== letzte) { welt(weltC, s, Math.max(tw, s.t0), tl.cast); letzte = tw; }
  c.setTransform(1, 0, 0, 1, 0, 0); c.drawImage(weltK, 0, 0); if (s.ein !== 'teaser' && s.ein !== 'chat') anzeige(c, tl, t); if (!s.stumm) untertitel(c, tl, t);
  if (s.f.blitz && t - s.t0 < .12) { c.fillStyle = `rgba(255,255,255,${1 - (t - s.t0) / .12})`; c.fillRect(0, 0, W, H); }
}
