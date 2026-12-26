"""Drawing for the drum HUD: a tilted track, and a row of ring targets with the hit-line through their centres."""
import math
import pygame
from pygame import gfxdraw

ORDER = ("hat", "snare", "crash", "toms", "ride")        # left to right
NAMES = {"hat": "HI-HAT", "snare": "SNARE", "crash": "CRASH", "toms": "TOMS", "ride": "RIDE", "kick": "KICK"}
COLOR = {"hat": (255, 209, 64), "snare": (255, 92, 92), "crash": (92, 200, 255),
         "toms": (110, 225, 120), "ride": (255, 150, 60), "kick": (178, 120, 255)}
BG_TOP, BG_BOTTOM = (8, 9, 16), (24, 24, 40)
SS = 4               # sprites are drawn this much larger, then smoothed down
RAISE = 0.20        # how far up the track the hit-line sits (0 = bottom)
FLAT = 0.52          # how squashed a circle looks on the tilted track


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def font(size, bold=True):
    return pygame.font.Font(pygame.font.match_font("notosans,cantarell,dejavusans", bold=bold), size)


class View:
    def __init__(self, lead):
        self.lead, self.size, self.cache = lead, None, {}

    def layout(self, W, H):
        if self.size == (W, H):
            return
        self.size, self.cache = (W, H), {}
        self.cx, self.top = W / 2, 44
        rx = min(W * 0.085, H * 0.08)
        self.rx, self.ry = rx, rx * FLAT
        low = H - 120 - self.ry * 1.6             # where the hit-line would sit at the very bottom
        strip = H - 62 - RAISE * (low - self.top) # the KICK pad
        self.yk = strip - 58 - self.ry * 1.6      # the hit-line: every note is due here, at scale 1
        self.vy = -0.75 * H                       # vanishing point, far above the window
        st = (self.top - self.vy) / (self.yk - self.vy)
        self.f = self.lead * st / (1 - st)        # so a note takes `lead` seconds from top to line
        self.ring, self.world = {}, {}
        for i, k in enumerate(ORDER):
            self.world[k] = (i - 2) * rx * 2.16
            self.ring[k] = (self.cx + self.world[k], self.yk)
        s = (strip - self.vy) / (self.yk - self.vy)
        self.strip = strip, self.f / s - self.f
        self.half = rx * 2.16 * 2 + rx * 1.2      # half width of the track at the hit-line
        self.small, self.mid, self.big = font(12), font(15), font(40)
        self.back = self._background(W, H)

    def at(self, wx, tau):
        """Track position (sideways offset, seconds from the hit-line) -> screen x, y, scale."""
        s = self.f / max(self.f + tau, 0.05)
        return self.cx + wx * s, self.vy + (self.yk - self.vy) * s, s

    def _background(self, W, H):
        b = pygame.Surface((W, H))
        for y in range(H):
            pygame.draw.line(b, mix(BG_TOP, BG_BOTTOM, y / H), (0, y), (W, y))
        s0 = (self.top - self.vy) / (self.yk - self.vy); s1 = (H - self.vy) / (self.yk - self.vy)
        edge = [(self.cx - self.half * s0, self.top), (self.cx + self.half * s0, self.top),
                (self.cx + self.half * s1, H), (self.cx - self.half * s1, H)]
        track = pygame.Surface((W, H), pygame.SRCALPHA)
        pygame.draw.polygon(track, (255, 255, 255, 9), edge)
        b.blit(track, (0, 0))
        for a, z in ((edge[0], edge[3]), (edge[1], edge[2])):
            pygame.draw.aaline(b, (92, 96, 130), a, z)
        for k in ORDER:                            # faint guide from the horizon into each ring
            wx = self.world[k]
            pygame.draw.aaline(b, mix(BG_BOTTOM, COLOR[k], 0.28), (self.cx + wx * s0, self.top),
                               (self.ring[k][0], self.ring[k][1] - self.ry))
        return b

    def _sprite(self, kind, w, dim):
        """A small cymbal or drum, w pixels wide."""
        w = max(8, int(w) // 2 * 2)
        key = (kind, w, dim)
        if key in self.cache:
            return self.cache[key]
        c = COLOR[kind] if not dim else (84, 86, 100)
        W, h = w * SS, int(w * FLAT) * SS
        depth = 0 if kind in ("hat", "crash", "ride") else int(w * 0.12) * SS
        pad = 6 * SS
        s = pygame.Surface((W + 2 * pad, h + depth + 2 * pad), pygame.SRCALPHA)
        face = pygame.Rect(pad, pad, W, h)
        if not dim:
            for i in range(5):
                g = face.inflate(pad * 2 * (5 - i) / 5, pad * 2 * (5 - i) / 5); g.height += depth
                pygame.draw.ellipse(s, (*c, 10 + 9 * i), g)
        if depth:                                  # drum: shell below, pale head on top
            low = face.move(0, depth)
            pygame.draw.ellipse(s, mix(c, (0, 0, 0), .55), low)
            pygame.draw.rect(s, mix(c, (0, 0, 0), .55), (pad, face.centery, W, depth))
            for i in range(1, 6):                  # lugs
                x = pad + W * i / 6; dy = h / 2 * math.sqrt(1 - (2 * i / 6 - 1) ** 2)
                pygame.draw.line(s, mix(c, (0, 0, 0), .2), (x, face.centery + dy), (x, face.centery + dy + depth), SS * 2)
            pygame.draw.ellipse(s, c, face)
            pygame.draw.ellipse(s, mix(c, (255, 255, 255), .72 if not dim else .15), face.inflate(-W * .13, -h * .15))
            if kind == "snare":
                pygame.draw.ellipse(s, mix(c, (255, 255, 255), .45 if not dim else .1), face.inflate(-W * .55, -h * .55), SS)
        else:                                      # cymbal: grooves and a raised bell
            pygame.draw.ellipse(s, mix(c, (0, 0, 0), .35), face.move(0, SS * 2))
            pygame.draw.ellipse(s, c, face)
            for i in range(1, 4):
                pygame.draw.ellipse(s, mix(c, (0, 0, 0), .22), face.inflate(-W * .2 * i, -h * .2 * i), max(1, SS // 2))
            bell = face.inflate(-W * .72, -h * .68).move(0, -h * .05)
            pygame.draw.ellipse(s, mix(c, (0, 0, 0), .3), bell.move(0, SS * 2))
            pygame.draw.ellipse(s, mix(c, (255, 255, 255), .55), bell)
        out = pygame.transform.smoothscale(s, (s.get_width() // SS, s.get_height() // SS)).convert_alpha()
        self.cache[key] = (out, (pad + W / 2) / SS, (pad + (h + depth) / 2) / SS)
        return self.cache[key]

    def _ring(self, kind, lit):
        key = ("ring", kind, lit)
        if key not in self.cache:
            c = COLOR[kind]; w, h = int(self.rx * 2) * SS, int(self.ry * 2) * SS; pad = 8 * SS
            s = pygame.Surface((w + 2 * pad, h + 2 * pad), pygame.SRCALPHA)
            r = pygame.Rect(pad, pad, w, h)
            if lit:
                for i in range(6):
                    pygame.draw.ellipse(s, (*c, 12 + 10 * i), r.inflate(pad * 2 * (6 - i) / 6, pad * 2 * (6 - i) / 6))
                pygame.draw.ellipse(s, (*c, 150), r)
            pygame.draw.ellipse(s, mix(c, (0, 0, 0), .6), r.inflate(3 * SS, 3 * SS), 7 * SS)
            pygame.draw.ellipse(s, mix(c, (255, 255, 255), .5 if lit else 0), r, 4 * SS)
            self.cache[key] = pygame.transform.smoothscale(s, (s.get_width() // SS, s.get_height() // SS)).convert_alpha()
        return self.cache[key]

    def _bar(self, s, tau, c, thick, alpha=255):
        x0, y0, a = self.at(-self.half * .96, tau); x1, _, _ = self.at(self.half * .96, tau)
        h = thick * a
        for grow, al in ((3.0, alpha // 7), (1.9, alpha // 4), (1, alpha)):
            hh = h * grow
            p = pygame.Surface((int(x1 - x0) + 4, int(hh) + 3), pygame.SRCALPHA)
            pygame.draw.rect(p, (*c, al), (1, 1, x1 - x0, hh), border_radius=max(1, int(hh / 2)))
            s.blit(p, (x0 - 1, y0 - hh / 2))

    def _hit_line(self, s, since):
        """The moment to hit: a white line through the middle of every ring."""
        y, x0, x1 = self.yk, self.cx - self.half, self.cx + self.half
        kick = since("kick") < 0.12
        for h, a in ((26, 16), (14, 34)):
            p = pygame.Surface((int(x1 - x0), h), pygame.SRCALPHA)
            p.fill((*(COLOR["kick"] if kick else (255, 255, 255)), a * (3 if kick else 1)))
            s.blit(p, (x0, y - h / 2))
        pygame.draw.rect(s, (255, 255, 255), (x0, y - 2, x1 - x0, 4), border_radius=2)
        for side, x in ((-1, x0), (1, x1)):                   # arrowheads at both ends
            pygame.draw.polygon(s, (255, 255, 255), [(x, y), (x + side * 11, y - 8), (x + side * 11, y + 8)])

    def text(self, s, f, t, c, center=None, left=None, right=None):
        i = f.render(t, True, c); r = i.get_rect()
        if center: r.center = center
        if left: r.midleft = left
        if right: r.midright = right
        s.blit(i, r)

    def draw(self, s, g, notes, now, started, level, delay):
        W, H = s.get_size()
        self.layout(W, H)
        s.blit(self.back, (0, 0))
        since = lambda k: now - g.flash.get(k, -9)
        shown = []
        for n in notes:
            if n["state"] == "hit":
                continue
            k, dt = n["lane"], n["t"] + g.offset - now
            tau = dt
            if tau > self.lead or dt < -0.3:
                continue
            shown.append((tau, k, n, dt))
        shown.sort(key=lambda v: (v[1] != "kick", -v[0]))       # kick bars underneath, then far to near
        for tau, k, n, dt in shown:
            if k == "kick":
                fade = min(1, (self.lead - tau) / .35) * (1 if dt > 0 else max(0, 1 + dt / .3))
                self._bar(s, tau, COLOR[k] if n["state"] is None else (84, 86, 100), 9, int(235 * fade))
        self._hit_line(s, since)
        lit = since("kick") < 0.12
        self._bar(s, self.strip[1], mix(COLOR["kick"], (255, 255, 255), .6 if lit else 0), 24 if lit else 18, 255 if lit else 80)
        self.text(s, self.small, "KICK", (255, 255, 255) if not lit else (30, 16, 50), center=(self.cx, self.strip[0]))
        for k in ORDER:
            x, y = self.ring[k]; i = self._ring(k, since(k) < 0.12)
            s.blit(i, i.get_rect(center=(x, y)))
            self.text(s, self.small, NAMES[k], mix(COLOR[k], (255, 255, 255), .35), center=(x, y + self.ry + 17))
        for tau, k, n, dt in shown:
            if k == "kick":
                continue
            x, y, a = self.at(self.world[k], tau)
            img, ax, ay = self._sprite(k, self.rx * 1.86 * a, n["state"] is not None)
            fade = min(1, (self.lead - tau) / .35) * (1 if dt > 0 else max(0, 1 + dt / .3))
            img.set_alpha(int(255 * fade))
            s.blit(img, (x - ax, y - ay))
        for k in ORDER:                                         # centre line stays visible over a note in its ring
            x, y = self.ring[k]
            pygame.draw.line(s, (255, 255, 255), (x - self.rx, y), (x + self.rx, y), 2)
        for k in ORDER:                                         # ripple on each of your hits
            q = since(k) / 0.35
            if q < 1:
                x, y = self.ring[k]
                for j in range(2):
                    r = 1 + .45 * q
                    gfxdraw.aaellipse(s, int(x), int(y), int(self.rx * r) + j, int(self.ry * r) + j, (*COLOR[k], int(255 * (1 - q))))
        pct = f"{100 * g.good // g.total}%" if g.total else "--"
        self.text(s, self.mid, f"{pct}    streak {g.streak}    best {g.best}", (228, 231, 243), left=(14, 21))
        self.text(s, self.mid, f"level {g.level}", (150, 155, 180), right=(W - 14, 21))
        self.text(s, self.small, f"1-3 level    [ ] timing {g.offset * 1000:+.0f} ms    A auto    R reset    Esc quit",
                  (120, 125, 150), center=(self.cx, H - 17))
        mid = (self.cx, H * .36)
        if now - started < delay + .5:
            self.text(s, self.big, f"music in {max(0, delay - now + started):.0f}", (228, 231, 243), center=mid)
        elif level < 1e-4 and not any(n["t"] > now for n in notes):
            self.text(s, self.big, "play some music", (150, 155, 180), center=mid)
        elif g.word[0] and now - g.word[1] < .45:
            self.text(s, self.big, g.word[0], g.word[2], center=(self.cx, (self.strip[0] + H) / 2))
