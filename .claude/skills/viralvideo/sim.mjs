// sim.mjs – Arena: Figuren prallen in einem Ring umher; wer durch die wandernde Lücke fliegt, ist raus.
// Der Sieger wird nicht ausgesucht: gewählt wird nur ein Durchlauf, der spannend genug und 20–38 s lang ist.
const TAU = Math.PI * 2, zufall = s => () => (s = s * 16807 % 2147483647) / 2147483647;
function lauf(n, seed) {
  const z = zufall(seed), r = n > 6 ? 54 : 66, R = 440, K = [...Array(n)].map((_, i) => { const a = i / n * TAU + z(), w = z() * TAU; return { x: Math.cos(a) * 240, y: Math.sin(a) * 240, vx: Math.cos(w), vy: Math.sin(w), raus: 0 }; }), f = [], g = [], ev = [];
  let lu = z() * TAU, dreh = z() > .5 ? .8 : -.8, t = 0, ende = -1, zuletzt = 0;
  for (let i = 0; i < 1500; i++) {
    for (let q = 0; q < 8; q++) {
      const dt = 1 / 240, v = Math.min(900, 500 + t * 11), br = Math.min(1.7, .55 + t * .022); t += dt; lu += dreh * dt;
      for (const k of K) { const l = Math.hypot(k.vx, k.vy) || 1; k.vx /= l; k.vy /= l; k.x += k.vx * v * dt; k.y += k.vy * v * dt; if (k.raus) k.raus = Math.min(1, k.raus + dt * 1.5); }
      for (const k of K) if (!k.raus) { const d = Math.hypot(k.x, k.y); if (d > R - r) { const da = ((Math.atan2(k.y, k.x) - lu + Math.PI) % TAU + TAU) % TAU - Math.PI, p = (k.vx * k.x + k.vy * k.y) / d; if (Math.abs(da) < br / 2 - .06) { if (d > R + 8) { k.raus = .001; zuletzt = t; ev.push([t, 'raus']); } } else if (p > 0) { k.vx -= 2 * p * k.x / d + (z() - .5) * .12; k.vy -= 2 * p * k.y / d + (z() - .5) * .12; k.x *= (R - r) / d; k.y *= (R - r) / d; ev.push([t, 'prall']); } } }
      for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) { const A = K[a], B = K[b]; if (A.raus || B.raus) continue; const dx = B.x - A.x, dy = B.y - A.y, d = Math.hypot(dx, dy) || 1; if (d < 2 * r) { const nx = dx / d, ny = dy / d, p = (A.vx - B.vx) * nx + (A.vy - B.vy) * ny, u = (2 * r - d) / 2; A.x -= nx * u; A.y -= ny * u; B.x += nx * u; B.y += ny * u; if (p > 0) { A.vx -= p * nx; A.vy -= p * ny; B.vx += p * nx; B.vy += p * ny; ev.push([t, 'prall']); } } }
    }
    f.push(K.map(k => [Math.round(k.x), Math.round(k.y), +k.raus.toFixed(2)])); g.push([+lu.toFixed(3), +Math.min(1.7, .55 + t * .022).toFixed(3)]);
    const drin = K.filter(k => !k.raus).length; if (!drin) return null; if (drin === 1 && ende < 0) ende = i + 40; if (i === ende) return { f, g, ev, r, d: f.length / 30, sieger: K.findIndex(k => !k.raus), finale: zuletzt - (ev.filter(e => e[1] === 'raus').at(-2)?.[0] ?? 0), erst: ev.find(e => e[1] === 'raus')[0] };
  }
  return null;
}
export function arena(liste, text) {
  let h = 7; for (const c of text + liste.join()) h = (h * 31 + c.charCodeAt(0)) % 2147483646 + 1; const n = liste.map(x => x.split('~').map(y => y.trim())); let gut = null;
  for (let i = 0; i < 600; i++) { const s = lauf(n.length, (h + i * 7919) % 2147483646 + 1); if (!s) continue; if (s.d >= 20 && s.d <= 38 && s.erst < 7 && s.finale > 3.5) { gut = s; break; } if (!gut || Math.abs(s.d - 28) < Math.abs(gut.d - 28)) gut = s; }
  return { ...gut, n };
}
