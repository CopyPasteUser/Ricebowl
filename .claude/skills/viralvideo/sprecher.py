# Spricht Zeilen mit Phonon (kostenlos, läuft auf dem eigenen Rechner) und findet die Zeit jedes Wortes.
#   stdin: JSON [[Stimme, Tempo, Ziel, Text], …]          → Ziel.wav + Ziel.json = [[Wort, Start, Dauer], …]
#   sprecher.py --zeiten datei.wav ziel.json  (Text: stdin) → nur die Wortzeiten einer fertigen Aufnahme
import json, os, re, subprocess, sys
import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
KERNE = max(1, min(6, os.cpu_count() or 4))
EINER = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
ZEHNER = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()


def zahl(n):  # 272 → two hundred seventy two
    if n < 20: return EINER[n]
    if n < 100: return ZEHNER[n // 10] + (" " + EINER[n % 10] if n % 10 else "")
    if n < 1000: return EINER[n // 100] + " hundred" + (" " + zahl(n % 100) if n % 100 else "")
    for g, w in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if n >= g: return zahl(n // g) + " " + w + (" " + zahl(n % g) if n % g else "")


def laute(wort):  # Buchstabenfolge, die für ein Wort gesprochen wird (Zahlen ausgeschrieben)
    def ersatz(m):
        z = m.group(0); n = int(re.sub(r"\D", "", z.split(".")[0]) or 0)
        if re.fullmatch(r"1[1-9]\d\d|20[1-9]\d", z): return zahl(n // 100) + " " + (zahl(n % 100) if n % 100 > 9 else "oh " + zahl(n % 100) if n % 100 else "hundred")
        t = zahl(n) if n < 10**12 else ""
        return t + (" point " + " ".join(EINER[int(c)] for c in z.split(".")[1]) if "." in z else "")
    w = wort.lower().replace("’", "'"); geld = "$" in w
    w = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: " " + ersatz(m) + " ", w)
    w = w.replace("%", " percent ").replace("&", " and ").replace("+", " plus ") + (" dollars" if geld else "")
    return re.sub(r"[^A-Z']", "", w.upper()).strip("'")


class Ohr:  # erzwungene Zuordnung: jedes Wort des Drehbuchs bekommt seine Stelle im Ton
    def __init__(self):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download as hol
        o = ort.SessionOptions(); o.intra_op_num_threads = KERNE
        self.s = ort.InferenceSession(hol("Xenova/wav2vec2-base-960h", "onnx/" + os.environ.get("OHR", "model_quantized") + ".onnx"), o, providers=["CPUExecutionProvider"])
        self.v = json.load(open(hol("Xenova/wav2vec2-base-960h", "vocab.json"), encoding="utf-8"))

    def zeiten(self, y, woerter):  # y: 16 kHz mono
        x = (y - y.mean()) / (y.std() + 1e-7); L = []
        for a in range(0, max(1, len(x)), 320 * 1000):  # 20-s-Stücke mit Rand, damit auch lange Texte wenig Speicher brauchen
            v = max(0, a - 320 * 50); t = x[v:a + 320 * 1050]
            if len(t) < 800: break
            l = self.s.run(None, {self.s.get_inputs()[0].name: t[None].astype(np.float32)})[0][0]; L.append(l[(a - v) // 320:][:1000])
        l = np.concatenate(L); l = l - l.max(1, keepdims=True); l = l - np.log(np.exp(l).sum(1, keepdims=True)); T = len(l)
        ziel, wo = [], []  # Buchstaben + Wortgrenzen
        for i, w in enumerate(woerter):
            b = [self.v[c] for c in laute(w) if c in self.v]
            if not b: continue
            if ziel: ziel.append(self.v["|"]); wo.append(-1)
            ziel += b; wo += [i] * len(b)
        N = len(ziel)
        if not N or T < N: return None
        leer = l[:, self.v["<pad>"]]; em = l[:, ziel]; g = [i for i, w in enumerate(wo) if w < 0]
        if g: em[:, g] = np.maximum(em[:, g], leer[:, None] - .5)  # Wortgrenzen dürfen auch Stille sein
        S = 2 * N + 1; d = np.full(S, -1e9); z = np.zeros((T, S), np.int8); d[0] = leer[0]; d[1] = em[0, 0]
        gleich = np.array([False] + [ziel[i] == ziel[i - 1] for i in range(1, N)])
        for t in range(1, T):
            a = d; b1 = np.concatenate(([-1e9], a[:-1])); b2 = np.concatenate(([-1e9, -1e9], a[:-2])); b2[0::2] = -1e9; b2[1::2][gleich] = -1e9
            k = np.stack([a, b1, b2]); q = k.argmax(0); z[t] = q; d = k[q, np.arange(S)]; d[0::2] += leer[t]; d[1::2] += em[t]
        s = S - 1 if d[S - 1] >= d[S - 2] else S - 2; self.klar = float(d[s]) / N; von = {}; bis = {}
        for t in range(T - 1, -1, -1):
            if s % 2 and wo[s // 2] >= 0: w = wo[s // 2]; von[w] = t; bis.setdefault(w, t + 1)
            s -= int(z[t, s])
        r, ende = [], 0.  # das Modell meldet den Wortanfang im Schnitt 70 ms zu spät (gegen bekannte Zeiten gemessen)
        for i, w in enumerate(woerter):
            if i not in von: continue
            a = max(ende, von[i] * .02 - .07); ende = max(a + .04, bis[i] * .02); r.append([w, round(a, 3), round(ende - a, 3)])
        return r


def laden(datei, rate=16000):
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", datei, "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def auf16(y, sr):  # ohne Umweg über Dateien auf 16 kHz
    n = int(len(y) * 16000 / sr); k = max(1, round(sr / 16000)); g = np.convolve(y, np.ones(k) / k, "same") if k > 1 else y
    return np.interp(np.arange(n) * sr / 16000, np.arange(len(y)), g).astype(np.float32)


# ---------- Schauspiel: Melodie-Umfang, Lage in Halbtönen, Dauer, Lautstärke in dB, Betonung in Halbtönen ----------
STIL = {"normal": (1.3, 0, 1.0, 0, 3.4), "auf": (1.35, 1.1, .97, .8, 3.6), "ab": (1.25, -1.0, 1.04, -.6, 3.2), "hook": (1.4, 1.8, .97, 2.2, 4.2), "laut": (1.5, 2.8, .94, 3.4, 4.5), "froh": (1.45, 1.8, .96, 1.2, 4.0),
        "leise": (1.1, -1.8, 1.12, -5.5, 2.0), "ernst": (1.05, -1.5, 1.1, -2, 1.8), "spannung": (1.2, -1.2, 1.12, -2.5, 3.2), "schnell": (1.35, 1.0, .84, 1, 3.4), "langsam": (1.3, -.4, 1.2, 0, 3.6)}


def melodie(y, sr):  # Grundton je 5 ms, ohne Oktavsprünge: zwei Durchgänge, der zweite nur im Bereich dieser Stimme
    import parselmouth
    snd = parselmouth.Sound(np.asarray(y, np.float64), sr); f = snd.to_pitch_ac(time_step=.01, pitch_floor=60, pitch_ceiling=450).selected_array["frequency"]; f = f[f > 0]
    if len(f) < 8: return snd, None, None, 75, 400
    lo, hi = max(55, np.percentile(f, 25) * .72), min(600, np.percentile(f, 75) * 1.9); p = snd.to_pitch_ac(time_step=.005, pitch_floor=lo, pitch_ceiling=hi)
    return snd, p.xs(), p.selected_array["frequency"], lo, hi


def leben(y, sr):  # wie lebendig: Streuung der Melodie in Halbtönen + ein wenig Lautstärke-Bewegung
    _, _, f, _, _ = melodie(y, sr)
    if f is None: return 0
    st = 12 * np.log2(f[f > 0] / np.median(f[f > 0])); n = sr // 20; e = np.sqrt((y[:len(y) // n * n].reshape(-1, n) ** 2).mean(1)); e = 20 * np.log10(e[e > e.max() * .05] + 1e-6)
    return float(np.percentile(st, 92) - np.percentile(st, 8) + .15 * e.std())


def wortpegel(y, sr, a, d):
    n = sr // 50; s = y[max(0, int(a * sr)):int((a + d) * sr) + 1]; m = len(s) // n
    return 20 * np.log10(np.percentile(np.sqrt((s[:m * n].reshape(m, n) ** 2).mean(1)), 90) + 1e-6) if m else 0


def spiele(y, sr, zeiten, betont, stil, tempo):  # → neuer Ton + neue Wortzeiten
    y = np.asarray(y, np.float64); e = np.abs(y); y = y * (10 ** (-22 / 20) / (np.sqrt((y[e > e.max() * .04] ** 2).mean()) + 1e-9))  # alle Stimmen gleich laut
    from parselmouth.praat import call
    umfang, lage, dauer, db, akzent = STIL.get(stil, STIL["normal"]); snd, ts, f, lo, hi = melodie(y, sr); D = len(y) / sr; g = np.arange(0, D + .002, .002)
    if f is None: return y, zeiten
    bogen = np.zeros_like(g); laut = np.zeros_like(g); lang = np.full_like(g, dauer / tempo)
    for i, (w, a, d) in enumerate(zeiten):
        if i not in betont: continue
        m = a + d * .38; h = np.where(g < m, np.clip((g - a + .07) / (m - a + .07), 0, 1), np.clip((a + d + .05 - g) / (a + d + .05 - m), 0, 1)); h = np.sin(h * np.pi / 2) ** 2
        bogen = np.maximum(bogen, h * akzent); laut = np.maximum(laut, h * 2.6); lang[(g >= a) & (g <= a + d)] *= 1.13
    pw = [wortpegel(y, sr, a, d) for _, a, d in zeiten]  # verschluckte Wörter anheben, vor allem am Satzende
    for i, ((w, a, d), p) in enumerate(zip(zeiten, pw)):
        fehlt = max(pw) - (4 if i in betont else 5.5 if i == len(pw) - 1 else 9) - p
        if fehlt > 0: laut += min(fehlt, 11) * np.clip((g - a + .05) / .05, 0, 1) * np.clip((a + d + .1 - g) / .08, 0, 1)
    if zeiten and zeiten[-1][0].endswith("?"): a, d = zeiten[-1][1:]; bogen += np.clip((g - a) / max(.08, d), 0, 1) ** 2 * 3.5
    ok = f > 0; med = np.median(f[ok]); st = np.clip(12 * np.log2(f[ok] / med), -9, 12); h = np.where(st > 0, st * umfang, st * (1 + (umfang - 1) * .5)) + lage + np.interp(ts[ok], g, bogen)
    h = np.where(h > 7, 7 + (h - 7) * .35, h); h = st + 6 * np.tanh((h - st) / 6); neu = med * 2 ** (h / 12)  # weich begrenzt, sonst quietscht es
    man = call(snd, "To Manipulation", .005, lo, hi); pt = call("Create PitchTier", "p", 0, D); dt = call("Create DurationTier", "d", 0, D)
    for t, v in zip(ts[ok][::2], neu[::2]): call(pt, "Add point", float(t), float(np.clip(v, 55, 620)))
    lang = np.convolve(np.pad(lang, 10, "edge"), np.ones(21) / 21, "valid")
    for t, v in zip(g[::5], lang[::5]): call(dt, "Add point", float(t), float(v))
    call([man, pt], "Replace pitch tier"); call([man, dt], "Replace duration tier"); z = call(man, "Get resynthesis (overlap-add)").values[0]
    neuT = np.concatenate(([0], np.cumsum((lang[1:] + lang[:-1]) / 2 * .002))); wo = lambda t: float(np.interp(t, g, neuT))
    z = z * 10 ** ((db + np.interp(np.arange(len(z)) / sr, neuT, laut)) / 20)
    return z, [[w, round(wo(a), 3), round(wo(a + d) - wo(a), 3)] for w, a, d in zeiten]


def fertig(ziel, daten):
    with open(ziel + ".teil", "w", encoding="utf-8") as f: json.dump(daten, f)
    os.replace(ziel + ".teil", ziel)


class Phonon:
    def __init__(self):
        import ptts
        ptts.set_num_threads(KERNE); self.t = ptts.TTS(lang="en"); self.sr = self.t.sample_rate; self.takes = int(os.environ.get("TAKES", "3"))

    def sag(self, text, stimme, n): return np.asarray(self.t.synth(text, voice=stimme, temperature=.8, seed=1000 + n))


class Kokoro:  # Stimmen wie am_michael, af_heart: ein Take reicht, das Modell spricht immer gleich
    def __init__(self):
        from huggingface_hub import hf_hub_download as hol
        from kokoro_onnx import Kokoro as K
        self.hol = hol; self.K = K; self.takes = 1; self.k = {}; self.sr = 24000

    def sag(self, text, stimme, n):
        if stimme not in self.k:
            import tempfile
            R = "onnx-community/Kokoro-82M-v1.0-ONNX"; f = os.path.join(tempfile.mkdtemp(), "v.npz"); np.savez(f, **{stimme: np.fromfile(self.hol(R, f"voices/{stimme}.bin"), np.float32).reshape(-1, 1, 256)})
            self.k[stimme] = self.K(self.hol(R, "onnx/model.onnx"), f)
        y, self.sr = self.k[stimme].create(text, voice=stimme, speed=1.0, lang="en-gb" if stimme[0] == "b" else "en-us"); return np.asarray(y)


def main():
    if sys.argv[1:2] == ["--zeiten"]:
        w = sys.stdin.read().split(); fertig(sys.argv[3], Ohr().zeiten(laden(sys.argv[2]), w) or []); return
    import wave
    ohr = Ohr(); motor = {}
    for stimme, tempo, ziel, text, stil in json.load(sys.stdin):  # *Wort = betont
        m = re.match(r"([+-]?\d+)", tempo or ""); v = 1 + int(m.group(1)) / 100 if m else 1.0; art = Kokoro if re.match(r"[a-z][fm]_", stimme) else Phonon; M = motor.get(art) or motor.setdefault(art, art())
        roh = text.split(); woerter = [w.replace("*", "") for w in roh]; betont = {i for i, w in enumerate(roh) if "*" in w}; satz = " ".join(woerter); T = []
        for n in range(M.takes):
            y = M.sag(satz, stimme, n); z = ohr.zeiten(auf16(y, M.sr), woerter)
            if z: T.append((ohr.klar, leben(y, M.sr), y, z))
        if not T: raise RuntimeError("keine brauchbare Aufnahme: " + satz)
        best = max(t[0] for t in T); T = [t for t in T if t[0] > best - .35]; _, _, y, z = max(T, key=lambda t: t[1])  # deutlich genug und davon die lebendigste
        y, z = spiele(y, M.sr, z, betont, stil, v); p = (np.where(np.abs(y) > .7, np.sign(y) * (.7 + .3 * np.tanh((np.abs(y) - .7) / .3)), y) * 32767).astype("<i2")
        with wave.open(ziel + ".wav", "wb") as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(M.sr); f.writeframes(p.tobytes())
        fertig(ziel + ".json", z)


if __name__ == "__main__": main()
