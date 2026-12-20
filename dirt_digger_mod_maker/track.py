# SPDX-License-Identifier: GPL-3.0-or-later
"""The test track: how high the ground is at the nine stations. Three lanes side by side, x forward.
The work site round it is in land.py, the picture of both in scenery.py."""
import math

LANE = 40.0                                                  # the side lanes lie this far left and right of the yard
EDGE = 108.0                                                 # where the tipping platform ends
# key: (x, y, heading in degrees, name, what to look at there)
STATIONS = {
    "ONE": (-25, 0, 0, "Yard", "Flat ground for loading, tipping and hooking on"),
    "TWO": (38, 0, 0, "Bumps", "Bumps left and right, a speed bump, then a washboard"),
    "THREE": (86, 0, 0, "Slope 15 %", "Does it climb, and does the hand brake hold?"),
    "FOUR": (-28, LANE, 0, "Axle twister", "Drive slowly and watch the suspension bars"),
    "FIVE": (39, LANE, 0, "Holes and kerb", "Hard knocks. Does a spring hit its end?"),
    "SIX": (-8, -LANE, 0, "Steep ramp 25 %", "Low range helps (G). Do nose and belly stay clear?"),
    "SEVEN": (92, LANE, 0, "Side slope", "Drive along it, also loaded. Does it tip over?"),
    "EIGHT": (EDGE, -LANE, 180, "Tipping edge", "Tip over the edge with R. Page Up tips a trailer"),
    "NINE": (124, -LANE, 0, "Slalom", "Steering, and how far a trailer cuts the corner"),
}
DIGITS = dict(zip(STATIONS, "123456789"))
HOLES = [(47, -1.0, .9), (49.5, 1.1, .8), (52, -1.1, 1.0), (54, .9, .9), (56.5, -.9, .8), (58, 1.0, 1.1)]
CONES = [(138 + 11 * k, -LANE + (1.6 if k % 2 else -1.6)) for k in range(6)]


def smooth(x):
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


def ramp(x, a, b, c, d):
    """0 before a, up to 1 at b, 1 until c, down to 0 at d, with soft corners."""
    if x <= a or x >= d:
        return 0.0
    if b <= x <= c:
        return 1.0
    t = (x - a) / (b - a) if x < b else (d - x) / (d - c)
    return t - .012 * math.sin(2 * math.pi * t)


def climb(x, grade, bend, straight):
    """Height of a road that bends into a grade, runs straight and bends out again, so no bumper digs in."""
    if x <= 0:
        return 0.0
    if x < bend:
        return grade * x * x / (2 * bend)
    if x < bend + straight:
        return grade * (x - bend / 2)
    d = 2 * bend + straight - x
    return grade * (bend + straight) - (grade * d * d / (2 * bend) if d > 0 else 0.0)


def middle(x, y):
    a = abs(y)
    if x < 45:
        return 0.0
    if x < 80:
        side = 1 - smooth((a - 5) / 2)
        if side <= 0:
            return 0.0
        h = 0.0
        if x < 60:                                           # left and right in turn: twists the frame
            k = (x - 45) / 5
            n = int(k)
            if (n % 2 == 0) == (y > 0):
                h = .16 * math.sin((k - n) * math.pi) ** 2
        elif 64 < x < 66:                                    # one speed bump right across
            h = .09 * math.sin((x - 64) / 2 * math.pi) ** 2
        elif 69 < x < 79:                                    # washboard
            h = .035 * (1 - math.cos((x - 69) * 2 * math.pi / 1.25))
        return h * side
    if x < 95 or x > 163:
        return 0.0
    return 4.5 * ramp(x, 95, 125, 145, 163) * (1 - smooth((a - 9) / 9))


def left(x, v):
    """Lane with the twister, the holes and the side slope. v is measured from its middle."""
    a = abs(v)
    if -20 < x < 20:
        if a > 7:
            return 0.0
        k = (x + 20) / 10
        n = int(k)
        s = v if n % 2 == 0 else -v                          # hump under one side, then under the other
        return .26 * math.sin((k - n) * math.pi) ** 2 * smooth((s + .1) / .8) * (1 - smooth((a - 5) / 2))
    if 45 < x < 60:
        for hx, hy, r in HOLES:
            d = math.hypot(x - hx, v - hy)
            if d < r:
                return -.17 * (1 - smooth((d / r - .45) / .55))
        return 0.0
    if 64 < x < 74:                                          # up a kerb, along it, down again
        return .13 * smooth((x - 64) / .12) * smooth((74 - x) / .12) * (1 - smooth((a - 5) / .3))
    if 100 < x < 165:
        if a > 17:
            return 0.0
        k = ramp(x, 100, 114, 151, 165)
        return k * (.20 * (v + 8) if a <= 8 else 3.2 * (1 - smooth((v - 8) / 9)) if v > 8 else 0.0)
    return 0.0


def right(x, v):
    """Lane with the steep ramp, the tipping edge and the slalom."""
    a = abs(v)
    if 0 < x < 57:                                           # 25 % up, flat on top, 20 % down
        return min(climb(x, .25, 10, 4), climb(57 - x, .20, 6, 11.5)) * (1 - smooth((a - 5) / 7))
    if 60 < x < EDGE + .25:
        return 2.0 * ramp(x, 60, 78, EDGE, EDGE + .25) * (1 - smooth((a - 12) / 6))
    return 0.0


def ground(x, y):
    if y > 20:
        return left(x, y - LANE)
    if y < -20:
        return right(x, y + LANE)
    return middle(x, y)


# ---------------------------------------------------------------- what you see
def steps(*parts):
    """Grid lines: (from, to, distance) one after the other."""
    import numpy as np
    out = []
    for a, b, d in parts:
        out.append(np.arange(a, b - 1e-6, d))
    return np.concatenate(out + [[parts[-1][1]]])


def post(b):
    b.box(-.06, .06, -.06, .06, 0, 1.1, "White", 0)
    b.box(-.065, .065, -.065, .065, .8, .95, "Lens red", 0)


def cone(b):
    b.box(-.22, .22, -.22, .22, 0, .04, "Black", 0)
    for z, r, c in ((.04, .16, "Signal orange"), (.28, .12, "White"), (.46, .08, "Signal orange")):
        b.cyl((0, 0, z), (0, 0, z + (.24 if z < .2 else .18)), r, c, 12)
