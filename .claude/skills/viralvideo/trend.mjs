#!/usr/bin/env node
// trend.mjs – findet, was gerade überdurchschnittlich läuft, und zeigt, wie es gemacht ist. Kostet keine Tokens außer der kurzen Ausgabe.
//   vv radar [genre] [--tage 21] [--alle]   Ausreißer aus kanaele.txt (nur neue, --alle zeigt auch schon gezeigte)
//   vv kanal NAME [NAME …]                  Kanäle vergleichen, bevor sie in kanaele.txt kommen
//   vv ansehen URL                          ein Video zerlegen: Bilder, Schnitte, Lautheit, Sprechertext
import fs from 'node:fs'; import path from 'node:path'; import os from 'node:os'; import { spawn } from 'node:child_process'; import { fileURLToPath } from 'node:url';
const HIER = path.dirname(fileURLToPath(import.meta.url)), venv = path.join(HIER, '.venv/bin/yt-dlp'), YT = fs.existsSync(venv) ? venv : 'yt-dlp';
const lauf = (cmd, args, ms = 50000) => new Promise(ok => { const p = spawn(cmd, args), o = [], e = []; const t = setTimeout(() => p.kill('SIGKILL'), ms); p.stdout.on('data', d => o.push(d)); p.stderr.on('data', d => e.push(d)); p.on('error', x => { clearTimeout(t); ok({ out: '', err: x.message, code: 1 }); }); p.on('close', code => { clearTimeout(t); ok({ out: Buffer.concat(o).toString(), err: Buffer.concat(e).toString(), code }); }); });
const zahl = z => /^\d+(\.\d+)?$/.test(z) ? +z : 0, kurz = n => n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? Math.round(n / 1e3) + 'k' : String(Math.round(n)), mitte = a => { const s = [...a].sort((x, y) => x - y), h = s.length >> 1; return s.length % 2 ? s[h] : ((s[h - 1] ?? 0) + (s[h] ?? 0)) / 2; };
const link = (k, id) => k.startsWith('yt:') ? `https://www.youtube.com/shorts/${id}` : `https://www.tiktok.com/@${k}/video/${id}`;

async function hol(k, n = 60) {
  if (k.startsWith('yt:')) { // YouTube zeigt die Aufrufe direkt auf der Kanalseite (ohne Datum, neueste zuerst)
    const r = await lauf('curl', ['-sL', '--compressed', '-m', '30', '-H', 'Accept-Language: en-US', '-H', 'Cookie: SOCS=CAI', '-A', 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36', `https://www.youtube.com/@${k.slice(3).replace(/^@/, '')}/shorts`]), M = { thousand: 1e3, million: 1e6, billion: 1e9 };
    const v = [...r.out.matchAll(/"shorts-shelf-item-([\w-]{11})","accessibilityText":"((?:[^"\\]|\\.)*?), ([\d.,]+) ?(thousand|million|billion)? views?/g)].slice(0, 30).map(m => ({ id: m[1], t: m[2].replace(/\\u0026/g, '&').replace(/\\(.)/g, '$1'), v: parseFloat(m[3].replace(/,/g, '')) * (M[m[4]] || 1), l: 0, d: 0, tag: 'neu', k }));
    return { k, v, m: mitte(v.map(x => x.v)), err: v.length ? '' : r.err.trim().slice(0, 140) || 'keine Shorts gefunden (Name richtig?)' };
  }
  const url = `https://www.tiktok.com/@${k.replace(/^@/, '')}`;
  const r = await lauf(YT, ['--flat-playlist', '--playlist-end', String(n), '--print', '%(view_count)s\t%(like_count)s\t%(duration)s\t%(upload_date)s\t%(id)s\t%(title).110s', url]);
  const v = r.out.split('\n').map(z => z.split('\t')).filter(z => z.length > 5 && zahl(z[0])).map(z => ({ v: zahl(z[0]), l: zahl(z[1]), d: zahl(z[2]), tag: z[3], id: z[4], t: z.slice(5).join(' ').replace(/#\S+/g, '').trim() || '(ohne Text)', k }));
  return { k, v, m: mitte(v.map(x => x.v)), err: v.length ? '' : (r.err.split('\n').find(z => /ERROR/.test(z)) || 'nichts gefunden').slice(0, 140) };
}
async function alle(liste, f, n = 6) { const aus = []; let i = 0; await Promise.all(Array(Math.min(n, liste.length)).fill(0).map(async () => { while (i < liste.length) { const j = i++; aus[j] = await f(liste[j]); } })); return aus; }

async function radar(a) {
  const dat = [path.join(process.cwd(), 'kanaele.txt'), path.join(HIER, 'kanaele.txt')].find(f => fs.existsSync(f)), ti = a.indexOf('--tage'), tage = ti >= 0 ? +a[ti + 1] : 21, genre = a.find((x, i) => !x.startsWith('--') && a[i - 1] !== '--tage');
  const ks = fs.readFileSync(dat, 'utf8').split('\n').map(z => z.replace(/#.*/, '').trim().split(/\s+/)).filter(z => z.length > 1 && (!genre || z[0] === genre)); if (!ks.length) return console.log(`Kein Kanal für „${genre}“ in ${dat}`);
  const ab = new Date(Date.now() - tage * 864e5).toISOString().slice(0, 10).replace(/-/g, ''), gd = path.join(process.cwd(), '.gesehen'), ges = new Set(fs.existsSync(gd) && !a.includes('--alle') ? fs.readFileSync(gd, 'utf8').split('\n') : []);
  const R = await alle(ks, async ([g, k]) => ({ g, ...await hol(k) })), tot = R.filter(r => !r.v.length).map(r => r.k);
  const h = R.flatMap(r => r.v.filter(x => (!/^\d{8}$/.test(x.tag) || x.tag >= ab) && x.v >= 20000 && r.v.length > 4).map(x => ({ ...x, g: r.g, q: x.v / Math.max(r.m, 500) }))).filter(x => x.q >= 1.5 && !ges.has(x.id)).sort((x, y) => Math.log10(y.v) * Math.log2(y.q + 1) - Math.log10(x.v) * Math.log2(x.q + 1));
  const jeK = {}, top = h.filter(x => (jeK[x.k] = (jeK[x.k] || 0) + 1) <= 3).slice(0, 14);
  console.log(`${ks.length} Kanäle, letzte ${tage} Tage, ${h.length} Ausreißer. xN = N-mal so viele Views wie im Kanal üblich.`); for (const x of top) console.log(`x${x.q >= 10 ? Math.round(x.q) : x.q.toFixed(1)} ${kurz(x.v)} ${x.l ? (100 * x.l / x.v).toFixed(0) + '%❤ ' : ''}${Math.round(x.d) || '?'}s ${x.g} @${x.k}: ${x.t.slice(0, 80)} ${link(x.k, x.id)}`);
  const gm = {}; for (const r of R) if (r.v.length) { const n = r.v.filter(x => !/^\d{8}$/.test(x.tag) || x.tag >= ab).map(x => x.v); if (n.length) (gm[r.g] ||= []).push(...n); } console.log('Üblich je Genre: ' + Object.entries(gm).map(([g, v]) => [mitte(v), g, v.length]).sort((x, y) => y[0] - x[0]).map(([m, g, n]) => `${g} ${kurz(m)} (${n})`).join(' · ')); if (tot.length) console.log('Ohne Antwort: ' + tot.join(', '));
  fs.appendFileSync(gd, top.map(x => x.id).join('\n') + '\n');
}
async function kanal(n) { const R = await alle(n, k => hol(k, 60)); for (const r of R) { if (!r.v.length) { console.log(`@${r.k}: ${r.err}`); continue; } const t = r.v.reduce((a, b) => b.v > a.v ? b : a); console.log(`@${r.k}: ${r.v.length} Videos, üblich ${kurz(r.m)}, bestes ${kurz(t.v)} (x${Math.round(t.v / Math.max(1, r.m))}), ${Math.round(mitte(r.v.map(x => x.d)))}s, neuestes ${r.v.map(x => x.tag).sort().at(-1)} | ${t.t.slice(0, 70)} ${link(r.k, t.id)}`); } }

async function ansehen(url) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'tr-')), f = path.join(tmp, 'v.mp4');
  const r = await lauf(YT, ['-f', 'b[height<=1100]/b/bv*+ba', '-S', 'res:480', '--write-subs', '--write-auto-subs', '--sub-langs', 'de.*,ger.*,en.*,eng.*', '--sub-format', 'vtt/srt/best', '--no-simulate', '--print', '%(view_count)s\t%(like_count)s\t%(comment_count)s\t%(repost_count)s\t%(duration)s\t%(upload_date)s\t%(uploader)s\t%(description).300s', '--merge-output-format', 'mp4', '-o', path.join(tmp, 'v.%(ext)s'), url], 90000);
  if (!fs.existsSync(f)) { const a = fs.readdirSync(tmp).find(x => /^v\.(webm|mkv|mov)$/.test(x)); if (a) fs.renameSync(path.join(tmp, a), f); else { if (/not a bot/.test(r.err)) console.log('YouTube gibt dieses Video hier nicht heraus. TikTok-Kopie suchen oder Aufbau aus dem Titel ableiten.'); else console.log('Ging nicht: ' + (r.err.split('\n').find(z => /ERROR/.test(z)) || r.err).slice(0, 200)); fs.rmSync(tmp, { recursive: true }); return; } }
  const [v, l, c, s, , tag, wer, ...txt] = r.out.trim().split('\n').join(' ').split('\t'), D = +(await lauf('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f])).out || 30, H = Math.min(3, D), ziel = path.join(process.cwd(), 'trend.png');
  const zelle = 'scale=130:231:force_original_aspect_ratio=decrease,pad=130:231:(ow-iw)/2:(oh-ih)/2';
  const [, sc, eb] = await Promise.all([
    lauf('ffmpeg', ['-v', 'error', '-y', '-i', f, '-filter_complex', `[0:v]split[a][b];[a]trim=0:${H},setpts=PTS-STARTPTS,fps=${8 / H}:round=down,${zelle},tile=8x1:nb_frames=8[x];[b]trim=${H},setpts=PTS-STARTPTS,fps=${24 / Math.max(1, D - H)}:round=down,${zelle},tile=8x3:nb_frames=24[y];[x][y]vstack`, '-frames:v', '1', ziel]),
    lauf('ffmpeg', ['-hide_banner', '-i', f, '-an', '-vf', "scale=180:-1,select='gt(scene,0.28)',showinfo", '-f', 'null', '-']), lauf('ffmpeg', ['-hide_banner', '-nostats', '-i', f, '-vn', '-af', 'ebur128', '-f', 'null', '-'])]);
  const cut = [...sc.err.matchAll(/pts_time:([\d.]+)/g)].map(m => +m[1]), lu = eb.err.match(/I:\s+(-?[\d.]+) LUFS(?![\s\S]*I:\s)/)?.[1], P = n => zahl(v) && zahl(n) ? (100 * zahl(n) / zahl(v)).toFixed(1) + '%' : '?';
  console.log(`@${wer} ${tag} · ${kurz(zahl(v))} Views · Likes ${P(l)} · Kommentare ${P(c)} · geteilt ${P(s)} · ${D.toFixed(0)} s · ${cut.length} harte Schnitte (${cut.filter(x => x < 8).length} in den ersten 8 s) · ${lu ?? '?'} LUFS\nText: ${txt.join(' ').slice(0, 240)}`);
  const sub = fs.readdirSync(tmp).filter(x => /\.(vtt|srt)$/.test(x)).sort((a, b) => /de|ger/.test(b) - /de|ger/.test(a))[0]; if (sub) { const z = []; for (const q of fs.readFileSync(path.join(tmp, sub), 'utf8').split('\n')) { const y = q.replace(/<[^>]+>/g, '').trim(); if (y && !/-->|^WEBVTT|^\d+$|^(Kind|Language):/.test(y) && z.at(-1) !== y) z.push(y); } const t = z.join(' '); console.log(`Sprechertext (${sub.split('.').at(-2)}, ${t.split(' ').length} Wörter): ${t.slice(0, 1800)}${t.length > 1800 ? ' …' : ''}`); } else console.log('Sprechertext: keine Untertitel vorhanden, Bilder lesen.');
  console.log(`Bilder: ${ziel} (Reihe 1 = erste ${H} s, danach alle ${((D - H) / 24).toFixed(1)} s ein Bild)`); fs.rmSync(tmp, { recursive: true, force: true });
}
const [was, ...a] = process.argv.slice(2);
if (was === 'radar') await radar(a); else if (was === 'kanal' && a.length) await kanal(a); else if (was === 'ansehen' && a[0]) await ansehen(a[0]); else console.log('Aufruf: node trend.mjs radar [genre] [--tage 21] [--alle] | kanal NAME … | ansehen URL');
