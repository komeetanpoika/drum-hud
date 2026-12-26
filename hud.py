"""Drum HUD: delays an app's music, finds the drum hits in it, and scrolls them at you.

Keys: 1/2/3 level   [ ] shift timing 10 ms   A auto-fit timing to your hits
      R reset score   Esc quit (music goes straight back to normal)
"""
import argparse, collections, fcntl, json, os, re, signal, statistics, subprocess, threading, time

os.environ.setdefault("SDL_VIDEODRIVER", "x11")   # XWayland: needed for always-on-top
import numpy as np
import pygame
from sepdetector import SepDetector, SR
from view import View

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, "settings.json")
SINK = "drumhud"
DELAY = 8.5          # seconds the music is held back
LEAD = 2.4           # seconds a note is visible before it is due
WINDOW = 0.10        # how far off a hit may be and still count
PADS = {36: "kick", 35: "kick", 38: "snare", 40: "snare", 37: "snare",
        42: "hat", 46: "hat", 44: "hat", 23: "hat", 51: "ride", 53: "ride", 59: "ride",
        48: "toms", 50: "toms", 45: "toms", 47: "toms", 43: "toms", 41: "toms",
        49: "crash", 57: "crash", 55: "crash"}
ALIKE = {"hat": {"hat", "ride"}, "ride": {"hat", "ride"}}     # easily confused: accept either


def pactl(*a):
    return subprocess.run(["pactl", *a], capture_output=True, text=True).stdout


Stream = collections.namedtuple("Stream", "id sink name playing")


def streams(app):
    """Everything an application is playing (or has paused)."""
    out = []
    for block in pactl("list", "sink-inputs").split("Sink Input #")[1:]:
        if f'application.name = "{app}"' in block:
            name = re.search(r'media\.name = "(.*)"', block)
            out.append(Stream(block.split()[0], re.search(r"Sink: (\d+)", block).group(1),
                              name.group(1) if name else "", "Corked: no" in block))
    return out


def now_playing(site):
    """(title, is it playing) from the browser's media controls, if they belong to this site."""
    def call(*a):
        p = subprocess.run(["busctl", "--user", "--json=short", *a], capture_output=True, text=True)
        return json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else None
    for n in call("list") or []:
        if not n["name"].startswith("org.mpris.MediaPlayer2."):
            continue
        get = lambda what: (call("get-property", n["name"], "/org/mpris/MediaPlayer2",
                                 "org.mpris.MediaPlayer2.Player", what) or {}).get("data")
        meta = get("Metadata") or {}
        if meta.get("xesam:url", {}).get("data", "").startswith(site):
            return meta.get("xesam:title", {}).get("data", ""), get("PlaybackStatus") == "Playing"
    return "", False


class TabFilter:
    """Tells the YouTube Music tab's sound apart from other browser tabs."""
    LABEL, SITE = "YouTube Music", "https://music.youtube.com"

    def __init__(self):
        self.ids, self.titles, self.started = set(), set(), {}

    def pick(self, all_streams):
        now = time.monotonic()
        title, playing = now_playing(self.SITE)
        if title:
            self.titles.add(title)
        for s in all_streams:
            if not s.playing:
                self.started.pop(s.id, None)
            else:
                self.started.setdefault(s.id, now)
            if self.LABEL in s.name or s.name in self.titles:
                self.ids.add(s.id)
        if playing and not any(s.playing and s.id in self.ids for s in all_streams):
            # Unhelpful label: it is the one that started when the media controls did.
            fresh = [s for s in all_streams if s.playing and now - self.started[s.id] < 3]
            if len(fresh) == 1:
                self.ids.add(fresh[0].id)
        return self.ids


def sinks():
    return {l.split("\t")[0]: l.split("\t")[1] for l in pactl("list", "short", "sinks").splitlines()}


class Router:
    """Sends the app through a hidden sink and plays that back DELAY seconds later."""

    def __init__(self, app, out, tab=None):
        self.tab = tab
        self.app, self.module, self.loop, self.stop = app, None, None, threading.Event()
        for l in pactl("list", "short", "modules").splitlines():     # left over from a crash
            if f"sink_name={SINK}" in l:
                pactl("unload-module", l.split("\t")[0])
        names = sinks()
        cur = [names.get(s.sink) for s in streams(app)]
        self.out = out or next((c for c in cur if c), None) or pactl("get-default-sink").strip()
        self.module = pactl("load-module", "module-null-sink", f"sink_name={SINK}", "rate=48000",
                            "sink_properties=device.description=DrumHUD").strip()
        if not self.module:
            raise SystemExit("could not create the hidden audio output")
        self.loop = subprocess.Popen(["pw-loopback", "-n", "drumhud-delay", "--delay", str(DELAY),
                                      "-C", SINK, "-i", "{ stream.capture.sink = true }", "-P", self.out])
        self.thread = threading.Thread(target=self._follow, daemon=True)
        self.thread.start()

    def _follow(self):      # browsers open a new stream now and then: keep catching them
        while not self.stop.is_set():
            names = sinks()
            found = streams(self.app)
            ours = self.tab.pick(found) if self.tab else {s.id for s in found}
            for s in found:
                if s.id in ours and names.get(s.sink) != SINK:
                    pactl("move-sink-input", s.id, SINK)
                elif s.id not in ours and s.playing and names.get(s.sink) == SINK:
                    pactl("move-sink-input", s.id, self.out)     # another tab: play it normally
            self.stop.wait(0.7)

    def close(self):
        self.stop.set()
        self.thread.join(5)
        names = sinks()
        for s in streams(self.app):
            if names.get(s.sink) == SINK:
                pactl("move-sink-input", s.id, self.out)
        if self.loop:
            self.loop.terminate()
        if self.module:
            pactl("unload-module", self.module)


class Listener(threading.Thread):
    """Reads the undelayed music and queues notes with the wall time they will be heard."""

    def __init__(self, det, log=None):
        super().__init__(daemon=True)
        self.det = det
        self.notes, self.lock, self.log, self.error = [], threading.Lock(), log, None
        self.level = 0.0
        self.p = subprocess.Popen(["parec", f"--device={SINK}.monitor", "--format=float32le", f"--rate={SR}",
                                   "--channels=2", "--latency-msec=20", "--client-name=hud-listener"],
                                  stdout=subprocess.PIPE, bufsize=0)

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.error = repr(e)

    def _run(self):
        det, total, raw = self.det, 0, b""
        starts = collections.deque(maxlen=500)      # arrival minus stream position
        while chunk := self.p.stdout.read(65536):
            now = time.monotonic()
            raw += chunk
            total += len(chunk) / 8
            starts.append(now - total / SR)
            if len(raw) < 4410 * 8:
                continue
            k = len(raw) // 8 * 8
            x = np.frombuffer(raw[:k], np.float32).reshape(-1, 2).T
            raw = raw[k:]
            self.level = float(np.abs(x).max())
            found = det.feed(x)
            t0 = min(starts)
            with self.lock:
                for t, lane, v in found:
                    due = t0 + t + DELAY
                    self.notes.append({"t": due, "lane": lane, "v": v, "state": None})
                    if self.log:
                        print(f"{due:.4f} {lane} lead {due - time.monotonic():.2f}", file=self.log, flush=True)


class Pads(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.hits = collections.deque()
        self.p = subprocess.Popen(["stdbuf", "-oL", "aseqdump", "-p", "Alesis Nitro"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    def run(self):
        for l in self.p.stdout:
            m = re.search(r"Note on\s+\d+, note (\d+), velocity (\d+)", l)
            if m and int(m[2]) > 0 and int(m[1]) in PADS:
                self.hits.append((time.monotonic(), PADS[int(m[1])]))


class Game:
    def __init__(self):
        self.level, self.offset = 2, 0.0
        try:
            c = json.load(open(CONF)); self.level, self.offset = c["level"], c["offset"]
        except (OSError, ValueError, KeyError):
            pass
        self.reset()
        self.flash = {}
        self.lasthat = 0

    def reset(self):
        self.good = self.total = self.streak = self.best = 0
        self.errs = collections.deque(maxlen=40)
        self.word = ("", 0, (255, 255, 255))

    def save(self):
        json.dump({"level": self.level, "offset": round(self.offset, 3)}, open(CONF, "w"))

    def wanted(self, n):
        """Level 1: kick, snare, crash. Level 2: plus toms and thinned hi-hat/ride. Level 3: everything."""
        if n["lane"] in ("kick", "snare", "crash") or self.level == 3:
            return True
        if self.level == 1:
            return False
        if n["lane"] == "toms":
            return True
        if n["t"] - self.lasthat < 0.24:
            return False
        self.lasthat = n["t"]
        return True

    def hit(self, t, lane, notes):
        self.flash[lane] = t
        c = [n for n in notes if n["lane"] in ALIKE.get(lane, {lane}) and n["state"] is None and abs(n["t"] + self.offset - t) < WINDOW * 1.8]
        if not c:
            return
        n = min(c, key=lambda n: abs(n["t"] + self.offset - t))
        err = t - n["t"] - self.offset
        self.errs.append(err + self.offset)
        if abs(err) > WINDOW:
            return
        n["state"] = "hit"
        self.good += 1; self.total += 1; self.streak += 1; self.best = max(self.best, self.streak)
        if abs(err) < 0.04: self.word = ("PERFECT", t, (120, 255, 160))
        else: self.word = ("EARLY" if err < 0 else "LATE", t, (255, 190, 90))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--app", default="Firefox", help="application name of the music player")
    a.add_argument("--all-tabs", action="store_true", help="follow all browser sound, not just YouTube Music")
    a.add_argument("--out", help="output sink (default: where the app plays now)")
    a.add_argument("--log"); a.add_argument("--shot"); a.add_argument("--seconds", type=float)
    o = a.parse_args()
    lock = open(os.path.join(HERE, ".lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("Drum HUD is already running")
    def bye(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGHUP, bye)
    pygame.display.init(); pygame.font.init()
    win = pygame.Window("Drum HUD", (680, 820), resizable=True, always_on_top=True)
    surf = win.get_surface()
    fonts = (pygame.font.Font(None, 48), pygame.font.Font(None, 21))
    view = View(LEAD)
    g, clock, live, shot = Game(), pygame.time.Clock(), [], False
    router = ear = pads = None
    surf.fill((14, 15, 22))
    surf.blit(fonts[0].render("loading drum models...", True, (225, 228, 240)), (120, 340)); win.flip()
    det = SepDetector()         # before touching the audio, so the music keeps playing meanwhile
    try:
        router = Router(o.app, o.out, TabFilter() if o.app == "Firefox" and not o.all_tabs else None)
        ear = Listener(det, open(o.log, "w") if o.log else None); ear.start()
        pads = Pads(); pads.start()
        started = time.monotonic()
        while True:
            now = time.monotonic()
            for e in pygame.event.get():
                if e.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                    return
                if e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_ESCAPE: return
                    elif e.key in (pygame.K_1, pygame.K_2, pygame.K_3): g.level = e.key - pygame.K_0
                    elif e.key == pygame.K_r: g.reset()
                    elif e.key == pygame.K_a and len(g.errs) >= 8: g.offset = statistics.median(g.errs)
                    elif e.unicode == "[": g.offset -= 0.01
                    elif e.unicode == "]": g.offset += 0.01
                    g.save()
            with ear.lock:
                new, ear.notes = ear.notes, []
            live += [n for n in sorted(new, key=lambda n: n["t"]) if g.wanted(n)]
            while pads.hits:
                g.hit(*pads.hits.popleft(), live)
            for n in live:
                if n["state"] is None and now > n["t"] + g.offset + WINDOW:
                    n["state"] = "miss"; g.total += 1; g.streak = 0
            live = [n for n in live if n["t"] > now - 1]
            surf = win.get_surface()
            view.draw(surf, g, live, now, started, ear.level, DELAY)
            if ear.error:
                surf.blit(fonts[1].render(ear.error[:60], True, (255, 90, 90)), (10, 32))
            win.flip()
            if o.shot and not shot and now - started > 9:
                pygame.image.save(surf, o.shot); shot = True
            if o.seconds and now - started > o.seconds:
                return
            clock.tick(60)
    except KeyboardInterrupt:
        pass
    finally:
        if router: router.close()
        for p in (ear, pads):
            if p: p.p.terminate()


if __name__ == "__main__":
    main()
