# SPDX-License-Identifier: GPL-3.0-or-later
"""The work site round the test track: hills, a quarry, a haul road, a forest track with mud and a ford, a mountain road, a crusher.
One height map of 1 m, and tiles of 25 cm where ruts and stones matter. The wheels roll on exactly what is drawn.
Only maths and numpy here; scenery.py draws it."""
import math

import numpy as np

from . import track

X0, Y0, NX, NY = -260, -130, 560, 490                        # corner and size of the height map in metres
RECT = (-95, 235, -78, 78)                                   # the test track with its stations, flat round them
TILE, FINE = 10, 4                                           # fine tiles: 10 m, 4 cells per metre
# the roads: (x, y, height) to pass through, width, what it is made of
ROADS = {
    "haul": ([(-57, 60, 0), (-57, 80, 0), (-53, 112, 2.2), (-42, 148, 5.4), (-22, 176, 6.6), (8, 197, 5.4), (40, 206, 4), (62, 206, 4)], 9.0),
    "plant": ([(-90, 0, 0), (-110, 3, 0), (-130, 9, 0), (-150, 10, 0)], 9.0),
    "forest": ([(-172, 30, 0), (-178, 55, .4), (-188, 90, 2.5), (-201, 132, 5), (-188, 176, 8), (-152, 215, 10.2), (-116, 250, 10.5), (-76, 263, 13), (-36, 246, 11.5), (-4, 221, 7.5), (26, 208, 4.6), (45, 208, 4)], 5.0),
    "mountain": ([(200, 55, 0), (201, 80, 0), (210, 102, 2.2), (232, 120, 6), (243, 143, 9.5), (232, 166, 13), (208, 179, 16.3), (195, 196, 19), (203, 216, 22), (227, 226, 25), (243, 244, 28), (240, 268, 31), (220, 285, 34), (192, 296, 36.5), (164, 303, 37), (150, 304, 37)], 7.0),
}
STREAM = [(-118, 359, 18), (-126, 295, 13.5), (-116, 250, 10.3), (-84, 202, 6.4), (-42, 148, 2.2), (8, 120, -.2), (50, 108, -1.0), (70, 105, -1.2)]
LAKE = (80, 106, 46, 15, -.65)                               # middle, half length, half width, level of the water
QUARRY = (85, 213, 80, 64, 4.0)                              # middle, half sizes, floor
FORD, MUD = (-116, 250), (118.0, 176.0)                      # the ford; the mud, in metres along the forest track
CHUTE = (92.0, 206.0, 5.4)                                   # where the silo pours, and how high the chute hangs
HOPPER = (-203.5, -195.2, 4.5, 15.5)                         # x from, to, y from, to: dirt that falls in here is delivered
DOCK = (-195.6, 10.0, 2.6)                                   # the edge of the crusher's ramp, its middle, its height
BRIDGE = 7.5                                                 # half length
# more places to go to, on top of the nine stations: (x, y, heading, name, hint)
PLACES = {
    "QUARRY": (48, 206, 0, "Quarry", "Stop with the bed under the silo: it fills by itself. Then haul it to the crusher"),
    "CRUSHER": (-127, 9, 0, "Crusher", "Back up the ramp until the rubber bumper stops you, then tip with R. It counts what you deliver"),
    "FOREST": (-178, 55, 98, "Forest track", "Ruts, roots and deep mud. G and X help when the wheels spin"),
    "FORD": (-150, 217, 45, "Ford", "Through the stream, then up the bank"),
    "MOUNTAIN": (201, 62, 90, "Mountain road", "Hairpins up to the lookout, 37 m higher. Try it loaded, and the brakes on the way down"),
}
# what the ground is: grip of the tyre, and how much it holds the wheel back
GRASS, DIRT, GRAVEL, HARD, MUDDY, WATER, ROCK = range(7)
SURFACE = ((.62, .045), (.72, .022), (.72, .020), (.85, .012), (.46, .080), (.52, .060), (.74, .022))
_made = None


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def noise(x, y, size, seed=0):
    """Soft random hills between -1 and 1, the same every time."""
    u, v = np.asarray(x, "f8") / size + 1000, np.asarray(y, "f8") / size + 1000
    i, j = np.floor(u).astype("i8"), np.floor(v).astype("i8")
    a, b = smooth(u - i), smooth(v - j)

    def r(i, j):
        n = (i * 374761393 + j * 668265263 + seed * 69069) & 0x7fffffff
        n = ((n ^ (n >> 13)) * 1274126177) & 0x7fffffff
        return ((n ^ (n >> 16)) & 0xffff) / 32767.5 - 1
    return (r(i, j) * (1 - a) + r(i + 1, j) * a) * (1 - b) + (r(i, j + 1) * (1 - a) + r(i + 1, j + 1) * a) * b


def fbm(x, y, size, n=4, seed=0):
    out, k = 0, 1.0
    for q in range(n):
        out = out + noise(x, y, size / 2 ** q, seed + q * 17) * k
        k *= .5
    return out / 1.9


def curve(P, step=.5):
    """A soft line through the points: rows of x, y, z, direction x, y, metres along it."""
    P = np.array(P, "f8")
    Q = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for a, b, c, d in zip(Q, Q[1:], Q[2:], Q[3:]):
        n = max(4, int(np.linalg.norm((c - b)[:2]) / step * 1.1))
        t = np.arange(n)[:, None] / n
        out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    L = np.vstack(out + [P[-1:]])
    D = np.gradient(L[:, :2], axis=0)
    D /= np.linalg.norm(D, axis=1)[:, None]
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(L[:, :2], axis=0), axis=1))])
    return np.column_stack([L, D, along])


class Land:
    def __init__(self):
        x, y = np.arange(NX + 1) + X0, np.arange(NY + 1) + Y0
        self.X, self.Y = X, Y = np.meshgrid(x.astype("f8"), y.astype("f8"), indexing="ij")
        # hills
        edge = np.minimum(np.minimum(X - X0, X0 + NX - X), np.minimum(Y - Y0, Y0 + NY - Y))
        H = 24 * smooth((Y - 100) / 170) + 15 * smooth((X - 170) / 70) * smooth((Y - 85) / 130) + 13 * smooth(1 - edge / 55)
        H += 5.5 * fbm(X, Y, 85, 4, 3) * smooth((Y + 60) / 190 + .25) + .5 * fbm(X, Y, 14, 2, 9)
        # flat places: they cut into the hills with a slope
        a, b, c, d = RECT

        def flat(H, x0, x1, y0, y1, z, steep=.34):
            s = np.hypot(np.maximum(np.maximum(x0 - X, X - x1), 0), np.maximum(np.maximum(y0 - Y, Y - y1), 0)) * (steep + .12 * noise(X, Y, 26, 41))
            return np.clip(H, z - s, z + s)
        H = flat(H, a, b, c, d, 0)
        H = flat(H, -222, -122, -40, 48, 0)
        H = flat(H, 140, 172, 292, 316, 37, .6)
        # the quarry: a floor with steps of 7 m, as high as the hill allows
        qx, qy, rx, ry, floor = QUARRY
        ang = np.arctan2(Y - qy, X - qx)
        r = np.hypot((X - qx) / rx, (Y - qy) / ry) + .05 * noise(np.cos(ang) * 5, np.sin(ang) * 5, 1, 5) + .012 * fbm(X, Y, 9, 2, 6)
        self.r = r
        steps = sum(7 * smooth((r - k) * 55) for k in (.60, .76, .92)) + floor + .12 * fbm(X, Y, 6, 2, 8) * (r < .6)
        H = np.where(r < 1.15, np.minimum(H, np.where(r < 1.0, steps, steps + (r - 1) * 400)), H)
        lx, ly, la, lb, lz = LAKE
        self.lake = np.hypot((X - lx) / la, (Y - ly) / lb) + .10 * fbm(X, Y, 14, 2, 4)
        H = np.where(self.lake < 1.6, np.minimum(H, lz - 1.7 + 2.0 * smooth(self.lake / 1.25) + np.maximum(0, self.lake - 1.15) * 8), H)
        # the stream
        self.stream = curve(STREAM)
        ds, _, zs = self.stamp(self.stream, 24)
        self.ds = np.abs(ds)
        s = np.maximum(self.ds - 2.2, 0)
        H = np.minimum(H, zs + s * (.7 + .25 * noise(X, Y, 20, 31)))
        self.wild = H.copy()                                 # what is under the bridge
        # the roads
        self.road, self.way, self.side, self.along = {}, {}, {}, {}
        for k, (P, w) in ROADS.items():
            C = self.way[k] = curve(P)
            s, t, z = self.stamp(C, 34)
            self.side[k], self.along[k], self.road[k] = s, t, w
            b = np.maximum(np.abs(s) - w / 2 - .8, 0) * .75
            H = np.where(np.abs(s) < 30, np.clip(H, z - b, z + b), H)
        inside = (X >= a) & (X <= RECT[1]) & (Y >= c) & (Y <= d)
        H = np.where(inside, 0.0, H)
        self.H = H
        C = self.way["haul"]
        i = int(np.argmin(np.hypot(C[:, 0] - STREAM[4][0], C[:, 1] - STREAM[4][1])))
        self.bridge = C[i]                                   # x, y, z, direction, metres along
        gx, gy = np.gradient(H)
        self.slope = np.hypot(gx, gy)
        self.kind = self.kinds()
        # fine tiles where a road has ruts
        rng = np.random.default_rng(7)
        n = 46
        self.stones = np.column_stack([rng.uniform(8, 330, n), rng.uniform(-2.2, 2.2, n), rng.uniform(.35, .8, n), rng.uniform(.04, .13, n)])
        self.roots = np.sort(rng.uniform(20, 325, 26))
        self.holes = np.column_stack([rng.uniform(22, 160, 24), rng.uniform(-3.4, 3.4, 24), rng.uniform(.5, 1.1, 24), rng.uniform(.04, .10, 24)])
        self.tiles = {}
        near = (np.abs(self.side["forest"]) < 6) | (np.abs(self.side["haul"]) < 6) & (self.along["haul"] > 22)
        near |= (X > -201) & (X < -149) & (Y > -2) & (Y < 22)
        for i, j in {(int(a) // TILE, int(b) // TILE) for a, b in zip(*np.nonzero(near)) if a < NX and b < NY}:
            x0, y0 = X0 + i * TILE, Y0 + j * TILE
            if x0 + TILE > RECT[0] and x0 < RECT[1] and y0 < RECT[3] and y0 + TILE > RECT[2]:
                continue
            self.tiles[i, j] = None
        g = np.arange(TILE * FINE + 1) / FINE                # all of them at once: (tile, along x, along y)
        T = np.array(list(self.tiles), "f8")
        self.tx = X0 + T[:, 0, None, None] * TILE + np.broadcast_to(g[:, None], (len(T), len(g), len(g)))
        self.ty = Y0 + T[:, 1, None, None] * TILE + np.broadcast_to(g[None, :], (len(T), len(g), len(g)))
        self.td = self.detail(self.tx, self.ty)
        self.th = self.sample(self.H, self.tx, self.ty) + self.td
        self.tiles = {k: self.th[n] for n, k in enumerate(self.tiles)}
        self._H = self.H.tolist()
        self._T = {k: v.tolist() for k, v in self.tiles.items()}
        self._K = self.kind.tolist()
        self.things = {}                                     # {10 m cell: [(x, y, radius, top)]}: what a vehicle bumps into

    def stamp(self, C, far):
        """For every metre: how far it is from a line (left is plus), how far along it, and the height of the line there."""
        n = (NX + 1, NY + 1)
        D, S, T, Z = np.full(n, 1e9), np.full(n, 1e3), np.zeros(n), np.zeros(n)
        for x, y, z, dx, dy, t in C[::2]:
            i0, i1 = max(0, int(x - X0 - far)), min(NX + 1, int(x - X0 + far) + 1)
            j0, j1 = max(0, int(y - Y0 - far)), min(NY + 1, int(y - Y0 + far) + 1)
            if i0 >= i1 or j0 >= j1:
                continue
            w = slice(i0, i1), slice(j0, j1)
            u, v = self.X[w] - x, self.Y[w] - y
            d = u * u + v * v
            m = d < D[w]
            a = u * dx + v * dy
            s = v * dx - u * dy
            D[w] = np.where(m, d, D[w])
            r = np.sqrt(d)
            S[w] = np.where(m, np.where(np.abs(a) > 1.5, np.copysign(r, s), s), S[w])
            T[w], Z[w] = np.where(m, t + np.clip(a, -1.5, 1.5), T[w]), np.where(m, z, Z[w])
        k = C[::2]
        Z = np.where(D < 1e8, np.interp(T, k[:, 5], k[:, 2]), Z)
        return S, T, Z

    def sample(self, A, x, y):
        """Any map of 1 m, read anywhere."""
        u, v = np.clip(x - X0, 0, NX - 1e-6), np.clip(y - Y0, 0, NY - 1e-6)
        i, j = u.astype("i4"), v.astype("i4")
        a, b = u - i, v - j
        return (A[i, j] * (1 - a) + A[i + 1, j] * a) * (1 - b) + (A[i, j + 1] * (1 - a) + A[i + 1, j + 1] * a) * b

    def detail(self, x, y):
        """Ruts, stones, roots and potholes, and the ramp of the crusher: what 1 m can't show."""
        out = np.zeros(x.shape)
        for k, part in (("forest", self.forest), ("haul", self.haul)):
            s = self.sample(self.side[k], x, y)
            m = np.abs(s) < 5.4
            out[m] += part(x[m], y[m], s[m], self.sample(self.along[k], x[m], y[m]))
        ex, ey, top = DOCK
        v = np.abs(y - ey)
        ramp = np.clip((-150 - x) / 22, 0, 1)
        ramp = ramp * ramp * (3 - 2 * ramp) * .25 + ramp * .75
        deck = top * ramp * (1 - smooth((v - 6.2) / 3.4)) * np.clip((x - ex + .25) / .25, 0, 1)
        return out + deck + .17 * ((x > ex + .2) & (x < ex + .55) & (v < 4.5))

    def forest(self, x, y, s, t):
        a = np.abs(s)
        on = (1 - smooth((a - 3) / 1.6)) * smooth((t - 3) / 6)
        mud = smooth((t - MUD[0]) / 8) * smooth((MUD[1] - t) / 8)
        h = -(.05 + .17 * mud) * np.exp(-((a - 1.0) / .36) ** 2) + .05 * mud * np.exp(-((a - 1.75) / .3) ** 2)
        h = h + .05 * np.sin(t / 2.6) * np.clip(s / 2, -1, 1) + .025 * noise(x, y, 1.3, 2) + .05 * mud * noise(x, y, 2.6, 12)
        for t0 in self.roots:
            h = h + .055 * np.exp(-((t - t0 - .25 * s) / .24) ** 2)
        for t0, s0, r, k in self.stones:
            h = h + k * (1 - smooth(np.hypot(t - t0, s - s0) / r))
        return h * on

    def haul(self, x, y, s, t):
        a = np.abs(s)
        on = (1 - smooth((a - 3.8) / 1.4)) * smooth((t - 22) / 4) * (np.abs(t - self.bridge[5]) > BRIDGE + 1.5)
        h = -.025 * np.exp(-((np.abs(a - 2.1) - 1) / .4) ** 2) + .012 * noise(x, y, 1.1, 3)
        h = h + .018 * (1 - np.cos(t * 2 * math.pi / 1.3)) * smooth((t - 62) / 3) * smooth((80 - t) / 3)
        for t0, s0, r, k in self.holes:
            h = h - k * (1 - smooth(np.hypot(t - t0, s - s0) / r))
        return h * on

    def kinds(self):
        X, Y = self.X, self.Y
        K = np.full(X.shape, GRASS, "i1")
        K[self.slope > .85] = ROCK
        K[(self.r < 1.0) & (self.H < 30)] = ROCK
        K[self.r < .6] = GRAVEL
        K[(X > -222) & (X < -124) & (Y > -38) & (Y < 46)] = GRAVEL
        K[(X > 142) & (X < 170) & (Y > 294) & (Y < 314)] = GRAVEL
        for k, m in (("forest", DIRT), ("haul", GRAVEL), ("plant", GRAVEL), ("mountain", HARD)):
            K[np.abs(self.side[k]) < self.road[k] / 2] = m
        f, t = np.abs(self.side["forest"]), self.along["forest"]
        K[(f < 3.2) & (t > MUD[0]) & (t < MUD[1])] = MUDDY
        C = self.bridge
        wet = (self.ds < 2.9) & (np.hypot(X - C[0], Y - C[1]) > 9) | (self.lake < 1.0)
        K[wet] = WATER
        return K

    # ---- what the wheels ask, very often
    def height(self, x, y):
        u, v = x - X0, y - Y0
        if u < 0 or v < 0 or u >= NX or v >= NY:             # past the edge it goes on flat
            u, v = min(max(u, 0.0), NX - 1e-6), min(max(v, 0.0), NY - 1e-6)
        T = self._T.get((int(u) // TILE, int(v) // TILE))
        if T is not None:
            u, v, T = (u % TILE) * FINE, (v % TILE) * FINE, T
        else:
            T = self._H
        i, j = int(u), int(v)
        a, b = u - i, v - j
        p, q = T[i], T[i + 1]
        return (p[j] * (1 - a) + q[j] * a) * (1 - b) + (p[j + 1] * (1 - a) + q[j + 1] * a) * b

    def surface(self, x, y):
        i, j = int(x - X0 + .5), int(y - Y0 + .5)
        return SURFACE[self._K[i][j]] if 0 <= i <= NX and 0 <= j <= NY else SURFACE[0]

    # ---- things that stand in the way
    def thing(self, x, y, r, top=50.0):
        self.things.setdefault((int(x // 10), int(y // 10)), []).append((x, y, r, top))

    def wall(self, x0, y0, x1, y1, top=50.0, r=.35):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / (r * 1.6)))
        for k in range(n + 1):
            self.thing(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, r, top)

    def near(self, x, y, r=14):
        a, b, c, d = int((x - r) // 10), int((x + r) // 10), int((y - r) // 10), int((y + r) // 10)
        return [q for i in range(a, b + 1) for j in range(c, d + 1) for q in self.things.get((i, j), ())]


def land():
    """Worked out once, then kept."""
    global _made
    if _made is None:
        _made = Land()
    return _made


def in_track(x, y):
    return RECT[0] <= x <= RECT[1] and RECT[2] <= y <= RECT[3]


def ground(x, y):
    return track.ground(x, y) if in_track(x, y) else land().height(x, y)


def surface(x, y):
    """(grip, resistance) under a tyre."""
    return (.80, .014) if in_track(x, y) else land().surface(x, y)
