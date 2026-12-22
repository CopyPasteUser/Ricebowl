#!/usr/bin/env node
// video.mjs – aus einer Storyboard-Textdatei wird ein fertiges Hochkant-Video (1080x1920, 30 fps).
//   vv bogen folge.txt      prüfen + Kontaktbogen (ein Bild je Einstellung)
//   vv bild folge.txt 12    eine Einstellung größer ansehen
//   vv video folge.txt      fertiges Video + Posting-Text
import fs from 'node:fs'; import path from 'node:path'; import os from 'node:os'; import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';
import { createCanvas } from '@napi-rs/canvas';
import * as B from './bild.mjs'; import { arena } from './sim.mjs';

const HIER = path.dirname(fileURLToPath(import.meta.url)), FPS = 30, SR = 44100;
const KOPF = ['titel', 'marke', 'stimme', 'look', 'figur', 'ton', 'post', 'quelle'], EIN = ['karte', 'zahl', 'balken', 'koerper', 'chat', 'wahl', 'teaser', 'arena', 'groesse'], KLANG = ['klopfen', 'alarm', 'applaus', 'donner', 'herz', 'wumm', 'ding', 'wisch', 'pop'];
const ART = { set: B.SETS, mood: B.MOODS, pose: B.POSEN, cam: B.KAMERA, mv: B.FAHRT, f: ['dunkel', 'nacht', 'blitz', 'blau', 'stumm'] };
const GESTE = ['zeigt', 'haelt', 'hoch', 'denkt', 'trinkt'], frei = s => s.replace(/_/g, ' ').trim(), num = s => parseFloat(String(s).replace(',', '.'));
const ascii = s => s.toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss');
const norm = s => s.toLowerCase().normalize('NFKD').replace(/[^\p{L}\p{N}]/gu, '');
const nahe = (w, l) => l.map(x => { let d = Math.abs(x.length - w.length); for (let i = 0; i < Math.min(x.length, w.length); i++) d += x[i] !== w[i]; return [d, x]; }).sort((a, b) => a[0] - b[0]).slice(0, 3).map(x => x[1]);

// ---------- Storyboard lesen ----------
function lies(datei) {
  const k = { dir: path.dirname(path.resolve(datei)), titel: path.basename(datei).replace(/\.\w+$/, ''), marke: '', stimme: 'edge de-DE-ChristophNeural +12%', look: 'papier', ton: 'puls', post: '', quelle: [], cast: { knick: {} } }, shots = [], fehler = [];
  let vor = { set: 'papier', leute: [{ wer: 'knick', mood: 'ok', pose: 'steht' }], cam: 'nah', fokus: 0 }, hud = null, anfang = true, sieg = null;
  fs.readFileSync(datei, 'utf8').split('\n').forEach((roh, i) => {
    const z = roh.trim(), nr = i + 1; if (!z || z[0] === '#') return;
    const m = z.match(/^([a-z]+)\s*:\s*(.+)$/), q = m?.[1];
    if (q === 'quelle') { k.quelle.push(m[2]); return; }
    if (anfang && m) { if (q === 'figur') { const [n, ...r] = m[2].split(/\s+/); k.cast[ascii(n)] = { ...k.cast[ascii(n)], ...Object.fromEntries(r.map(x => x.split('='))) }; } else if (KOPF.includes(q)) k[q] = m[2]; else fehler.push(`Z${nr}: Kopfzeile „${q}“ kenne ich nicht (${KOPF.join(', ')})`); return; }
    if (z[0] === '@') { const h = z.match(/^@(\S*)\s*([^|]*?)\s*(?:\|\s*([\d.,]+))?$/); if (!h) fehler.push(`Z${nr}: Anzeige so schreiben: @NAME Wert | 0.8`); else hud = { name: frei(h[1]), wert: h[1] === 'aus' ? '' : h[2], stand: h[3] ? num(h[3]) : null }; return; }
    anfang = false;
    const p = z.indexOf('|'); let txt = (p < 0 ? z : z.slice(0, p)).trim(), bild = p < 0 ? '=' : z.slice(p + 1).trim() || '=', sp = null; const sm = txt.match(/^([A-ZÄÖÜ][A-ZÄÖÜ0-9]+):\s*(.*)$/);
    if (sm) { sp = ascii(sm[1]); txt = sm[2]; if (sp !== 'ich' && !k.cast[sp]) fehler.push(`Z${nr}: Figur ${sm[1]} fehlt im Kopf, z. B. „figur: ${sp} farbe=lila stimme=de-DE-TanjaNeural“`); }
    if (sieg) { txt = txt.replace(/\{sieger\}/g, sieg[0]); bild = bild.replace(/([+^*])\{sieger\}/g, '$1' + sieg[1]).replace(/\{sieger\}/g, sieg[0]); }
    const still = txt.match(/^\[(sim|[\d.,]+)\]$/), s = bau(bild, vor, k, m => fehler.push(`Z${nr}: ${m}`), sp); s.nr = nr; s.hud = hud; hud = null;
    if (s.ein === 'arena' && !s.weiter) { if (s.wert.length < 2 || s.wert.some(w => !w.includes('~'))) fehler.push(`Z${nr}: arena braucht Name~symbol;Name~symbol`); else { s.sim = arena(s.wert, k.titel); sieg = s.sim.n[s.sim.sieger]; } }
    if (still) { s.d = still[1] === 'sim' ? s.sim?.d || 1 : num(still[1]); s.woerter = []; if (s.ein === 'wahl') s.f.zaehler = true; }
    else { let hl = false; s.woerter = txt.split(/\s+/).map(w => { const h = hl || w[0] === '*' || /^[„"(]\*/.test(w); for (const c of w) if (c === '*') hl = !hl; return { s: w.replace(/\*/g, ''), hl: h }; }).filter(w => w.s); }
    shots.push(s); vor = s;
  });
  if (!shots.length) fehler.push('keine einzige Einstellung gefunden (Format: Text | Bild)');
  if (!B.LOOKS.includes(k.look)) fehler.push(`look: „${k.look}“ gibt es nicht (${B.LOOKS.join(', ')})`);
  for (let i = 0; i < shots.length; i++) if (shots[i].chatAuto) { // Chat: jede Sprecherzeile wird eine Nachricht
    let j = i; while (shots[j]?.chatAuto) j++; const wer = shots.slice(i, j).find(s => s.redet && s.redet !== 'ich')?.redet || 'unbekannt', v = [wer[0].toUpperCase() + wer.slice(1)];
    for (const s of shots.slice(i, j)) { s.chatAb = v.length; if (s.redet && s.woerter.length) { v.push((s.redet === 'ich' ? '>' : '') + s.woerter.map(w => w.s).join(' ')); s.f = { ...s.f, stumm: true }; } s.wert = [...v]; s.steht = false; s.weiter = 0; } i = j - 1;
  }
  return { k, shots, fehler };
}
function bau(bild, vor, k, f, sp) {
  const schnitt = sp && sp !== vor.redet && !vor.ein && vor.leute.length > 1 && vor.leute.some(l => l.wer === sp);
  if (bild === '=' && !schnitt) return { ...vor, steht: true, neu: false, stamp: null, klang: null, redet: sp, f: { ...vor.f, stumm: false, blitz: false, zaehler: false }, weiter: (vor.weiter || 0) + 1 };
  const ruhig = l => ({ ...l, pose: GESTE.includes(l.pose) ? 'steht' : l.pose, hand: null, trink: null }), s = { set: vor.set, foto: vor.foto, leute: vor.leute.map(ruhig), cam: null, mv: null, ein: null, wert: [], props: [], ueber: [], f: {}, redet: sp, nr2: (vor.nr2 || 0) + 1 }; let fig = true, cur = null, genannt = false;
  const wen = () => cur ||= s.leute.find(l => l.wer === sp) || s.leute[0] || (s.leute.push({ wer: 'knick', mood: 'ok', pose: 'steht' }), s.leute[0]);
  for (const w0 of bild.split(/\s+/).filter(x => x !== '=')) {
    const t = w0.indexOf(':'), key = ascii(t < 0 ? w0 : w0.slice(0, t)), val = t < 0 ? '' : w0.slice(t + 1);
    if (w0[0] === '+') s.props.push(w0.slice(1)); else if (w0[0] === '^') s.ueber.push(w0.slice(1));
    else if (w0[0] === '*') { if (s.ein !== 'gross') { s.ein = 'gross'; s.wert = []; } s.wert.push(w0.slice(1)); }
    else if (key === 'chat' && !val) { s.ein = 'chat'; s.chatAuto = true; }
    else if (val && EIN.includes(key)) { s.ein = key; s.wert = val.split(';').map(frei); }
    else if (key === 'stempel') { s.stamp = frei(val); if (/^(wahr|stimmt|richtig|echt|ja)\b/i.test(s.stamp)) s.f.gut = true; }
    else if (key === 'jahr') s.jahr = frei(val);
    else if (key === 'bild' && val) { s.foto = path.resolve(k.dir, val); if (!fs.existsSync(s.foto)) f(`Bilddatei ${val} nicht gefunden`); }
    else if (key === 'klang' && val) { s.klang = val; if (!KLANG.includes(val) && !fs.existsSync(path.resolve(k.dir, val))) f(`Klang „${val}“ gibt es nicht (${KLANG.join(', ')} oder eine Datei)`); }
    else if (key === 'haelt') { wen().pose = 'haelt'; cur.hand = val || null; } else if (key === 'trinkt') { wen().pose = 'trinkt'; cur.trink = val || 'teacup-without-handle'; }
    else if (key === 'ohne') fig = false;
    else if (k.cast[key]) { if (!genannt) s.leute = []; genannt = true; const alt = vor.leute.find(l => l.wer === key); s.leute.push(cur = alt ? ruhig(alt) : { wer: key, mood: 'ok', pose: 'steht' }); }
    else { const a = Object.keys(ART).find(a => ART[a].includes(key)); if (!a) f(`„${w0}“ kenne ich nicht – meintest du ${nahe(key, [...Object.values(ART).flat(), ...EIN, 'stempel', 'jahr', 'ohne', 'klang', 'bild', ...Object.keys(k.cast)]).join(' / ')}?`); else if (a === 'f') s.f[key] = true; else if (a === 'mood' || a === 'pose') wen()[a] = key; else { s[a] = key; if (a === 'set') s.foto = null; } }
  }
  if (s.leute.length > 4) f('höchstens 4 Figuren in einem Bild');
  if (s.ein === 'wahl') s.wert.forEach(w => w.includes('=') || f(`wahl braucht 1=Text;2=Text, nicht „${w}“`));
  if (s.ein === 'balken') s.wert.forEach(w => /=.*\d/.test(w) || f(`balken braucht Name=Zahl, nicht „${w}“`));
  if (s.ein === 'groesse' && (s.wert.length < 2 || s.wert.some(w => !/=[\d.,]+[^~]*~/.test(w)))) f('groesse braucht mindestens 2x Name=1,8m~symbol');
  if ((!fig && !s.ein || s.ein === 'gross') && s.props.length + s.ueber.length) { s.wert = [...(s.ein ? s.wert : []), ...s.ueber, ...s.props].slice(0, 4); s.ein = 'gross'; s.props = []; s.ueber = []; } // ohne Figur: Dinge groß zeigen
  const wort = s.leute.find(l => l.wer === sp) || cur, neuStimmung = wort && vor.leute.find(l => l.wer === wort.wer)?.mood !== wort.mood, neuSet = vor.set !== s.set || vor.foto !== s.foto, viele = s.leute.length > 1;
  s.fokus = Math.max(0, s.leute.indexOf(wort)); s.fig = fig && !s.ein && s.leute.length > 0; s.neu = !vor.fig || neuSet || s.leute.some(l => !vor.leute.some(v => v.wer === l.wer));
  s.cam ||= neuSet ? 'weit' : neuStimmung && ['panik', 'schock', 'tot'].includes(wort.mood) ? 'gesicht' : viele && sp ? (s.nr2 % 3 ? 'nah' : 'halb') : vor.cam === 'halb' ? 'nah' : 'halb'; // Regie ohne Angabe
  return s;
}
const symbole = s => [...s.props, ...s.ueber, ...s.leute.flatMap(l => [l.hand, l.trink]), ...(s.ein === 'gross' || s.ein === 'koerper' ? s.wert : []), s.ein === 'karte' && s.wert[2], ...(['wahl', 'arena', 'groesse'].includes(s.ein) ? s.wert.map(w => w.split('~')[1]) : [])].filter(Boolean);
const koepfe = k => Object.values(k.cast).flatMap(c => [c.kopf, c.hut]).filter(Boolean);

// ---------- Stimme: liefert Ton + Zeit jedes Wortes; alles wird zwischengespeichert ----------
const lauf = (cmd, args, o = {}) => { const r = spawnSync(cmd, args, { maxBuffer: 1 << 30, ...o }); if (r.error || r.status) throw new Error(`${cmd}: ${(r.error?.message || r.stderr?.toString() || '').trim().split('\n').slice(-2).join(' ').slice(0, 300)}`); return r; };
const pcm = f => { const b = lauf('ffmpeg', ['-v', 'error', '-i', f, '-ac', '1', '-ar', String(SR), '-f', 'f32le', '-']).stdout; return new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + (b.length & ~3))); };
function zuordnen(w, tok) { // Zeitmarken der Stimme → Wörter des Storyboards
  const z = [], N = w.map(norm), ges = N.join(''); N.forEach((n, i) => { for (const _ of n) z.push(i); }); let p = 0; const e = w.map(() => null);
  for (const [tx, a, d] of tok) { const n = norm(tx); if (!n) continue; const q = ges.indexOf(n, p); if (q < 0 || q > p + 40) continue; for (let i = 0; i < n.length; i++) { const x = e[z[q + i]] ||= [1e9, 0]; x[0] = Math.min(x[0], a + d * i / n.length); x[1] = Math.max(x[1], a + d * (i + 1) / n.length); } p = q + n.length; }
  for (let i = 0; i < e.length; i++) if (!e[i]) { let j = i; while (j < e.length && !e[j]) j++; const a = e[i - 1]?.[1] ?? 0, b = e[j]?.[0] ?? a + .3 * (j - i); for (let q = i; q < j; q++) e[q] = [a + (b - a) * (q - i) / (j - i), a + (b - a) * (q - i + 1) / (j - i)]; }
  return e;
}
const stimmeVon = (k, sp) => { const c = k.cast[sp] || {}, [art, ...r] = k.stimme.split(/\s+/); return { art, r: c.stimme && art !== 'cmd' ? [c.stimme, art === 'edge' ? c.tempo || r[1] : r[1]] : r, hoch: num(c.hoch || 1) }; };
async function sprich(woerter, v, cache) { // hoch=1.15 macht aus derselben Stimme eine andere Figur
  const e = await sprichRoh(woerter, v, cache), q = v.hoch; if (q === 1) return e; const y = new Float32Array(Math.floor(e.y.length / q)); for (let i = 0; i < y.length; i++) { const x = i * q, j = Math.floor(x); y[i] = e.y[j] + ((e.y[j + 1] ?? 0) - e.y[j]) * (x - j); } return { y, zeit: e.zeit.map(([a, b]) => [a / q, b / q]) };
}
const pfad = (text, art, r, cache) => path.join(cache, crypto.createHash('sha1').update([art, ...r, text].join('|')).digest('hex').slice(0, 16));
const edge = (r, f) => { const py = path.join(HIER, '.venv/bin/python'); return [fs.existsSync(py) ? py : 'python3', [path.join(HIER, 'stimme.py'), r[0], r[1] || '+0%', f]]; };
const redezug = (shots, i) => { let j = i + 1; while (j < shots.length && shots[j].woerter.length && shots[j].redet === shots[i].redet) j++; return j; };
async function vorab(k, shots, cache) { // alle fehlenden Sprachstücke holen, vier gleichzeitig; Fehler meldet danach sprichRoh
  const offen = new Map(); for (let i = 0; i < shots.length;) { if (!shots[i].woerter.length) { i++; continue; } const j = redezug(shots, i), { art, r } = stimmeVon(k, shots[i].redet), text = shots.slice(i, j).flatMap(s => s.woerter).map(x => x.s).join(' '), f = pfad(text, art, r, cache); if (art === 'edge' && !fs.existsSync(f + '.json')) offen.set(f, [r, text]); i = j; }
  const rest = [...offen]; await Promise.all([1, 2, 3, 4].map(async () => { for (let x; x = rest.shift();) await new Promise(ok => { const p = spawn(...edge(x[1][0], x[0]), { stdio: ['pipe', 'ignore', 'ignore'] }); p.on('close', ok).on('error', ok); p.stdin.on('error', () => {}); p.stdin.end(x[1][1]); }); }));
}
async function sprichRoh(woerter, { art, r }, cache) {
  const text = woerter.join(' '), f = pfad(text, art, r, cache);
  if (art === 'cmd') {
    const wav = f + '.wav'; if (!fs.existsSync(wav)) lauf(r[0], r.slice(1).map(x => x.replace('{out}', wav).replace('{text}', text)));
    let y = pcm(wav), a = 0, b = y.length; while (a < b && Math.abs(y[a]) < .012) a++; while (b > a && Math.abs(y[b - 1]) < .012) b--; y = y.slice(Math.max(0, a - 900), b + 900);
    const g = woerter.map(w => norm(w).length + 2 + (/[.,!?:;–]$/.test(w) ? 4 : 0)), S = g.reduce((x, y) => x + y, 0), D = y.length / SR; let t = 0; return { y, zeit: g.map(v => { const s = t; t += v / S * D; return [s, t]; }) };
  }
  if (!fs.existsSync(f + '.json')) {
    if (art === 'edge') lauf(...edge(r, f), { input: text });
    else if (art === 'eleven') {
      if (!process.env.ELEVENLABS_API_KEY) throw new Error('ELEVENLABS_API_KEY ist nicht gesetzt');
      const a = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${r[0]}/with-timestamps`, { method: 'POST', headers: { 'xi-api-key': process.env.ELEVENLABS_API_KEY, 'content-type': 'application/json' }, body: JSON.stringify({ text, ...(r[1] ? { model_id: r[1] } : {}) }) });
      if (!a.ok) throw new Error(`ElevenLabs ${a.status}: ${(await a.text()).slice(0, 200)}`);
      const j = await a.json(), al = j.alignment, tok = []; let w = '', s = 0; al.characters.forEach((c, i) => { if (/\s/.test(c)) { if (w) tok.push([w, s, al.character_end_times_seconds[i - 1] - s]); w = ''; } else { if (!w) s = al.character_start_times_seconds[i]; w += c; } }); if (w) tok.push([w, s, al.character_end_times_seconds.at(-1) - s]);
      fs.writeFileSync(f + '.mp3', Buffer.from(j.audio_base64, 'base64')); fs.writeFileSync(f + '.json', JSON.stringify(tok));
    } else throw new Error(`stimme: „${art}“ kenne ich nicht (edge, eleven, cmd)`);
  }
  return { y: pcm(f + '.mp3'), zeit: zuordnen(woerter, JSON.parse(fs.readFileSync(f + '.json'))) };
}

// ---------- Zeitplan ----------
async function plane(k, shots, cache) {
  const stuecke = []; let t = 0, i = 0, geschaetzt = false; fs.mkdirSync(cache, { recursive: true }); const jeZeile = k.stimme.startsWith('cmd'); await vorab(k, shots, cache);
  while (i < shots.length) {
    if (!shots[i].woerter.length) { shots[i].t0 = t; t += shots[i].d; i++; continue; }
    const j = jeZeile ? i + 1 : redezug(shots, i);
    const teil = shots.slice(i, j), w = teil.flatMap(s => s.woerter); let y, zeit;
    if (!geschaetzt) try { ({ y, zeit } = await sprich(w.map(x => x.s), stimmeVon(k, shots[i].redet), cache)); } catch (e) { console.log(`! Stimme ging nicht (${e.message})${k.stimme.startsWith('edge') ? `\n! Verfügbare Stimmen: ${path.join(HIER, '.venv/bin/edge-tts')} --list-voices | grep ^de-` : ''}\n! Zeiten sind nur geschätzt.`); geschaetzt = true; }
    if (geschaetzt) { let u = 0; zeit = w.map(x => { const a = u; u += .1 + norm(x.s).length * .048 + (/[.!?]$/.test(x.s) ? .25 : /[,:;]$/.test(x.s) ? .12 : 0); return [a, u]; }); }
    let kurz = 0, ab = Math.max(0, zeit[0][0] - .04); const start = t, schnipsel = []; // lange Sprechpausen herausschneiden
    w.forEach((x, n) => {
      const [a, b] = zeit[n], c = zeit[n + 1]?.[0]; if (n === 0) kurz = ab; x.a = start + a - kurz; x.b = start + b - kurz; const max = /[.!?…:]$/.test(x.s) ? .26 : .14;
      if (c == null) schnipsel.push([ab, Math.min(b + .25, y ? y.length / SR : b + .25)]); else if (c - b > max + .03) { schnipsel.push([ab, b + max * .6]); const neu = c - max * .4; kurz += neu - (b + max * .6); ab = neu; }
    });
    if (y) { let u = start; for (const [a, b] of schnipsel) { stuecke.push({ t: u, y: y.subarray(Math.floor(a * SR), Math.ceil(b * SR)) }); u += b - a; } }
    teil.forEach(s => { s.t0 = s.woerter[0].a; }); teil[0].t0 = start; t = w.at(-1).b + .11; i = j;
  }
  const dauer = t + (shots.at(-1).ein === 'teaser' ? 1.3 : .5); shots.forEach((s, n) => { s.d = (shots[n + 1]?.t0 ?? dauer) - s.t0; }); if (shots[0].ein !== 'arena') shots[0].steht = true; shots[0].neu = false;
  // „=“ läuft im selben Bild weiter: Kamera und Animation starten nicht neu
  const cap = [], alle = shots.flatMap(s => s.woerter.map(w => ({ ...w, stumm: s.f.stumm }))); let g = null;
  alle.forEach((w, n) => { const s = w.s.replace(/[„“"()]/g, ''), v = alle[n - 1]; if (!norm(s)) return; if (g && g.hl === w.hl && !g.zu && (g.s + ' ' + s).length <= (w.hl ? 13 : 17) && w.a - g.e < .35) { g.s += ' ' + s; } else cap.push(g = { a: w.a, s, hl: w.hl }); g.e = w.b; g.zu = /[.,!?:;–…]$/.test(s); });
  cap.forEach((c, n) => { c.b = Math.min(cap[n + 1]?.a ?? c.e + .5, c.e + .6); c.s = c.s.replace(/[.,:;–]+$/, ''); });
  const hud = shots.filter(s => s.hud).map(s => ({ t: s.t0, ...s.hud }));
  return { tl: { shots: shots.map(({ hud, ...s }) => ({ ...s, stumm: s.f.stumm })), cap, hud, cast: k.cast, look: k.look, marke: k.marke, dauer, fotos: [...new Set(shots.map(s => s.foto).filter(Boolean))], icons: [...new Set([...shots.flatMap(symbole), ...koepfe(k)])] }, stuecke, geschaetzt };
}

// ---------- Prüfer: findet die häufigsten Gründe, warum ein Video liegen bleibt ----------
function pruefe(k, shots, tl, datei) {
  const w = [], W = shots.flatMap(s => s.woerter), text = W.map(x => x.s).join(' '), saetze = text.split(/(?<=[.!?…])\s+/), hook = W.findIndex(x => /[.!?…]$/.test(x.s)), d = tl.dauer, rede = W.reduce((s, x) => s + x.b - x.a, 0), tempo = W.length / (shots.filter(s => s.woerter.length).reduce((s, x) => s + x.d, 0) || 1);
  const stumm = !W.length, sim = shots.some(s => s.sim); if (W[hook]?.b > 3.2) w.push(`Hook: erster Satz dauert ${W[hook].b.toFixed(1)} s (Ziel unter 3 s)`);
  if (!stumm && !shots.slice(0, 3).some(s => s.redet) && !sim && !/\b(du|dir|dich|dein\w*|er|sie|ihn|ihm|dieser?|dieses)\b/i.test(shots.slice(0, 3).map(s => s.woerter.map(x => x.s).join(' ')).join(' '))) w.push('Einstieg ohne „du“ und ohne handelnde Person');
  if (d < 61) w.push(`${d.toFixed(1)} s: unter 1 Minute, damit nicht für Creator Rewards geeignet`); if (d > 100) w.push(`${d.toFixed(1)} s: ziemlich lang, Ziel 62–90 s`);
  if (!stumm && !sim && (tempo < 2.1 || tempo > 3.8)) w.push(`Sprechtempo ${tempo.toFixed(1)} Wörter/s (Ziel 2,3–3,6)`);
  saetze.filter(s => s.split(' ').length > 15).slice(0, 3).forEach(s => w.push(`Satz zu lang (${s.split(' ').length} Wörter): „${s.slice(0, 45)}…“`));
  let n = 0; shots.forEach((s, i) => { n = s.weiter ? n + s.d : s.d; if (n > 6.5 && !shots[i + 1]?.weiter && !['arena', 'groesse'].includes(s.ein)) w.push(`Z${s.nr}: dasselbe Bild steht ${n.toFixed(1)} s`); });
  if (!shots.slice(-5).some(s => s.woerter.some(x => /\?$/.test(x.s)) || s.ein === 'wahl' || s.ein === 'teaser')) w.push('Am Ende fehlt eine Frage oder ein Ausblick (teaser)');
  if (/\d\d|\d ?%/.test(text) && !k.quelle.length) w.push('Zahlen im Text, aber keine Zeile „quelle: …“');
  const log = path.join(path.dirname(datei), 'folgen.tsv'), me = path.basename(datei); if (fs.existsSync(log) && fs.readFileSync(log, 'utf8').split('\n').some(z => { const c = z.split('\t'); return c[1] !== me && c[2] === k.titel; })) w.push(`Titel „${k.titel}“ gab es schon (folgen.tsv)`);
  return { w, kopf: `${d.toFixed(1)} s · ${shots.length} Einstellungen · ${W.length} Wörter${stumm ? '' : ` · ${tempo.toFixed(1)} Wörter/s`} · Look ${tl.look}${shots.find(s => s.sim) ? ' · Sieger: ' + shots.find(s => s.sim).sim.n[shots.find(s => s.sim).sim.sieger][0] : ''}` };
}

// ---------- Ton: Geräusche werden berechnet, nichts muss geladen oder lizenziert werden ----------
function tonspur(tl, stuecke, k, dir) {
  const n = Math.ceil((tl.dauer + .1) * SR), L = new Float32Array(n), Rr = new Float32Array(n), TAU = Math.PI * 2; let sd = 7; const rau = () => (sd = sd * 16807 % 2147483647) / 1073741823.5 - 1;
  const plus = (t, len, f, g, pan = 0) => { const a = Math.floor(t * SR), m = Math.floor(len * SR), l = g * Math.cos((pan + 1) * Math.PI / 4), r = g * Math.sin((pan + 1) * Math.PI / 4); for (let i = Math.max(0, -a); i < m && a + i < n; i++) { const v = f(i / SR, i / m); L[a + i] += v * l; Rr[a + i] += v * r; } };
  const filt = q => { let lo = 0, bp = 0; return (x, f) => { const c = 2 * Math.sin(Math.PI * Math.min(f, 7000) / SR); lo += c * bp; const hi = x - lo - q * bp; bp += c * hi; return [lo, bp]; }; };
  const S = {
    pop: (t, g = .3, p = 0) => plus(t, .16, x => Math.sin(TAU * (430 * x + 22 * (1 - Math.exp(-x * 40)))) * Math.exp(-x * 30), g, p),
    wisch: (t, g = .3) => { const F = filt(.7); plus(t - .12, .42, (x, p) => F(rau(), 350 + 2600 * Math.sin(Math.PI * p) ** 2)[1] * Math.sin(Math.PI * p) ** 2, g); },
    blatt: (t, g = .3) => { const F = filt(1); plus(t, .2, x => F(rau(), 3800)[1] * Math.exp(-x * 22) * (.5 + .5 * Math.sin(x * 260) ** 2), g); },
    wumm: (t, g = .6) => plus(t, 1, x => Math.sin(TAU * (42 * x + 3.2 * (1 - Math.exp(-x * 16)))) * Math.exp(-x * 4.5) + rau() * .5 * Math.exp(-x * 55), g),
    tick: (t, g = .25) => plus(t, .05, x => Math.sin(TAU * 1900 * x) * Math.exp(-x * 140), g), ding: (t, g = .16) => plus(t, .7, x => (Math.sin(TAU * 1318 * x) + .5 * Math.sin(TAU * 1976 * x)) * Math.exp(-x * 8), g),
    klopfen: (t, g = .7) => { for (const o of [0, .28, .56]) plus(t + o, .16, x => (Math.sin(TAU * 118 * x) + .5 * Math.sin(TAU * 205 * x) + rau() * .25 * Math.exp(-x * 90)) * Math.exp(-x * 34), g); },
    alarm: (t, g = .22) => plus(t, 1.2, (x, p) => Math.sign(Math.sin(TAU * (x % .4 < .2 ? 880 : 660) * x)) * .5 * Math.min(1, (1 - p) * 6), g), donner: (t, g = .8) => { const F = filt(.8); plus(t, 2.2, x => F(rau(), 90 + 500 * Math.exp(-x * 7))[0] * Math.exp(-x * 1.9), g); },
    applaus: (t, g = .3) => { const F = filt(1); for (let q = 0; q < 90; q++) plus(t + q * .02 + (q * 7 % 5) * .004, .03, x => F(rau(), 1500)[1] * Math.exp(-x * 110), g * Math.sin(Math.PI * Math.min(1, (q + 8) / 98)), (q * 13 % 10) / 5 - 1); },
    note: (t, f, g = .2) => plus(t, .5, x => (Math.sin(TAU * f * x) + .35 * Math.sin(TAU * f * 2 * x)) * Math.exp(-x * 11), g),
    herz: (t, g = .4) => { for (const [o, q] of [[0, 1], [.21, .7]]) plus(t + o, .22, x => Math.sin(TAU * (50 * x + .9 * (1 - Math.exp(-x * 30)))) * Math.exp(-x * 15), g * q); },
  };
  for (const { t, y } of stuecke) { const a = Math.floor(t * SR), m = y.length; for (let i = 0; i < m && a + i < n; i++) { const v = y[i] * Math.min(1, i / 180, (m - i) / 180); L[a + i] += v; Rr[a + i] += v; } }
  let e = 0, c = 0; for (let i = 0; i < n; i++) if (Math.abs(L[i]) > .02) { e += L[i] ** 2; c++; } const g0 = c ? .16 / Math.sqrt(e / c) : 1; for (let i = 0; i < n; i++) { L[i] *= g0; Rr[i] *= g0; }
  tl.shots.forEach((s, i) => {
    const v = tl.shots[i - 1], t = s.t0; if (s.weiter && !s.stamp) return;
    if (v && (v.set !== s.set || v.foto !== s.foto)) S.wisch(t); if (s.stamp) S.wumm(t + .1); else if (s.f.blitz) S.wumm(t);
    if (s.ein === 'karte') S.blatt(t); else if (s.ein === 'zahl') { for (let q = 0; q < 9; q++) S.tick(t + .07 * q, .1); S.pop(t + .66); } else if (s.ein === 'gross') s.wert.forEach((_, q) => S.pop(t + q * .22)); else if (s.ein === 'chat') { for (let q = s.chatAb ?? 1; q < s.wert.length; q++) S.ding(t + .05 + (q - (s.chatAb ?? 1)) * .85, .12); } else if (s.ein === 'arena') { let q = 0; const L5 = [0, 2, 4, 7, 9]; for (const [e, art] of s.sim.ev) if (art === 'raus') { S.wumm(t + e, .55); q = 0; } else { S.note(t + e, 261.6 * 2 ** ((L5[q % 5] + 12 * (Math.floor(q / 5) % 3)) / 12), .13); q++; } } else if (s.ein === 'wahl') { s.wert.forEach((_, q) => S.pop(t + q * .28)); if (s.f.zaehler) for (let q = 0; q < s.d; q += .5) S.tick(t + q, .3); } else if (s.ein === 'teaser') S.wumm(t, .4); else if (s.ein) S.blatt(t, .2);
    if (s.klang) { if (S[s.klang]) S[s.klang](t + .03); else { const y = pcm(path.resolve(dir, s.klang)), a = Math.floor(t * SR); for (let q = 0; q < y.length && a + q < n; q++) { L[a + q] += y[q] * .5; Rr[a + q] += y[q] * .5; } } }
    s.props.forEach((_, q) => S.pop(t + .12 + q * .15, .2, q % 2 ? -.5 : .5)); s.ueber.forEach(() => S.pop(t + .1, .2));
  });
  tl.hud.forEach((h, i) => { if (i && h.wert) S.tick(h.t, .22); const bis = tl.hud[i + 1]?.t ?? tl.dauer; if (h.stand != null && h.stand < .75) for (let t = h.t + .3; t < bis; t += lerp(.48, .9, h.stand)) S.herz(t, .16 + .3 * (1 - h.stand)); });
  // Raumklang je Schauplatz + leiser Bass-Puls
  const raum = { schnee: [420, 300, .10], berg: [500, 350, .10], auto: [170, 60, .13], wueste: [330, 200, .06], meer: [500, 380, .10], tiefsee: [110, 40, .16], wald: [260, 80, .04], stadt: [150, 40, .10], hoehle: [120, 50, .10], labor: [100, 5, .07], weltall: [70, 20, .16], zimmer: [130, 20, .05], papier: [90, 10, .03], kueche: [120, 10, .05], schule: [300, 60, .03], buero: [110, 10, .06], strasse: [180, 60, .08], strand: [480, 360, .09], himmel: [420, 300, .08], gericht: [120, 20, .04], gefaengnis: [90, 30, .08], burg: [300, 200, .06], hoelle: [90, 50, .16], buehne: [250, 60, .04], flur: [75, 25, .12] }, F1 = filt(.9), F2 = filt(.9); let si = 0, f = 300, w = 100, g = 0;
  for (let i = 0; i < n; i++) { const t = i / SR; while (si < tl.shots.length - 1 && tl.shots[si + 1].t0 <= t) si++; const [a, b, q] = raum[tl.shots[si].set]; f += (a - f) * 3e-4; w += (b - w) * 3e-4; g += (q - g) * 2e-4; const l = Math.sin(t * .9) * .6 + Math.sin(t * .37 + 2) * .4; L[i] += F1(rau(), f + w * l)[1] * g * (.75 + .25 * l); Rr[i] += F2(rau(), f + w * Math.sin(t * .7 + 1))[1] * g * (.75 - .25 * l); }
  const laut = tl.cap.length ? 1 : 2.2; // stumme Geschichten: Musik trägt das Video
  if (k.ton === 'puls') { const N = [55, 55, 65.4, 55, 49, 55, 65.4, 73.4]; for (let t = 0, q = 0; t < tl.dauer - .5; t += .3125, q++) { const h = N[(q >> 3) % 8]; plus(t, .3, x => (Math.sin(TAU * h * x) + .4 * Math.sin(TAU * h * 2 * x)) * Math.exp(-x * 9), (q % 4 ? .05 : .1) * laut); if (q % 8 === 0) plus(t, 2.4, (x, p) => (Math.sin(TAU * h * 4 * x) + Math.sin(TAU * h * 4 * 1.189 * x) * .7 + Math.sin(TAU * h * 6 * x) * .6) * Math.sin(Math.PI * p), .012 * laut); } }
  else if (k.ton === 'froh') { const A = [[261.6, 329.6, 392], [196, 246.9, 293.7], [220, 261.6, 329.6], [174.6, 220, 261.6]], M = [0, 2, 1, 2, 0, 1, 2, 1]; for (let t = 0, q = 0; t < tl.dauer - .5; t += .25, q++) { const a = A[(q >> 3) % 4], f = a[M[q % 8]]; plus(t, .3, x => (Math.sin(TAU * f * x) + .3 * Math.sin(TAU * f * 3 * x)) * Math.exp(-x * 14), .045 * laut, q % 2 ? .4 : -.4); if (q % 4 === 0) plus(t, .3, x => Math.sin(TAU * a[0] / 2 * x) * Math.exp(-x * 9), .08 * laut); if (q % 4 === 2) plus(t, .05, x => rau() * Math.exp(-x * 90), .03 * laut); } }
  else if (k.ton === 'grusel') { for (let t = 0, q = 0; t < tl.dauer - 1; t += 3.2, q++) { plus(t, 4.4, (x, p) => (Math.sin(TAU * 49 * x) + .8 * Math.sin(TAU * 51.9 * x) + .3 * Math.sin(TAU * 98.4 * x)) * Math.sin(Math.PI * p), .09 * laut); const f = [622, 659, 587, 466][q % 4]; plus(t + 1.1, 2, x => (Math.sin(TAU * f * x) + .5 * Math.sin(TAU * f * 2.76 * x) * Math.exp(-x * 4)) * Math.exp(-x * 2.6), .018 * laut, q % 2 ? .6 : -.6); } }
  else if (k.ton !== 'still') { const [m, gm] = k.ton.split(/\s+/), y = pcm(path.resolve(dir, m)), q = num(gm || '.12'); for (let i = 0; i < n; i++) { L[i] += y[i % y.length] * q; Rr[i] += y[i % y.length] * q; } }
  const b = Buffer.alloc(44 + n * 4); b.write('RIFF', 0); b.writeUInt32LE(36 + n * 4, 4); b.write('WAVEfmt ', 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(2, 22); b.writeUInt32LE(SR, 24); b.writeUInt32LE(SR * 4, 28); b.writeUInt16LE(4, 32); b.writeUInt16LE(16, 34); b.write('data', 36); b.writeUInt32LE(n * 4, 40);
  for (let i = 0; i < n; i++) { b.writeInt16LE(Math.round(Math.tanh(L[i]) * 32000), 44 + i * 4); b.writeInt16LE(Math.round(Math.tanh(Rr[i]) * 32000), 46 + i * 4); } return b;
}
const lerp = (a, b, k) => a + (b - a) * k;

// ---------- Ausgabe ----------
const bereit = async tl => { B.look(tl.look); await B.lade(tl.icons); for (const f of tl.fotos) await B.ladeFoto(f); };
async function bogen(tl, ziel) {
  const n = tl.shots.length, sp = Math.min(8, n), bw = 130, bh = 231, k = createCanvas(sp * bw, Math.ceil(n / sp) * bh), x = k.getContext('2d'), cv = createCanvas(B.W, B.H), c = cv.getContext('2d'); x.imageSmoothingQuality = 'high';
  tl.shots.forEach((s, i) => { B.zeichne(c, tl, s.t0 + Math.max(s.d * .75, Math.min(s.d - .04, .9))); const X = i % sp * bw, Y = Math.floor(i / sp) * bh; x.drawImage(cv, X, Y, bw, bh); x.fillStyle = '#000'; x.fillRect(X, Y, 26, 16); x.fillStyle = '#fff'; x.font = '13px Baloo'; x.textBaseline = 'middle'; x.textAlign = 'left'; x.fillText(String(i + 1), X + 4, Y + 9); });
  fs.writeFileSync(ziel, k.toBuffer('image/png'));
}
async function teil([tlf, a, b, ziel]) {
  const tl = JSON.parse(fs.readFileSync(tlf)); await bereit(tl); const cv = createCanvas(B.W, B.H), c = cv.getContext('2d');
  const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', `${B.W}x${B.H}`, '-r', String(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', ['comic', 'neon'].includes(tl.look) ? '21' : '25', '-maxrate', '6M', '-bufsize', '12M', '-bf', '0', '-threads', '2', '-pix_fmt', 'yuv420p', ziel], { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = +a; i < +b; i++) { B.zeichne(c, tl, i / FPS); if (!ff.stdin.write(Buffer.from(cv.data()))) await new Promise(r => ff.stdin.once('drain', r)); }
  ff.stdin.end(); const code = await new Promise(r => ff.on('close', r)); process.exit(code);
}
async function main(a) {
  const datei = a.find(x => /\.txt$/.test(x)); if (!datei || !fs.existsSync(datei)) { console.log('Aufruf: vv bogen|video FOLGE.txt oder vv bild FOLGE.txt NR'); process.exit(2); }
  const dir = path.dirname(path.resolve(datei)), name = path.basename(datei, '.txt'), aus = path.join(dir, 'fertig'), cache = path.join(dir, '.cache'), t0 = Date.now();
  const { k, shots, fehler } = lies(datei); for (const n of koepfe(k)) if (!B.iconDa(n)) fehler.push(`Kopf: Symbol „${n}“ gibt es nicht – vielleicht ${B.iconSuche(n).join(', ')}`); for (const s of shots) for (const n of symbole(s)) if (!B.iconDa(n)) fehler.push(`Z${s.nr}: Symbol „${n}“ gibt es nicht – vielleicht ${B.iconSuche(n).join(', ') || 'ein anderes Wort'}`);
  for (const c of Object.values(k.cast)) if (/^(man|woman|person|men|women|people)-.*(walk|run|stand|kneel|danc|surf|row|swim|bounc|lift|bik|juggl|climb|golf|cartwheel|wheelchair|bow|lotus|wrestl|bed|bath)/.test(c.kopf || '')) fehler.push(`Kopf: „${c.kopf}“ zeigt eine ganze Figur – besser man, woman, old-man, old-woman, boy, girl oder ein Beruf wie man-cook`);
  if (fehler.length) { console.log('FEHLER\n' + [...new Set(fehler)].join('\n')); process.exit(1); }
  const { tl, stuecke, geschaetzt } = await plane(k, shots, cache), { w, kopf } = pruefe(k, shots, tl, datei); fs.mkdirSync(aus, { recursive: true });
  console.log(kopf + (w.length ? '\n' + w.map(x => '- ' + x).join('\n') : '\nPrüfung: alles gut'));
  if (a.includes('--bogen')) { await bereit(tl); const z = path.join(aus, name + '.bogen.png'); await bogen(tl, z); console.log('Bogen: ' + z); return; }
  const nb = a.indexOf('--bild'); if (nb >= 0) { await bereit(tl); const s = tl.shots[num(a[nb + 1]) - 1], cv = createCanvas(B.W, B.H); B.zeichne(cv.getContext('2d'), tl, s.t0 + s.d * .75); const kl = createCanvas(540, 960); kl.getContext('2d').drawImage(cv, 0, 0, 540, 960); const z = path.join(aus, name + '.bild.png'); fs.writeFileSync(z, kl.toBuffer('image/png')); console.log('Bild: ' + z); return; }
  if (geschaetzt) { console.log('ABBRUCH: ohne Stimme kein Video.'); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'wv-')), tlf = path.join(tmp, 'tl.json'), wav = path.join(tmp, 'ton.wav'), ziel = path.join(aus, name + '.mp4'); fs.writeFileSync(tlf, JSON.stringify(tl)); fs.writeFileSync(wav, tonspur(tl, stuecke, k, dir));
  const F = Math.round(tl.dauer * FPS), N = Math.max(1, Math.min(os.cpus().length, 12)), gr = i => Math.round(F * i / N / 2) * 2, segs = [...Array(N).keys()].map(i => path.join(tmp, `s${i}.mp4`));
  await Promise.all(segs.map((z, i) => new Promise((ok, no) => spawn(process.execPath, [fileURLToPath(import.meta.url), '--teil', tlf, gr(i), i === N - 1 ? F : gr(i + 1), z], { stdio: 'inherit' }).on('close', c => c ? no(new Error(`Teil ${i} ist abgebrochen`)) : ok()))));
  fs.writeFileSync(path.join(tmp, 'l.txt'), segs.map(z => `file '${z}'`).join('\n'));
  const mess = JSON.parse(lauf('ffmpeg', ['-hide_banner', '-i', wav, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-']).stderr.toString().match(/\{[^{}]*\}\s*$/)[0]);
  lauf('ffmpeg', ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', path.join(tmp, 'l.txt'), '-i', wav, '-c:v', 'copy', '-af', `loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:measured_I=${mess.input_i}:measured_TP=${mess.input_tp}:measured_LRA=${mess.input_lra}:measured_thresh=${mess.input_thresh}:offset=${mess.target_offset}`, '-ar', '44100', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', ziel + '.teil.mp4']); fs.renameSync(ziel + '.teil.mp4', ziel);
  fs.rmSync(tmp, { recursive: true, force: true }); fs.writeFileSync(path.join(aus, name + '.post.txt'), [k.post || k.titel, '', ...k.quelle.map(q => 'Quelle: ' + q)].join('\n').trim() + '\n');
  const log = path.join(dir, 'folgen.tsv'), alt = fs.existsSync(log) ? fs.readFileSync(log, 'utf8').split('\n').filter(z => z && z.split('\t')[1] !== path.basename(datei)) : []; fs.writeFileSync(log, [...alt, [new Date().toISOString().slice(0, 10), path.basename(datei), k.titel, Math.round(tl.dauer) + ' s'].join('\t')].join('\n') + '\n');
  console.log(`Fertig in ${Math.round((Date.now() - t0) / 1000)} s: ${ziel} (${(fs.statSync(ziel).size / 1e6).toFixed(1)} MB)`);
}
if (process.argv[2] === '--teil') await teil(process.argv.slice(3)); else await main(process.argv.slice(2)).catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
