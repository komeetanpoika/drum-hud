"""Score the detector on made-up tracks: the NitroRock kit under distorted guitar.

Run: .venv/bin/python test_sep.py   (needs ffmpeg and the kit from make_kit.py)"""
import os, subprocess, time
import numpy as np
from sepdetector import SepDetector, SR, LANES
import scipy.signal as ss

KIT = os.path.expanduser("~/.hydrogen/data/drumkits/NitroRock/")


def load(name):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", KIT + name + ".wav", "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32)


def track(bpm, bars, backing, seed=1):
    rng = np.random.default_rng(seed)
    names = {"kick": "Kick-Hard", "snare": "Snare-Hard", "hat": "HatClosed-Hard", "crash": "Crash-Hard", "ride": "Ride-Hard",
             "t1": "Tom1-Hard", "t2": "Tom2-Hard", "t3": "TomFloor-Hard"}
    s = {k: load(v) for k, v in names.items()}
    st = 60 / bpm / 4; n = int((bars * 16 * st + 7) * SR); x = np.zeros(n, np.float32); ev = []
    def hit(k, i, b, g):
        t = 1 + (b * 16 + i) * st + rng.normal(0, .004); a = int(t * SR); y = s[k][:n - a]
        x[a:a + len(y)] += g * rng.uniform(.75, 1) * y; ev.append((t, "toms" if k[0] == "t" else k))
    for b in range(bars):
        fill = b % 4 == 3; cym = "ride" if b % 8 >= 4 else "hat"
        for i in range(0, 16, 2):
            if fill and i >= 8: break
            if i == 0 and b % 4 == 0: hit("crash", i, b, .7)
            else: hit(cym, i, b, .5)
        for i in (0, 8) + ((10,) if b % 2 == 0 else ()): hit("kick", i, b, .9)
        hit("snare", 4, b, .8)
        if fill:
            for i, k in zip(range(8, 16), ("t1", "t1", "t1", "t2", "t2", "t2", "t3", "t3")): hit(k, i, b, .8)
        else: hit("snare", 12, b, .8)
    T = np.arange(n) / SR; g = np.zeros(n)
    for b in range(bars):
        a, z = int((1 + b * 16 * st) * SR), int((1 + (b + 1) * 16 * st) * SR); tt = T[a:z]; r = (82.4, 98, 110, 73.4)[b % 4]
        for m in (1, 1.5, 2, 3): g[a:z] += np.sin(2 * np.pi * r * m * tt)
        g[a:z] = np.tanh(3 * g[a:z]) * np.minimum((tt - tt[0]) / .01, 1) * np.exp(-(tt - tt[0]) * .4)
        g[a:z] += .8 * np.sin(2 * np.pi * r / 2 * tt)
    x = x + backing * .25 * g.astype(np.float32)
    return x / np.abs(x).max() * .8, ev


def report(name, ev, got):
    print("  " + name)
    for k in LANES:
        a = [t for t, l in ev if l == k]; b = sorted(t for t, l, _ in got if l == k); used = set(); er = []
        for t in a:
            c = [(abs(u - t), i) for i, u in enumerate(b) if i not in used and abs(u - t) < .05]
            if c: i = min(c)[1]; used.add(i); er.append(b[i] - t)
        print(f"    {k:6} true {len(a):3} found {len(b):3} correct {len(er):3} offset {1000*np.median(er) if er else 0:+.0f} ms")


if __name__ == "__main__":
    for bpm, back in ((100, 0), (100, 1), (130, 1)):
        x, ev = track(bpm, 16, back)
        print(f"bpm {bpm} backing {back}")
        d = SepDetector(); got = []; ts = []; st = np.stack([x, x])
        for i in range(0, st.shape[1], 4410):
            t = time.time(); got += d.feed(st[:, i:i + 4410]); ts.append(time.time() - t)
        report(f"  (slowest pass {max(ts)*1000:.0f} ms)", ev, got)
