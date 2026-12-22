// Die Uhr über dem Kopf: zeigt die echte Restzeit des Videos. Pausen halten sie an, Sprünge (+5, −1) sind so eingerechnet, dass sie genau am Ende null ist.
const aktiv = (u, t) => u.pausen.reduce((s, [a, b]) => s - Math.max(0, Math.min(t, b) - a), t);
export const rest = (u, t) => aktiv(u, u.ende) - aktiv(u, t) - u.spruenge.reduce((s, [a, n]) => s + (a > t + 1e-6 ? n : 0), 0);
export const uhrtext = x => { const n = Math.ceil(x - 1e-3), a = Math.abs(n); return (n < 0 ? '-' : '') + Math.floor(a / 60) + ':' + String(a % 60).padStart(2, '0'); };

// ---------- Augen des Zuschauers (2D-Lider in bild.mjs und das Riesengesicht in fenster.js) ----------
const sanft = x => (x = Math.max(0, Math.min(1, x)), x * x * (3 - 2 * x));
export const DU = ['zuschauer', 'klo'], nieszeit = s => +s.trick?.wert?.[0] || .33;
const zwinkern = u => u < 0 ? 0 : u < .09 ? sanft(u / .09) : u < .15 ? 1 : 1 - sanft((u - .15) / .15);
export function lider(s, t, u) { // [links, rechts], 0 offen … 1 zu
  const { art: a, wert: w = [] } = s.trick || {}; if (a === 'blinzel') { const z = Math.max(...(w[0] || '0').split(',').map(o => zwinkern(u - .04 - o))); return [z, z]; }
  if (a === 'zwinker') { const l = (s.woerter || []).filter(x => x.a <= t + .02 && /^(left|right|links|rechts)/i.test(x.s.replace(/\W/g, ''))).at(-1); if (!l) return [0, 0]; const v = t - l.a, z = v < .08 ? sanft(v / .08) : v < .5 ? 1 : 1 - sanft((v - .5) / .12); return /^l/i.test(l.s.replace(/\W/g, '')) ? [z, 0] : [0, z]; }
  if (a === 'niesen') { const n = u - nieszeit(s), z = n < -.03 ? .35 * sanft((n + .33) / .3) : n < .03 ? .35 + .65 * (n + .03) / .06 : n < .29 ? 1 : 1 - sanft((n - .29) / .2); return [z, z]; } return [0, 0]; }
