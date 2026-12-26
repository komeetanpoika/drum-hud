"""Drum hits via source separation: song -> drums (HTDemucs) -> six drum stems (MDX23C DrumSep)."""
import gzip, os, pickle, types
import numpy as np
import torch
import yaml
from mdx23c import TFC_TDF_net

SR = 44100
WIN = 512 * 511          # 5.93 s: the frame count must be a multiple of 32
STEP = 44100             # analyse once a second
MARGIN = int(0.7 * SR)   # newest audio is left for the next pass, where it has context
HOP = 441
LANES = ("kick", "snare", "toms", "hat", "ride", "crash")
#             kick  snare toms  hat   ride  crash
GAP = np.array([.10, .10, .09, .09, .12, .50])
LATENCY = (WIN - MARGIN) / SR + 0.3
KICK, SNARE, TOMS, HAT, RIDE, CRASH = range(6)
HERE = os.path.dirname(os.path.abspath(__file__))


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor("tag:yaml.org,2002:python/tuple", lambda l, n: tuple(l.construct_sequence(n)))


def _ns(d):
    return types.SimpleNamespace(**{k: _ns(v) if isinstance(v, dict) else v for k, v in d.items()})


class SepDetector:
    def __init__(self):
        from demucs.pretrained import get_model
        with open(os.path.join(HERE, "models/drumsep.yaml")) as f:
            cfg = _ns(yaml.load(f, _Loader))
        sd = torch.load(os.path.join(HERE, "models/drumsep.ckpt"), map_location="cpu", weights_only=True)
        self.split = TFC_TDF_net(cfg)
        self.split.load_state_dict(sd.get("state_dict", sd))
        self.split = self.split.cuda().eval()
        self.dem = get_model("f7e0c4bc")             # the drums specialist of htdemucs_ft
        self.dem = getattr(self.dem, "models", [self.dem])[0].cuda().eval()
        self.idx = self.dem.sources.index("drums")
        self.buf = np.zeros((2, WIN), np.float32)
        self.total = 0           # samples fed
        self.pending = 0
        self.ref = np.zeros(6)
        self.last = np.full(6, -9.0)
        self.mix = 0.0
        self.passes, self.n, self.done = [], 0, 0
        self.model, self.cut = None, np.full(6, .5)
        path = os.path.join(HERE, "models/judge.pkl.gz")
        if os.path.exists(path):
            with gzip.open(path, "rb") as f:        # made locally: see judge.py
                self.model, self.cut = pickle.load(f)
        self.separate(self.buf + 1e-4)               # warm up

    @torch.inference_mode()
    def separate(self, x):
        x = torch.from_numpy(x)[None].cuda()
        mean, std = x.mean(), x.std() + 1e-5
        with torch.autocast("cuda", torch.float16):
            drums = self.dem((x - mean) / std)[:, self.idx].float() * std
            stems = self.split(drums)
        return stems[0].float().mean(1).cpu().numpy()

    def _pass(self):
        """One separation of the current window; every other pass sees left/right swapped and inverted."""
        self.n += 1
        if self.n % 2:
            return self.separate(self.buf)
        return -self.separate(-self.buf[::-1].copy())

    def feed(self, x):
        """x: float32 (2, n). Returns [(time_s, lane, strength)], time counted from the first sample.

        Hits come out up to LATENCY seconds after they went in: each moment waits until
        PASSES overlapping windows have covered it.
        """
        out = []
        for i in range(0, x.shape[1], STEP // 4):
            c = x[:, i:i + STEP // 4]
            self.buf = np.concatenate([self.buf[:, c.shape[1]:], c], 1)
            self.total += c.shape[1]
            self.pending += c.shape[1]
            if self.pending >= STEP:
                out += self._analyse(self.pending)
                self.pending = 0
        return out

    def _envelope(self, s):
        """Stems (6, samples) -> loudness rise per 10 ms frame."""
        n = s.shape[1] // HOP - 1
        fr = np.lib.stride_tricks.sliding_window_view(s, 2 * HOP, axis=1)[:, ::HOP][:, :n]
        e = np.sqrt((fr ** 2).mean(2))
        e[3:] = np.sqrt((np.diff(fr[3:], axis=2) ** 2).mean(2))     # cymbals: brighten first
        fl = np.zeros_like(e)
        fl[:, 2:] = np.maximum(e[:, 2:] - e[:, :-2], 0)
        fl[5] = 0
        fl[5, 2:-4] = np.maximum(e[5, 6:] - e[5, :-6], 0)           # crashes swell: use 60 ms
        return fl

    def _analyse(self, fresh):
        f0 = round((self.total - WIN) / HOP)                        # absolute frame of the window start
        quiet = np.abs(self.buf).max() < 1e-3
        fl = np.zeros((6, WIN // HOP - 1), np.float32) if quiet else self._envelope(self._pass())
        self.mix = max(self.mix * 0.93, float(np.sqrt((self.buf ** 2).mean())))
        first = int((WIN - self.total) / HOP) + 5                   # the jump from silence at the start
        if first > 0:
            fl[:, :min(first, fl.shape[1])] = 0
        m = MARGIN // HOP
        self.passes.append((f0 + m, fl[:, m:-m]))
        # Frames that will get no further pass are ready.
        ready = f0 + m + round(fresh / HOP)
        need = self.done - 150
        out = self._pick(ready, need) if ready > self.done else []
        self.done = max(self.done, ready)
        self.passes = [p for p in self.passes if p[0] + p[1].shape[1] > self.done - 160]
        return out

    def _pick(self, ready, lo):
        hi = max(a + p.shape[1] for a, p in self.passes)
        P = np.full((len(self.passes), 6, hi - lo), np.nan, np.float32)
        for q, (a, p) in enumerate(self.passes):
            i, j = max(a, lo), a + p.shape[1]
            if j > i:
                P[q, :, i - lo:j - lo] = p[:, i - a:]
        seen = np.isfinite(P[:, 0]).sum(0)
        avg = np.nansum(P, 0) / np.maximum(seen, 1)
        # Loudest hits around here, past and future, with a slow memory across quiet gaps.
        self.ref = np.maximum(self.ref * 0.93, avg.max(1))
        cand, X = [], []
        for k in range(6):
            r = avg[k]
            for f in range(self.done, ready):
                j = f - lo
                if j < 4 or j + 5 > len(r) or seen[j] == 0:
                    continue
                if r[j] < max(0.06 * self.ref[k], 0.004 * self.ref.max(), 1e-6) or r[j] < r[j - 3:j + 4].max():
                    continue
                cand.append((f, k))
                X.append(self._features(avg, P, seen, k, j))
        if not cand:
            return []
        self.seen_candidates(cand, X)
        if self.model is None:
            return []
        p = self.model.predict_proba(np.array(X))[:, 1]
        return self._choose([(f, k, q) for (f, k), q in zip(cand, p)])

    def seen_candidates(self, cand, X):
        """Hook for training."""

    def _features(self, avg, P, seen, k, j):
        """What a listener would weigh up: loudness here, in the other stems, agreement, and rhythm."""
        r, v, ref = avg[k], avg[k, j], np.maximum(self.ref, 1e-9)
        a, b = max(0, j - 150), min(len(r), j + 151)
        near = r[a:b]
        pk = near[1:-1][(near[1:-1] >= near[:-2]) & (near[1:-1] > near[2:]) & (near[1:-1] > .15 * near.max())]
        here = avg[:, j - 3:j + 4].max(1)
        each = P[:, k, j - 2:j + 3]
        each = np.nan_to_num(each[np.isfinite(each[:, 2])]).max(1)
        reg = 0.0                                   # is there a similar hit one step before and after?
        for lag in range(12, 101):
            if j - lag - 2 >= 0 and j + lag + 3 <= len(r):
                reg = max(reg, min(r[j - lag - 2:j - lag + 3].max(), r[j + lag - 2:j + lag + 3].max()))
        return [k, v / ref[k], v / ref.max(), v / (self.mix + 1e-9), v / (near.max() + 1e-9),
                v / (np.median(pk) + 1e-9) if len(pk) else 1, len(pk), reg / (v + 1e-9),
                each.min() / (v + 1e-9), each.std() / (v + 1e-9), seen[j],
                *(here / ref), *(here / (v + 1e-9)), *(ref / ref.max()), ref[k] / (self.mix + 1e-9)]

    def _choose(self, scored):
        """[(frame, stem, probability)] -> notes, strongest first so near-duplicates lose."""
        out, kept = [], []
        for f, k, q in sorted(scored, key=lambda c: -c[2]):
            t = f * HOP / SR
            if q < self.cut[k] or abs(t - self.last[k]) < GAP[k]:
                continue
            if any(k2 == k and abs(t2 - t) < GAP[k] for t2, k2 in kept):
                continue
            if k in (HAT, RIDE) and any(k2 in (HAT, RIDE) and abs(t2 - t) < .05 for t2, k2 in kept):
                continue
            kept.append((t, k))
            out.append((t + (0.02 if k == 5 else 0), LANES[k], float(q)))
        for t, k in kept:
            self.last[k] = max(self.last[k], t)
        return sorted(out)
