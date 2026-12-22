#!/usr/bin/env node
// video.mjs – aus einer Storyboard-Textdatei wird ein fertiges Hochkant-Video (1080x1920, 30 fps).
//   vv bogen folge.txt      prüfen + Kontaktbogen (ein Bild je Einstellung)
//   vv bild folge.txt 12    eine Einstellung größer ansehen
//   vv video folge.txt      fertiges Video + Posting-Text
import fs from 'node:fs'; import path from 'node:path'; import os from 'node:os'; import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';
import { createCanvas, loadImage } from '@napi-rs/canvas';
import * as B from './bild.mjs'; import { arena } from './sim.mjs';

import { starte } from './drei.mjs';
import { rest, nieszeit, DU } from './uhr.mjs';
import { tonspur, pcm, KLANG, klangDa, tonDa, TONE, zaehlung } from './klang.mjs';
const HIER = path.dirname(fileURLToPath(import.meta.url)), FPS = 30, SR = 44100;
const KOPF = ['titel', 'marke', 'stimme', 'look', 'figur', 'ton', 'hook', 'sprache', 'post', 'quelle', 'rahmen'], EIN = ['karte', 'zahl', 'balken', 'koerper', 'chat', 'wahl', 'teaser', 'arena', 'groesse', 'roulette', 'haus'];
const STIMMKLANG = 'highpass=f=75,acompressor=threshold=-17dB:ratio=2:attack=8:release=140:makeup=2.5,equalizer=f=240:t=q:w=1.1:g=-1.5,equalizer=f=3600:t=q:w=1:g=3,equalizer=f=9000:t=q:w=1:g=2';
const ART = { set: B.SETS, mood: B.MOODS, pose: B.POSEN, cam: B.KAMERA, mv: B.FAHRT, f: ['dunkel', 'nacht', 'blitz', 'blau', 'stumm', 'stille', 'menge'] };
const GESTE = ['zeigt', 'haelt', 'hoch', 'denkt', 'trinkt', 'klopft', 'klebt', 'klammert', 'dich', 'schaut', 'winkt'], DAUER = ['spiel', 'kreis', 'riss', 'kippen', 'schwarz', 'tuer', 'starr'], frei = s => s.replace(/_/g, ' ').trim(), num = s => parseFloat(String(s).replace(',', '.'));
const ascii = s => s.toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss');
const norm = s => s.toLowerCase().normalize('NFKD').replace(/[^\p{L}\p{N}]/gu, '');
const nahe = (w, l) => l.map(x => { let d = Math.abs(x.length - w.length); for (let i = 0; i < Math.min(x.length, w.length); i++) d += x[i] !== w[i]; return [d, x]; }).sort((a, b) => a[0] - b[0]).slice(0, 3).map(x => x[1]);

// ---------- Storyboard lesen ----------
function lies(datei) {
  const k = { dir: path.dirname(path.resolve(datei)), titel: path.basename(datei).replace(/\.\w+$/, ''), marke: '', stimme: 'Trevor +4%', look: 'papier', ton: 'spannung', sprache: 'en', post: '', quelle: [], cast: { knick: {} } }, shots = [], fehler = [];
  let vor = { set: 'papier', leute: [{ wer: 'knick', mood: 'ok', pose: 'steht' }], cam: 'nah', fokus: 0 }, hud = null, anfang = true, sieg = null;
  fs.readFileSync(datei, 'utf8').split('\n').forEach((roh, i) => {
    const z = roh.trim(), nr = i + 1; if (!z || z[0] === '#') return;
    const m = z.match(/^([a-z]+)\s*:\s*(.+)$/), q = m?.[1];
    if (q === 'quelle') { k.quelle.push(m[2]); return; }
    if (anfang && m) { if (q === 'figur') { const [n, ...r] = m[2].split(/\s+/); k.cast[ascii(n)] = { ...k.cast[ascii(n)], ...Object.fromEntries(r.map(x => x.split('='))) }; } else if (KOPF.includes(q)) k[q] = m[2]; else fehler.push(`Z${nr}: Kopfzeile „${q}“ kenne ich nicht (${KOPF.join(', ')})`); return; }
    if (z[0] === '@') { const h = z.match(/^@(\S*)\s*([^|]*?)\s*(?:\|\s*([\d.,]+))?$/); if (!h) fehler.push(`Z${nr}: Anzeige so schreiben: @NAME Wert | 0.8`); else hud = { name: frei(h[1]), wert: h[1] === 'aus' ? '' : frei(h[2]), stand: h[3] ? num(h[3]) : null }; return; }
    anfang = false;
    const p = z.indexOf('|'); let txt = (p < 0 ? z : z.slice(0, p)).trim(), bild = p < 0 ? '=' : z.slice(p + 1).trim() || '=', sp = null; const sm = txt.match(/^([A-ZÄÖÜ][A-ZÄÖÜ0-9]+):\s*(.*)$/);
    if (sm) { sp = ascii(sm[1]); txt = sm[2]; if (sp !== 'ich' && !k.cast[sp]) fehler.push(`Z${nr}: Figur ${sm[1]} fehlt im Kopf, z. B. „figur: ${sp} farbe=lila stimme=de-DE-TanjaNeural“`); }
    if (sieg) { txt = txt.replace(/\{sieger\}/g, sieg[0]); bild = bild.replace(/([+^*])\{sieger\}/g, '$1' + sieg[1]).replace(/\{sieger\}/g, sieg[0]); }
    const rm = txt.match(/^\(([a-zäöü]+)\)\s*(.*)$/i), stil = rm && (STILWORT[ascii(rm[1])] || ascii(rm[1])); if (rm) { txt = rm[2]; if (!STILE.includes(stil)) fehler.push(`Z${nr}: (${rm[1]}) kenne ich nicht – möglich: ${STILE.slice(3).join(', ')}`); }
    const still = txt.match(/^\[(sim|[\d.,]+)\]$/), s = bau(bild, vor, k, m => fehler.push(`Z${nr}: ${m}`), sp); s.nr = nr; s.stil = stil; s.hud = hud; hud = null;
    if (s.ein === 'arena' && !s.weiter) { if (s.wert.length < 2 || s.wert.some(w => !w.includes('~'))) fehler.push(`Z${nr}: arena braucht Name~symbol;Name~symbol`); else { s.sim = arena(s.wert, k.titel); sieg = s.sim.n[s.sim.sieger]; } }
    if (still) { s.d = still[1] === 'sim' ? s.sim?.d || 1 : num(still[1]); s.woerter = []; if (s.ein === 'wahl') s.f.zaehler = true; }
    else { let hl = false; s.woerter = txt.split(/\s+/).map(w => { const h = hl || w[0] === '*' || /^[„"(]\*/.test(w); for (const c of w) if (c === '*') hl = !hl; return { s: w.replace(/\*/g, ''), hl: h }; }).filter(w => w.s); }
    shots.push(s); vor = s;
  });
  if (!tonDa(k.ton, k.dir)) fehler.push(`ton: „${k.ton}“ gibt es nicht (${TONE.join(', ')} oder eine Musikdatei)`);
  if (k.rahmen) { const [art, ...r] = k.rahmen.split(/\s+/); k.rahmen = { art, ...Object.fromEntries(r.map(x => x.split('='))) }; if (art !== 'handy' || k.look !== '3d') fehler.push('rahmen: es gibt „handy“, und es braucht „look: 3d“'); }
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
  const nur = /^=(\s+(klang|musik|uhr):\S+)+$/i.test(bild), dazu = nur && !schnitt ? bau(bild.replace(/^=\s*/, ''), vor, k, f, sp) : {}; // „= klang:x“: Bild läuft weiter, nur Ton oder Uhr ändern sich
  if ((bild === '=' || nur) && !schnitt) return { ...vor, steht: true, neu: false, stamp: null, klang: dazu.klang, musik: dazu.musik, uhr: dazu.uhr, trick: DAUER.includes(vor.trick?.art) ? vor.trick : null, redet: sp, f: { ...vor.f, stumm: false, blitz: false, zaehler: false }, weiter: (vor.weiter || 0) + 1 };
  const ruhig = l => ({ ...l, pose: GESTE.includes(l.pose) ? 'steht' : l.pose, hand: null, trink: null }), s = { set: vor.set, foto: vor.foto, leute: vor.leute.map(ruhig), cam: null, mv: null, ein: null, wert: [], props: [], ueber: [], f: {}, redet: sp, nr2: (vor.nr2 || 0) + 1 }; let fig = true, cur = null, genannt = false;
  const wen = () => cur ||= s.leute.find(l => l.wer === sp) || s.leute[0] || (s.leute.push({ wer: 'knick', mood: 'ok', pose: 'steht' }), s.leute[0]);
  for (const w0 of bild.replace(/,(?=\s|$)/g, ' ').split(/\s+/).filter(x => x !== '=')) {
    const t = w0.indexOf(':'), key = ascii(t < 0 ? w0 : w0.slice(0, t)), val = t < 0 ? '' : w0.slice(t + 1);
    if (w0[0] === '+') s.props.push(w0.slice(1)); else if (w0[0] === '^') s.ueber.push(w0.slice(1));
    else if (w0[0] === '*') { if (s.ein !== 'gross') { s.ein = 'gross'; s.wert = []; } s.wert.push(w0.slice(1)); }
    else if (key === 'chat' && !val) { s.ein = 'chat'; s.chatAuto = true; }
    else if (key === 'haus' && val) { const [l, z] = val.split('>'); if (l) k.haus = l.split(';').map(frei); s.ein = 'haus'; s.wert = k.haus || []; s.ziel = z ? s.wert.findIndex(w => ascii(w.split('~')[0]) === ascii(frei(z))) : -1; if (!s.wert.length) f('haus braucht beim ersten Mal die Etagen von unten nach oben: haus:Name~symbol;Name~symbol'); else if (z && s.ziel < 0) f(`haus: Etage „${z}“ gibt es nicht`); }
    else if (key === 'roulette' && val) { const [l, z = ''] = val.split('>'); s.ein = 'roulette'; s.wert = l.split(';').map(frei); s.koepfe = k.cast; s.sieg = s.wert.findIndex(w => ascii(w.split('~')[0]) === ascii(frei(z))); s.runden = Math.max(1, Math.round((26 - s.sieg) / s.wert.length)); if (s.sieg < 0) f(`roulette: hinter > muss einer der Namen stehen, nicht „${z}“`); for (const w of s.wert) { const b = w.split('~')[1]; if (!b) f(`roulette braucht Name~symbol oder Name~@figur, nicht „${w}“`); else if (b[0] === '@' && !k.cast[b.slice(1)]) f(`roulette: Figur ${b} fehlt im Kopf`); } }
    else if (val && EIN.includes(key)) { s.ein = key; s.wert = val.split(';').map(frei); }
    else if (key === 'stempel') { s.stamp = frei(val); if (/^(wahr|stimmt|richtig|echt|ja|true|real|yes|safe|alive|approved|free)\b/i.test(s.stamp)) s.f.gut = true; }
    else if (key === 'jahr') s.jahr = frei(val);
    else if (key === 'bild' && val) { s.foto = path.resolve(k.dir, val); if (!fs.existsSync(s.foto)) f(`Bilddatei ${val} nicht gefunden`); }
    else if (key === 'klang' && val) { s.klang = val; if (!klangDa(val) && !fs.existsSync(path.resolve(k.dir, val))) f(`Klang „${val}“ gibt es nicht (${KLANG.join(', ')} oder eine Datei)`); }
    else if (key === 'uhr' && val) { s.uhr = val.split(';'); if (s.uhr.some(x => !/^(an|aus|0|[+-]\d+)$/.test(x))) f(`uhr:${val} – möglich: uhr:an, uhr:+5, uhr:-1, uhr:0, uhr:aus`); }
    else if (key === 'trick' && val) { const [art, ...w] = val.split(';').map(frei); s.trick = { art, wert: w }; if (!B.TRICKS.includes(art)) f(`Trick „${art}“ gibt es nicht (${B.TRICKS.join(', ')})`); else if (!k.rahmen && !['kreis', 'blinzel', 'zwinker', 'riss', 'pause'].includes(art)) f(`trick:${art} braucht im Kopf „rahmen: handy“`); }
    else if (key === 'musik' && val) { s.musik = val; if (!tonDa(val, k.dir)) f(`Musik „${val}“ gibt es nicht (${TONE.join(', ')} oder eine Datei)`); }
    else if (key === 'haelt') { wen().pose = 'haelt'; cur.hand = val || null; } else if (key === 'trinkt') { wen().pose = 'trinkt'; cur.trink = val || 'teacup-without-handle'; }
    else if (key === 'ohne') fig = false;
    else if (k.cast[key]) { if (!genannt) s.leute = []; genannt = true; const alt = vor.leute.find(l => l.wer === key); s.leute.push(cur = alt ? ruhig(alt) : { wer: key, mood: 'ok', pose: 'steht' }); }
    else { const a = Object.keys(ART).find(a => ART[a].includes(key)); if (!a) f(`„${w0}“ kenne ich nicht – meintest du ${nahe(key, [...Object.values(ART).flat(), ...EIN, 'stempel', 'jahr', 'ohne', 'klang', 'musik', 'trick', 'uhr', 'bild', ...Object.keys(k.cast)]).join(' / ')}?`); else if (a === 'f') s.f[key] = true; else if (a === 'mood' || a === 'pose') wen()[a] = key; else { s[a] = key; if (a === 'set') s.foto = null; } }
  }
  if (s.leute.length > 4) f('höchstens 4 Figuren in einem Bild');
  if (s.ein === 'wahl') s.wert.forEach(w => w.includes('=') || f(`wahl braucht 1=Text;2=Text, nicht „${w}“`));
  if (s.ein === 'balken') s.wert.forEach(w => /=.*\d/.test(w) || f(`balken braucht Name=Zahl, nicht „${w}“`));
  if (s.ein === 'groesse' && (s.wert.length < 2 || s.wert.some(w => !/=[\d.,]+[^~]*~/.test(w)))) f('groesse braucht mindestens 2x Name=1,8m~symbol');
  if ((!fig && !s.ein || s.ein === 'gross') && s.props.length + s.ueber.length) { s.wert = [...(s.ein ? s.wert : []), ...s.ueber, ...s.props].slice(0, 4); s.ein = 'gross'; s.props = []; s.ueber = []; } // ohne Figur: Dinge groß zeigen
  const wort = s.leute.find(l => l.wer === sp) || cur, neuStimmung = wort && vor.leute.find(l => l.wer === wort.wer)?.mood !== wort.mood, neuSet = vor.set !== s.set || vor.foto !== s.foto, viele = s.leute.length > 1;
  s.fokus = Math.max(0, s.leute.indexOf(wort)); s.fig = fig && !s.ein && s.leute.length > 0; s.neu = !vor.fig || neuSet || s.leute.some(l => !vor.leute.some(v => v.wer === l.wer));
  s.cam ||= neuSet ? (viele ? 'weit' : 'halb') : neuStimmung && ['panik', 'schock', 'tot'].includes(wort.mood) ? 'gesicht' : viele && !sp ? 'weit' : viele ? (s.nr2 % 3 ? 'nah' : 'halb') : vor.cam === 'halb' ? 'nah' : 'halb'; // Regie ohne Angabe
  return s;
}
const symbole = s => [...(s.trick?.art === 'wisch' ? ['cat-with-tears-of-joy'] : []), ...s.props, ...s.ueber, ...s.leute.flatMap(l => [l.hand, l.trink]), ...(s.ein === 'gross' || s.ein === 'koerper' ? s.wert : []), s.ein === 'karte' && s.wert[2], ...(['wahl', 'arena', 'groesse', 'roulette', 'haus'].includes(s.ein) ? s.wert.map(w => w.split('~')[1]) : [])].filter(x => x && x[0] !== '@');
const koepfe = k => Object.values(k.cast).flatMap(c => [c.kopf, c.hut]).filter(Boolean);

// ---------- Stimme: liefert Ton + Zeit jedes Wortes; alles wird zwischengespeichert ----------
const lauf = (cmd, args, o = {}) => { const r = spawnSync(cmd, args, { maxBuffer: 1 << 30, ...o }); if (r.error || r.status) throw new Error(`${cmd}: ${(r.error?.message || r.stderr?.toString() || '').trim().split('\n').slice(-2).join(' ').slice(0, 300)}`); return r; };
function zuordnen(w, tok) { // Zeitmarken der Stimme → Wörter des Storyboards
  const z = [], N = w.map(norm), ges = N.join(''); N.forEach((n, i) => { for (const _ of n) z.push(i); }); let p = 0; const e = w.map(() => null);
  for (const [tx, a, d] of tok) { const n = norm(tx); if (!n) continue; const q = ges.indexOf(n, p); if (q < 0 || q > p + 40) continue; for (let i = 0; i < n.length; i++) { const x = e[z[q + i]] ||= [1e9, 0]; x[0] = Math.min(x[0], a + d * i / n.length); x[1] = Math.max(x[1], a + d * (i + 1) / n.length); } p = q + n.length; }
  for (let i = 0; i < e.length; i++) if (!e[i]) { let j = i; while (j < e.length && !e[j]) j++; const a = e[i - 1]?.[1] ?? 0, b = e[j]?.[0] ?? a + .3 * (j - i); for (let q = i; q < j; q++) e[q] = [a + (b - a) * (q - i) / (j - i), a + (b - a) * (q - i + 1) / (j - i)]; }
  return e;
}
const ARTEN = ['lokal', 'edge', 'datei', 'eleven', 'cmd'], artVon = n => /^[a-z]{2,3}-[A-Z]{2}-/.test(n) ? 'edge' : 'lokal', FRAU = /^(zoey|juniper|everly|harper|hadley|delia|marlowe|brooklyn|maeve|freya|lottie|[ab]f_.*)$/i;
const stimmeVon = (k, sp) => { // „Trevor +5%“ oder „am_michael“ = lokal (Phonon, Kokoro), „en-US-…Neural +10%“ = online (edge-tts), „datei aufnahme.wav“ = eigene Aufnahme
  const c = k.cast[sp] || {}, w = k.stimme.match(/(?:[^\s"]|"[^"]*")+/g).map(x => x.replace(/"/g, '')); let [art, ...r] = ARTEN.includes(w[0]) ? w : [artVon(w[0]), ...w];
  if (c.stimme && !['cmd', 'datei'].includes(art)) { r = [c.stimme, c.tempo || r[1]]; if (art !== 'eleven') art = artVon(c.stimme); }
  if (art === 'lokal' && !/^[a-z][fm]_/.test(r[0])) r[0] = frei(r[0]); // Old_Mortlake → Old Mortlake
  if (art === 'lokal' && k.ersatz) { art = 'edge'; r = [FRAU.test(r[0]) ? 'en-US-AvaMultilingualNeural' : 'en-US-BrianMultilingualNeural', '+18%']; }
  return { art, r, hoch: num(c.hoch || 1) };
};
async function sprich(woerter, v, cache, stil) { // hoch=1.15 macht aus derselben Stimme eine andere Figur
  const e = await sprichRoh(woerter, v, cache, stil), q = v.hoch; if (q === 1) return e; const y = new Float32Array(Math.floor(e.y.length / q)); for (let i = 0; i < y.length; i++) { const x = i * q, j = Math.floor(x); y[i] = e.y[j] + ((e.y[j + 1] ?? 0) - e.y[j]) * (x - j); } return { y, zeit: e.zeit.map(([a, b]) => [a / q, b / q]) };
}
const pfad = (text, art, r, cache) => path.join(cache, crypto.createHash('sha1').update(['2', art, ...r, text].join('|')).digest('hex').slice(0, 16));
const PY = [path.join(HIER, '.venv/bin/python'), path.join(HIER, '.venv/Scripts/python.exe')].find(p => fs.existsSync(p)) || 'python3', edge = (r, f) => [PY, [path.join(HIER, 'stimme.py'), r[0], r[1] || '+0%', f]], sprecher = (...a) => [PY, [path.join(HIER, 'sprecher.py'), ...a]];
const STILWORT = { frech: 'froh', wut: 'laut', panik: 'laut', schock: 'laut', sorge: 'spannung', kalt: 'spannung', muede: 'leise', schlaf: 'leise', denk: 'ernst', tot: 'ernst', ok: 'normal', loud: 'laut', shout: 'laut', whisper: 'leise', quiet: 'leise', happy: 'froh', serious: 'ernst', tense: 'spannung', fast: 'schnell', slow: 'langsam' }; // Stimmungen und englische Wörter gehen auch
const STILE = ['normal', 'auf', 'ab', 'hook', 'laut', 'froh', 'leise', 'ernst', 'spannung', 'schnell', 'langsam'];
const stilVon = (shots, i) => { // so wird die Zeile gespielt: Angabe „(leise)“ am Zeilenanfang, sonst aus Satzzeichen, Stimmung und Stelle im Video
  const s = shots[i], t = s.woerter.map(w => w.s).join(' '), m = s.redet && s.leute.find(l => l.wer === s.redet)?.mood; if (s.stil) return s.stil; if (s.f.stille) return 'ernst'; if (!shots.slice(0, i).some(x => x.woerter.length)) return 'hook';
  if (['wut', 'panik', 'schock'].includes(m) || /!["“]?$/.test(t)) return 'laut'; if (['froh', 'frech'].includes(m)) return 'froh'; if (['sorge', 'kalt', 'tot', 'muede', 'schlaf'].includes(m)) return 'spannung'; if (/…|\.\.\./.test(t)) return 'spannung'; return i % 2 ? 'auf' : 'ab';
}, markiert = w => w.map(x => (x.hl ? '*' : '') + x.s).join(' '), lokalStimme = (k, s) => stimmeVon(k, s.redet).art === 'lokal';
const redezug = (shots, i) => { let j = i + 1; while (j < shots.length && shots[j].woerter.length && shots[j].redet === shots[i].redet) j++; return j; };
async function vorab(k, shots, cache) { // alle fehlenden Sprachstücke holen: lokale in einem Rutsch, Online-Stimmen vier gleichzeitig; Fehler meldet danach sprichRoh
  const offen = () => { const m = new Map(); for (let i = 0; i < shots.length;) { if (!shots[i].woerter.length) { i++; continue; } const { art, r } = stimmeVon(k, shots[i].redet), lok = art === 'lokal', j = lok ? i + 1 : redezug(shots, i), w = shots.slice(i, j).flatMap(s => s.woerter), stil = lok ? stilVon(shots, i) : '', text = lok ? markiert(w) : w.map(x => x.s).join(' '), f = pfad(text + stil, art, r, cache); if (!fs.existsSync(f + '.json')) m.set(f, [r, text, art, stil]); i = j; } return [...m]; };
  const prozess = (c, ein) => new Promise(ok => { let aus = ''; const p = spawn(...c, { stdio: ['pipe', 'ignore', 'pipe'] }); p.stderr.on('data', d => { aus = (aus + d).slice(-2000); }); p.on('close', n => ok(n ? aus.trim().split('\n').at(-1) || 'Fehler ' + n : '')).on('error', e => ok(e.message)); p.stdin.on('error', () => {}); p.stdin.end(ein); });
  const lokal = offen().filter(x => x[1][2] === 'lokal');
  if (lokal.length) { const e = await prozess(sprecher(), JSON.stringify(lokal.map(([f, [r, text, , stil]]) => [r[0], r[1] || '', f, text, stil]))); if (e) { if (/voice/i.test(e)) throw new Error(e); k.ersatz = true; console.log(`! Die lokale Stimme läuft hier nicht (${e.slice(0, 160)}). Nehme die Online-Stimme.`); } }
  const rest = offen().filter(x => x[1][2] === 'edge'); await Promise.all([1, 2, 3, 4].map(async () => { for (let x; x = rest.shift();) await prozess(edge(x[1][0], x[0]), x[1][1]); }));
}
async function sprichRoh(w, { art, r }, cache, stil) {
  const woerter = w.map(x => x.s), text = woerter.join(' '), lok = art === 'lokal', f = pfad(lok ? markiert(w) + stil : text, art, r, cache);
  if (art === 'cmd') {
    const wav = f + '.wav'; if (!fs.existsSync(wav)) lauf(r[0], r.slice(1).map(x => x.replace('{out}', wav).replace('{text}', text)));
    if (!fs.existsSync(f + '.json')) lauf(...sprecher('--zeiten', wav, f + '.json'), { input: text });
    return { y: pcm(wav, 1, STIMMKLANG), zeit: zuordnen(woerter, JSON.parse(fs.readFileSync(f + '.json'))) };
  }
  if (!fs.existsSync(f + '.json')) {
    if (art === 'edge') lauf(...edge(r, f), { input: text });
    else if (lok) lauf(...sprecher(), { input: JSON.stringify([[r[0], r[1] || '', f, markiert(w), stil]]) });
    else if (art === 'eleven') {
      if (!process.env.ELEVENLABS_API_KEY) throw new Error('ELEVENLABS_API_KEY ist nicht gesetzt');
      const a = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${r[0]}/with-timestamps`, { method: 'POST', headers: { 'xi-api-key': process.env.ELEVENLABS_API_KEY, 'content-type': 'application/json' }, body: JSON.stringify({ text, ...(r[1] ? { model_id: r[1] } : {}) }) });
      if (!a.ok) throw new Error(`ElevenLabs ${a.status}: ${(await a.text()).slice(0, 200)}`);
      const j = await a.json(), al = j.alignment, tok = []; let w = '', s = 0; al.characters.forEach((c, i) => { if (/\s/.test(c)) { if (w) tok.push([w, s, al.character_end_times_seconds[i - 1] - s]); w = ''; } else { if (!w) s = al.character_start_times_seconds[i]; w += c; } }); if (w) tok.push([w, s, al.character_end_times_seconds.at(-1) - s]);
      fs.writeFileSync(f + '.mp3', Buffer.from(j.audio_base64, 'base64')); fs.writeFileSync(f + '.json', JSON.stringify(tok));
    } else throw new Error(`stimme: „${art}“ kenne ich nicht (${ARTEN.join(', ')})`);
  }
  return { y: pcm(f + (lok ? '.wav' : '.mp3'), 1, STIMMKLANG), zeit: zuordnen(woerter, JSON.parse(fs.readFileSync(f + '.json'))) };
}

// ---------- Uhr und Handy-Tricks: Zeiten und Geräusche ----------
function zeituhr(shots, dauer) { const S = shots.filter(s => s.uhr); if (!S.length) return null; const t = w => S.find(s => s.uhr.includes(w))?.t0; const ende = t('0') ?? dauer, tot = shots.find(s => s.trick?.art === 'schwarz' && s.t0 >= ende - .01); return { an: t('an') ?? 0, aus: t('aus') ?? (tot ? tot.t0 + .95 : undefined), ende, spruenge: S.flatMap(s => s.uhr.filter(x => /^[+-]/.test(x)).map(x => [s.t0 + .12, +x])), pausen: shots.filter(s => s.trick?.art === 'pause').map(s => [s.t0, s.t0 + s.d]) }; }
function ticken(u, dauer) { const g = []; let n = Math.ceil(rest(u, u.an) - 1e-3); for (let t = u.an; t < Math.min(dauer, u.aus ?? 1e9); t += 1 / 240) { const m = Math.ceil(rest(u, t) - 1e-3); if (m === n) continue; const sprung = u.spruenge.find(([a]) => t >= a && t < a + .01); if (sprung) g.push(sprung[1] > 0 ? ['notification-success-soft', t, -20] : ['data-decrease-short@.75', t, -21]); else if (m >= 0) { g.push([m % 2 ? 'tock' : 'tick', t, m > 15 ? -31 : m > 10 ? -28 : -23, m > 10 ? 1 : 1.12]); if (m <= 10 && m > 0) g.push(['herz', t + .5, -24 + (10 - m) * .5]); } else g.push(['tock', t, -22, .7]); n = m; } return g; }
function trickton(s) { const t = s.t0, d = s.d, a = s.trick?.art, r = [], L = s.fig ? s.leute : []; if (s.weiter) return r; if (L.some(l => l.pose === 'klopft')) for (let q = .16; q < d - .3; q += 1) r.push(['glasklopfen', t + q, -19]); if (L.some(l => l.pose === 'klebt')) r.push(['quietschen', t + .22, -27]);
  const x = { pause: [['click-rocker-firm', 0, -21], ['click-rocker-firm', d - .02, -21]], wisch: [['whoosh-slow-soft', .1, -21], ['swish-medium', .34, -21], ['whoosh-fast-soft', d - .3, -20], ['impact-medium-soft', d - .06, -21]], spiel: [['pop-large-in', .05, -22]], kreis: [['writing-pen-write', .02, -24], ['impact-medium-firm', .5, -21]], blinzel: (s.trick?.wert[0] || '0').split(',').map(o => ['swish-soft', +o + .04, -23]), zwinker: (s.woerter || []).filter(w => /^\W*(left|right)/i.test(w.s)).map(w => ['click-rocker-medium', w.a - t, -23]), niesen: [['appear-poof', 0, -14], ['impact-deep-hard', 0, -18], ['props-splash', .07, -24]].map(([n, o, db]) => [n, nieszeit(s) + o, db]), riss: [['foley-glass-touch@.7', 0, -15], ['impact-medium-hard', 0, -18]], daumen: s.trick?.wert[0] === 'kommt' ? [['whoosh-slow-soft@.7', .15, -21]] : [['whoosh-slow-medium', .1, -22], ['swish-medium', Math.max(.4, s.set === 'nachttisch' ? d - .35 : .4), -18]], raus: [['quietschen', .1, -23], ['transform-stretch', d * .42, -20], ['whoosh-slow-medium', d * .78, -17]], kippen: [['whoosh-slow-soft', .05, -21], ['impact-heavy-soft', .36, -18]], nachricht: [['notification-message-in-soft', .02, -20], ['impact-heavy-firm', .32, -17]], schwarz: [['digital-power-down', .02, -20]], starr: [['quietschen', .05, -24]], tuer: [['digital-power-down', .02, -19], ['foley-wood-slide@.55', .95, -19]] }[a]; return [...r, ...(x || []).map(([n, o, db, q]) => [n, t + o, db, q])]; }

// ---------- Zeitplan ----------
async function plane(k, shots, cache) {
  const stuecke = []; let t = 0, i = 0, geschaetzt = false; fs.mkdirSync(cache, { recursive: true }); await vorab(k, shots, cache);
  const alleW = shots.flatMap(s => s.woerter).map(x => x.s), eigen = k.stimme.startsWith('datei ') && (() => { // eigene Aufnahme: ein Stück für alles, die Wortzeiten kommen aus dem Ton
    const d = path.resolve(k.dir, k.stimme.slice(6).trim()), j = pfad(alleW.join(' ') + fs.statSync(d).mtimeMs, 'datei', [d], cache) + '.json'; if (!fs.existsSync(j)) lauf(...sprecher('--zeiten', d, j), { input: alleW.join(' ') });
    return { y: pcm(d, 1, STIMMKLANG), zeit: zuordnen(alleW, JSON.parse(fs.readFileSync(j))) }; })(); let wnr = 0;
  while (i < shots.length) {
    if (!shots[i].woerter.length) { shots[i].t0 = t; t += shots[i].d; i++; continue; }
    const lok = !eigen && lokalStimme(k, shots[i]), j = lok ? i + 1 : redezug(shots, i);
    const teil = shots.slice(i, j), w = teil.flatMap(s => s.woerter); let y, zeit;
    if (eigen) { y = eigen.y; zeit = eigen.zeit.slice(wnr, wnr += w.length); } else if (!geschaetzt) try { ({ y, zeit } = await sprich(w, stimmeVon(k, shots[i].redet), cache, lok ? stilVon(shots, i) : '')); } catch (e) { console.log(`! Stimme ging nicht (${e.message})\n! Zeiten sind nur geschätzt.`); geschaetzt = true; }
    if (geschaetzt) { let u = 0; zeit = w.map(x => { const a = u; u += .1 + norm(x.s).length * .048 + (/[.!?]$/.test(x.s) ? .25 : /[,:;]$/.test(x.s) ? .12 : 0); return [a, u]; }); }
    let kurz = 0, ab = Math.max(0, zeit[0][0] - .04); const start = t, schnipsel = []; // lange Sprechpausen herausschneiden
    w.forEach((x, n) => {
      const [a, b] = zeit[n], c = zeit[n + 1]?.[0]; if (n === 0) kurz = ab; x.a = start + a - kurz; x.b = start + b - kurz; const max = /…$|\.\.\.$/.test(x.s) ? .34 : /[.!?:]$/.test(x.s) ? .2 : .08;
      if (c == null) schnipsel.push([ab, Math.min(b + .16, y ? y.length / SR : b + .16)]); else if (c - b > max + .03) { schnipsel.push([ab, b + max * .6]); const neu = c - max * .4; kurz += neu - (b + max * .6); ab = neu; }
    });
    if (y) { let u = start; for (const [a, b] of schnipsel) { stuecke.push({ t: u, y: y.subarray(Math.floor(a * SR), Math.ceil(b * SR)) }); u += b - a; } }
    teil.forEach(s => { s.t0 = s.woerter[0].a; }); teil[0].t0 = start; t = w.at(-1).b + (/[.!?…]$/.test(w.at(-1).s) ? .07 : .03); if (teil.at(-1).ein === 'roulette') t = Math.max(t, teil.at(-1).t0 + 2.4); i = j;
  }
  const dauer = t + (shots.at(-1).ein === 'teaser' ? 1.3 : .5); shots.forEach((s, n) => { s.d = (shots[n + 1]?.t0 ?? dauer) - s.t0; }); if (!['arena', 'roulette'].includes(shots[0].ein)) shots[0].steht = true; shots[0].neu = false; let wn = 0;
  shots.forEach((s, n) => { // Regie: Umschnitte in langen Einstellungen, Übergänge bei neuem Ort, Roulette über mehrere Zeilen
    const v = shots[n - 1]; s.k0 = n; if (s.ein === 'haus') s.von = v?.ein === 'haus' && v.wert.join() === s.wert.join() ? v.ziel : s.ziel; s.kut = [s.t0]; const end = s.t0 + s.d; if (s.woerter.length) s.woerter.forEach((w, q) => { const d = w.a - s.kut.at(-1), z = s.woerter[q - 1]; if (z && end - w.a > .55 && (d > 1.7 || d > .95 && (w.hl && !z.hl || /[.,!?:;–…]$/.test(z.s)))) s.kut.push(w.a); }); else for (let q = s.t0 + 1.4; q < end - .6; q += 1.4) s.kut.push(q);
    if (s.weiter && s.trick) s.tt0 = v.tt0 ?? v.t0; if (v && !s.weiter && k.rahmen) { if (v.set !== s.set && !DU.includes(v.set) && !DU.includes(s.set)) s.wechsel = { daumen: 'hoch', raus: 'zoom' }[v.trick?.art] || 'zoom'; } else if (v && !s.weiter) { if (v.set !== s.set || v.foto !== s.foto) s.wechsel = ['links', 'zoom', 'hoch', 'dreh', 'rechts'][wn++ % 5]; else if (s.ein && s.ein !== v.ein || !s.ein && v.ein === 'haus' || s.ein === 'gross') s.wechsel = ['zoom', 'hoch', 'links'][wn++ % 3]; }
    if (s.ein === 'roulette' && !s.weiter) { let j = n + 1; while (shots[j]?.weiter) j++; const N = shots[n + 1], stop = N?.weiter && !N.woerter.length ? N.t0 - s.t0 + .12 : s.d - .9, rollt = Math.max(2.2, stop); for (const x of shots.slice(n, j)) Object.assign(x, { grund: s.t0, rollt, runden: s.runden, sieg: s.sieg, stamp: s.stamp, steht: false }); s.ende = shots[j - 1].t0 + shots[j - 1].d - s.t0; }
  });
  // „=“ läuft im selben Bild weiter: Kamera und Animation starten nicht neu
  const cap = [], alle = shots.flatMap(s => s.woerter.map(w => ({ ...w, stumm: s.f.stumm, wer: s.redet || '' }))), farben = w => k.rahmen ? w ? B.TAFEL.P[k.cast[w]?.farbe] || k.cast[w]?.farbe || '#ffc53d' : '#8fdcff' : undefined; let g = null;
  alle.forEach((w, n) => { const s = w.s.replace(/[„“"()]/g, ''), v = alle[n - 1]; if (!norm(s)) return; if (g && g.hl === w.hl && g.wer === w.wer && !g.zu && (g.s + ' ' + s).length <= (w.hl ? 13 : 17) && w.a - g.e < .35) { g.s += ' ' + s; g.w.push([s, w.a]); } else cap.push(g = { a: w.a, s, hl: w.hl, wer: w.wer, farbe: farben(w.wer), w: [[s, w.a]] }); g.e = w.b; g.zu = /[.,!?:;–…]$/.test(s); });
  cap.forEach((c, n) => { c.b = Math.min(cap[n + 1]?.a ?? c.e + .5, c.e + .6); c.s = c.s.replace(/[.,:;–]+$/, ''); const l = c.w.at(-1); l[0] = l[0].replace(/[.,:;–]+$/, ''); });
  const uhr = zeituhr(shots, dauer), geraeusche = [...uhr ? ticken(uhr, dauer) : [], ...shots.flatMap(trickton)]; let quietsch = -99; for (const g of geraeusche) if (g[0] === 'quietschen') { if (g[1] - quietsch < 16) { g[0] = 'impact-light-soft'; g[2] = -25; } else quietsch = g[1]; } // Scheibe quietscht nur ab und zu
  const hud = shots.filter(s => s.hud).map(s => ({ t: s.t0, ...s.hud }));
  return { tl: { shots: shots.map(({ hud, ...s }) => ({ ...s, stumm: s.f.stumm })), cap, hud, cast: k.cast, look: k.look, ton: k.ton, rahmen: k.rahmen, uhr, geraeusche, sprache: k.sprache, marke: k.marke, hook: k.hook === 'aus' ? '' : k.hook || '', dauer, fotos: [...new Set(shots.map(s => s.foto).filter(Boolean))], icons: [...new Set([...shots.flatMap(symbole), ...koepfe(k)])] }, stuecke, geschaetzt };
}

// ---------- Prüfer: findet die häufigsten Gründe, warum ein Video liegen bleibt ----------
function pruefe(k, shots, tl, datei) {
  const w = [], W = shots.flatMap(s => s.woerter), text = W.map(x => x.s).join(' '), saetze = text.split(/(?<=[.!?…])\s+/), hook = W.findIndex(x => /[.!?…]$/.test(x.s)), d = tl.dauer, rede = W.reduce((s, x) => s + x.b - x.a, 0), tempo = W.length / (shots.filter(s => s.woerter.length).reduce((s, x) => s + x.d, 0) || 1);
  const stumm = !W.length, sim = shots.some(s => s.sim); if (W[hook]?.b > 3.2) w.push(`Hook: erster Satz dauert ${W[hook].b.toFixed(1)} s (Ziel unter 3 s)`);
  if (!stumm && !shots.slice(0, 3).some(s => s.redet) && !sim && !/\b(du|dir|dich|dein\w*|er|sie|ihn|ihm|dieser?|dieses|you|your|he|she|they|this|these|his|her|one of)\b/i.test(shots.slice(0, 3).map(s => s.woerter.map(x => x.s).join(' ')).join(' '))) w.push('Einstieg ohne „du“ und ohne handelnde Person');
  if (d < 61) w.push(`${d.toFixed(1)} s: unter 1 Minute, damit nicht für Creator Rewards geeignet`); if (d > 100) w.push(`${d.toFixed(1)} s: ziemlich lang, Ziel 62–90 s`);
  if (!stumm && !sim && (tempo < 2.5 || tempo > 4.3)) w.push(`Sprechtempo ${tempo.toFixed(1)} Wörter/s (Ziel 2,7–4,1)`);
  saetze.filter(s => s.split(' ').length > 15).slice(0, 3).forEach(s => w.push(`Satz zu lang (${s.split(' ').length} Wörter): „${s.slice(0, 45)}…“`));
  let n = 0; shots.forEach((s, i) => { n = s.weiter ? n + s.d : s.d; if (n > 5 && !shots[i + 1]?.weiter && !['arena', 'groesse', 'roulette'].includes(s.ein)) w.push(`Z${s.nr}: dasselbe Bild steht ${n.toFixed(1)} s`); });
  const wild = shots.filter(s => !s.weiter).length + shots.reduce((q, s) => q + s.props.length + s.ueber.length + (s.stamp ? 1 : 0), 0); if (!sim && wild / d * 10 < 4.5) w.push(`Zu ruhig: nur ${(wild / d * 10).toFixed(1)} neue Bilder oder Dinge je 10 s (Ziel über 5) – mehr *symbol, +symbol, zahl, karte, stempel`);
  for (const s of shots) if (s.ende && s.ende < s.rollt + .9) w.push(`Z${s.nr}: nach dem Roulette fehlt Zeit für die Auflösung – direkt danach eine Zeile „[1.2] | =“`);
  if (!k.hook) w.push('Keine Zeile „hook: …“ im Kopf: große Schrift in den ersten 3 Sekunden fehlt');
  if (!shots.slice(-5).some(s => s.woerter.some(x => /\?$/.test(x.s)) || s.ein === 'wahl' || s.ein === 'teaser')) w.push('Am Ende fehlt eine Frage oder ein Ausblick (teaser)');
  if (/\d\d|\d ?%/.test(text) && !k.quelle.length) w.push('Zahlen im Text, aber keine Zeile „quelle: …“');
  const log = path.join(path.dirname(datei), 'folgen.tsv'), me = path.basename(datei); if (fs.existsSync(log) && fs.readFileSync(log, 'utf8').split('\n').some(z => { const c = z.split('\t'); return c[1] !== me && c[2] === k.titel; })) w.push(`Titel „${k.titel}“ gab es schon (folgen.tsv)`);
  return { w, kopf: `${d.toFixed(1)} s · ${shots.length} Einstellungen · ${W.length} Wörter${stumm ? '' : ` · ${tempo.toFixed(1)} Wörter/s`} · Look ${tl.look}${shots.find(s => s.sim) ? ' · Sieger: ' + shots.find(s => s.sim).sim.n[shots.find(s => s.sim).sim.sieger][0] : ''}` };
}


// ---------- Ausgabe ----------
const holer = async tl => { if (tl.look !== '3d') return null; tl.icons3 = tl.icons; const d = await starte({ tl, ...B.TAFEL, icon: B.rohIcon, font: B.FONT }); let vi = -1, vor = null; return { ende: d.ende, gpu: d.gpu, async holen(t) { const i = Math.max(0, tl.shots.findLastIndex(s => s.t0 <= t + 1e-6)), s = tl.shots[i], a = i && s.wechsel && t - s.t0 < .2 && vi !== i ? (vi = i, d.bild(s.t0 - .002)) : null, b = d.bild(t); if (a) vor = await loadImage(await a); return { jetzt: await loadImage(await b), vor }; } }; };
const bereit = async tl => { B.look(tl.look); B.sprache(tl.sprache, tl.ton); B.rahmen(tl.rahmen); await B.lade(tl.icons); for (const f of tl.fotos) await B.ladeFoto(f); };
async function bogen(tl, ziel) {
  const d3 = await holer(tl);
  const n = tl.shots.length, sp = Math.min(8, n), bw = 130, bh = 231, k = createCanvas(sp * bw, Math.ceil(n / sp) * bh), x = k.getContext('2d'), cv = createCanvas(B.W, B.H), c = cv.getContext('2d'); x.imageSmoothingQuality = 'high';
  for (const [i, s] of tl.shots.entries()) { const t = s.t0 + Math.max(s.d * .75, Math.min(s.d - .04, .9)); B.zeichne(c, tl, t, d3 && await d3.holen(t)); const X = i % sp * bw, Y = Math.floor(i / sp) * bh; x.drawImage(cv, X, Y, bw, bh); x.fillStyle = '#000'; x.fillRect(X, Y, 26, 16); x.fillStyle = '#fff'; x.font = '13px Baloo'; x.textBaseline = 'middle'; x.textAlign = 'left'; x.fillText(String(i + 1), X + 4, Y + 9); } d3?.ende();
  fs.writeFileSync(ziel, k.toBuffer('image/png'));
}
async function teil([tlf, a, b, ziel]) {
  const tl = JSON.parse(fs.readFileSync(tlf)); await bereit(tl); const cv = createCanvas(B.W, B.H), c = cv.getContext('2d'), d3 = await holer(tl); let p3 = d3 && +a < +b ? d3.holen(+a / FPS) : null;
  const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', `${B.W}x${B.H}`, '-r', String(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', ['comic', 'neon'].includes(tl.look) ? '21' : '25', '-maxrate', '6M', '-bufsize', '12M', '-bf', '0', '-threads', '2', '-pix_fmt', 'yuv420p', ziel], { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = +a; i < +b; i++) { if (+a === 0 && i && i % Math.ceil(b / 5) === 0) console.log(`… ${Math.round(i / b * 100)} %`); const im = d3 && await p3; if (d3 && i + 1 < +b) p3 = d3.holen((i + 1) / FPS); B.zeichne(c, tl, i / FPS, im); if (!ff.stdin.write(Buffer.from(cv.data()))) await new Promise(r => ff.stdin.once('drain', r)); }
  d3?.ende(); ff.stdin.end(); const code = await new Promise(r => ff.on('close', r)); process.exit(code);
}
const klangbild = () => { const z = Object.entries(zaehlung).filter(([k]) => !/^(tick|tock|herz|click-rocker-firm)$/.test(k)).sort((a, b) => b[1] - a[1]); return `Geräusche: ${z.reduce((s, x) => s + x[1], 0)}, davon ${z.length} verschiedene; am häufigsten ${z.slice(0, 3).map(x => `${x[0]} ${x[1]}×`).join(', ')}`; };
function mische(bild, wav, ziel) { // Bild unverändert übernehmen, Ton auf −14 LUFS bringen
  const m = JSON.parse(lauf('ffmpeg', ['-hide_banner', '-i', wav, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-']).stderr.toString().match(/\{[^{}]*\}\s*$/)[0]);
  lauf('ffmpeg', ['-v', 'error', '-y', ...bild, '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-af', `loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}`, '-ar', '44100', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', ziel + '.teil.mp4']); fs.renameSync(ziel + '.teil.mp4', ziel);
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
  const nb = a.indexOf('--bild'); if (nb >= 0) { await bereit(tl); const s = tl.shots[num(a[nb + 1]) - 1], cv = createCanvas(B.W, B.H), d3 = await holer(tl), tz = s.t0 + s.d * .75; B.zeichne(cv.getContext('2d'), tl, tz, d3 && await d3.holen(tz)); d3?.ende(); const kl = createCanvas(540, 960); kl.getContext('2d').drawImage(cv, 0, 0, 540, 960); const z = path.join(aus, name + '.bild.png'); fs.writeFileSync(z, kl.toBuffer('image/png')); console.log('Bild: ' + z); return; }
  if (a.includes('--messen')) { await bereit(tl); const d3 = await holer(tl), cv = createCanvas(B.W, B.H), c = cv.getContext('2d'); await d3?.holen(0); const m0 = Date.now(), n = 30; for (let i = 0; i < n; i++) { const t = tl.dauer * i / n; B.zeichne(c, tl, t, d3 && await d3.holen(t)); } const f = n / (Date.now() - m0) * 1000; console.log(`Grafik: ${d3?.gpu() || '2D'}\nBilder: ${f.toFixed(1)} je Sekunde und Prozess`); d3?.ende(); return; }
  if (geschaetzt) { console.log('ABBRUCH: ohne Stimme kein Video.'); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'wv-')), tlf = path.join(tmp, 'tl.json'), wav = path.join(tmp, 'ton.wav'), ziel = path.join(aus, name + '.mp4'); fs.writeFileSync(tlf, JSON.stringify(tl)); fs.writeFileSync(wav, tonspur(tl, stuecke, k, dir));
  if (a.includes('--ton')) { const d = fs.existsSync(ziel) ? +lauf('ffprobe', ['-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=duration', '-of', 'csv=p=0', ziel]).stdout.toString() : 0; if (Math.abs(d - tl.dauer) > .12) { console.log(d ? `ABBRUCH: Das Video ist ${d.toFixed(1)} s lang, die Folge jetzt ${tl.dauer.toFixed(1)} s. Erst „vv video“.` : 'ABBRUCH: Es gibt noch kein Video. Erst „vv video“.'); process.exit(1); } mische(['-i', ziel], wav, ziel); fs.rmSync(tmp, { recursive: true, force: true }); console.log(klangbild() + `\nNur der Ton ist neu: ${ziel}`); return; }
  const F = Math.round(tl.dauer * FPS), N = tl.look === '3d' ? Math.max(1, Math.min(4, Math.floor(os.cpus().length / 1.4))) : Math.max(1, Math.min(os.cpus().length, 12)), gr = i => Math.round(F * i / N / 2) * 2, segs = [...Array(N).keys()].map(i => path.join(tmp, `s${i}.mp4`));
  await Promise.all(segs.map((z, i) => new Promise((ok, no) => spawn(process.execPath, [fileURLToPath(import.meta.url), '--teil', tlf, gr(i), i === N - 1 ? F : gr(i + 1), z], { stdio: 'inherit' }).on('close', c => c ? no(new Error(`Teil ${i} ist abgebrochen`)) : ok()))));
  fs.writeFileSync(path.join(tmp, 'l.txt'), segs.map(z => `file '${z}'`).join('\n'));
  mische(['-f', 'concat', '-safe', '0', '-i', path.join(tmp, 'l.txt')], wav, ziel);
  fs.rmSync(tmp, { recursive: true, force: true }); fs.writeFileSync(path.join(aus, name + '.post.txt'), [k.post || k.titel, '', ...k.quelle.map(q => 'Quelle: ' + q)].join('\n').trim() + '\n');
  const log = path.join(dir, 'folgen.tsv'), alt = fs.existsSync(log) ? fs.readFileSync(log, 'utf8').split('\n').filter(z => z && z.split('\t')[1] !== path.basename(datei)) : []; fs.writeFileSync(log, [...alt, [new Date().toISOString().slice(0, 10), path.basename(datei), k.titel, Math.round(tl.dauer) + ' s'].join('\t')].join('\n') + '\n');
  console.log(klangbild()); console.log(`Fertig in ${Math.round((Date.now() - t0) / 1000)} s: ${ziel} (${(fs.statSync(ziel).size / 1e6).toFixed(1)} MB)`);
}
if (process.argv[2] === '--teil') await teil(process.argv.slice(3)); else await main(process.argv.slice(2)).catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
