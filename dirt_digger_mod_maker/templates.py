# SPDX-License-Identifier: GPL-3.0-or-later
"""Finished starting vehicles: drawn, rigged and ready to export. Everything is ordinary Blender geometry to change as you like.
Drawn with the front along +X, left +Y, wheels standing on z = 0."""
import math

import bpy
from mathutils import Matrix, Vector

from . import rig, rules
from .shapes import Builder

ITEMS = [
    ("TIPPER", "Tipper truck", "Cab-over truck with a tipping bed and a tailgate"),
    ("FLATBED", "Flatbed truck", "Cab-over truck with a flat deck"),
    ("TRAILER", "Tipper trailer", "Drawbar trailer with a tipping bed and a tailgate"),
    ("FLATTRAILER", "Flatbed trailer", "Low drawbar trailer with a flat deck"),
    ("TRACTOR", "Farm tractor", "Tractor with big rear wheels and a rear lift"),
    ("EXCAVATOR", "Tracked excavator", "Slewing top with cab, boom, stick, quick coupler and dozer blade"),
    ("CTL", "Compact track loader", "Tracks, lift arms and a quick-attach plate"),
    ("BUCKET", "Digging bucket", "An attachment for the excavator or the track loader"),
    ("SEMI", "Semi tractor", "Six wheels, twin tyres and a fifth wheel"),
    ("FLATSEMI", "Flatbed semi trailer", "Kingpin, landing legs and tie-down rings"),
    ("TIPSEMI", "Tipping semi trailer", "Kingpin, landing legs and a tipping body"),
    ("DUMPER", "Tracked dumper", "Moving tracks, a tipping bed and an upper body that turns all the way round"),
]
NAMES = {"TIPPER": "My Tipper", "FLATBED": "My Flatbed", "TRAILER": "My Tipper Trailer", "FLATTRAILER": "My Flatbed Trailer", "TRACTOR": "My Tractor",
         "EXCAVATOR": "My Excavator", "CTL": "My Track Loader", "BUCKET": "My Digging Bucket", "SEMI": "My Semi Tractor", "FLATSEMI": "My Flatbed Semi", "TIPSEMI": "My Tipper Semi", "DUMPER": "My Tracked Dumper"}
TEXTS = {"TIPPER": "A cab-over truck with a tipping bed. The tailgate opens by itself when the bed goes up.", "FLATBED": "A cab-over truck with a flat deck.",
         "TRAILER": "A drawbar trailer with a tipping bed. Hook it on a tow pin.", "FLATTRAILER": "A low drawbar trailer with a flat deck.", "TRACTOR": "A farm tractor with a rear lift and a tow pin.",
         "EXCAVATOR": "A tracked excavator with a slewing top, a quick coupler and a dozer blade.", "CTL": "A compact track loader with a quick-attach plate.",
         "BUCKET": "A digging bucket. It goes on the machine it says, switched on with that machine's mod.", "SEMI": "A semi tractor with a fifth wheel.",
         "FLATSEMI": "A flatbed semi trailer with landing legs and tie-down rings.", "TIPSEMI": "A tipping semi trailer with landing legs.",
         "DUMPER": "A tracked dumper. Its cab and tipping bed turn all the way round on the tracks."}


def make(scene, kind, paint="Petrol", second="Silver", front_axles=1, rear_axles=2, bed_length=5.2, bed_height=1.0, tool_for="CTL"):
    """Builds a template into an empty scene. Returns the frame."""
    from . import starters
    s = scene.ddm
    s.active = True
    c = (paint, rules.COLOUR[paint]), (second, rules.COLOUR[second])
    s.kind = starters.KINDS.get(kind) or ("trailer" if kind in ("TRAILER", "FLATTRAILER") else "wheeled")
    if kind in starters.KINDS:
        f = starters.make(scene, kind, c, rear_axles, bed_length, bed_height, tool_for)
    elif kind == "TRACTOR":
        f = tractor(scene, c)
    elif s.kind == "trailer":
        f = trailer(scene, c, kind == "TRAILER", max(1, min(3, rear_axles)), bed_length, bed_height)
    else:
        f = truck(scene, c, kind == "TIPPER", front_axles, rear_axles, bed_length, bed_height)
    s.name = NAMES[kind]
    s.text = TEXTS[kind]
    bpy.context.view_layer.update()
    rig.stand(scene)                                         # nothing without wheels is moved
    from .build import draw_rams
    draw_rams(scene)
    bpy.context.view_layer.update()
    from . import groups
    groups.auto(scene)
    return f


# ---------------------------------------------------------------- wheels
def tyre(b, y, r, w, rim, lugs=0):
    """Tyre with rounded shoulders and grooves, or with farm lugs."""
    h = w / 2
    g = .012 * r / .5
    tread = []
    if not lugs:
        for k in (-.5, 0, .5):
            tread += [(k * h - .010, r), (k * h - .008, r - g), (k * h + .008, r - g), (k * h + .010, r)]
    else:
        r -= .045 * r
        tread = [(0, r)]
    prof = [(-h * .72, rim), (-h * .95, rim + (r - rim) * .35), (-h, rim + (r - rim) * .62), (-h * .93, r - .035 * r), (-h * .80, r - .004)] + tread + [(h * .80, r - .004), (h * .93, r - .035 * r), (h, rim + (r - rim) * .62), (h * .95, rim + (r - rim) * .35), (h * .72, rim)]
    b.lathe(prof, "Rubber", (0, y, 0), 48)
    for k in range(lugs):
        for s in (-1, 1):
            a = 2 * math.pi * (k + (.5 if s > 0 else 0)) / lugs
            q = .16
            P = []
            for d0, yy in ((0, .02), (q, .96)):
                for rr in (r - .02, r + .045 * r):
                    for e in (-.028, .028):
                        t = a + d0 + e
                        P.append((rr * math.cos(t), y + s * yy * h, rr * math.sin(t)))
            b.loft([[P[0], P[1], P[3], P[2]], [P[4], P[5], P[7], P[6]]], "Rubber")


def rim_disc(b, y, r, w, dish, colour="Second", nuts=10):
    """Rim barrel and a dished disc; dish: where the disc sits, + is outward."""
    h = w / 2 * .78
    b.lathe([(-h, r), (-h, r - .025), (-h + .03, r - .045), (h - .03, r - .045), (h, r - .025), (h, r)], colour, (0, y, 0), 48)
    d = y + dish
    b.lathe([(d - .06, r - .04), (d - .05, r - .04), (d, r * .62), (d + .012, r * .36), (d + .012, .002), (d - .010, .002), (d - .010, r * .36), (d - .022, r * .62)], colour, (0, 0, 0), 48)
    b.cyl((0, d, 0), (0, d + .085, 0), r * .24, "Dark steel", 24, r * .20)
    for k in range(nuts):
        a = 2 * math.pi * k / nuts
        x, z = r * .44 * math.cos(a), r * .44 * math.sin(a)
        b.cyl((x, d, z), (x, d + .030, z), .016, "Steel", 6)
    for k in range(8):                                       # dark hand holes
        a = 2 * math.pi * (k + .5) / 8
        x, z = r * .74 * math.cos(a), r * .74 * math.sin(a)
        b.cyl((x, d - .040, z), (x, d - .0145, z), r * .085, "Black", 12)


def wheel_mesh(scene, name, c, r, w, rim, twin=False, lugs=0):
    b = Builder(name, *c)
    if twin:
        one = w / 2 - .03
        for y in (-(one / 2 + .015), one / 2 + .015):
            tyre(b, y, r, one, rim, lugs)
            rim_disc(b, y, rim, one, -.06 if y > 0 else .02)
        b.cyl((0, -w / 2 + .02, 0), (0, 0, 0), rim * .72, "Dark steel", 24)
    else:
        tyre(b, 0, r, w, rim, lugs)
        rim_disc(b, 0, rim, w, w * .16)
        b.cyl((0, -w * .42, 0), (0, 0, 0), rim * .72, "Dark steel", 24)
    return b.write(bpy.data.meshes.new(name))


def put_wheel(scene, frame, name, mesh, at, r, w, steer, drive):
    from .shapes import attach
    o = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(o)
    attach(o, frame, Matrix.Translation(at) @ Matrix.Rotation(0 if at[1] > 0 else math.pi, 4, "Z"))
    d = o.ddm
    d.role, d.radius, d.width, d.steer, d.drive = "WHEEL", r, w, steer, drive
    return o


def axle(b, x, z, half, r=.06, diff=True):
    b.cyl((x, -half, z), (x, half, z), r, "Dark steel", 16)
    if diff:
        b.ball((x, 0, z), .20, "Dark steel", (1, .85, 1))
        b.cyl((x, 0, z), (x + .30, 0, z + .03), .075, "Dark steel", 16)


def leaf(b, x, z, y, top, half=.48):
    """A pack of leaf springs under the frame beam."""
    for k in range(4):
        h = half * (1 - .2 * k)
        q = z + .115 + (3 - k) * .016
        b.prism([(x - h, q + .10 * (h / half) ** 2), (x, q), (x + h, q + .10 * (h / half) ** 2), (x + h, q + .014 + .10 * (h / half) ** 2), (x, q + .014), (x - h, q + .014 + .10 * (h / half) ** 2)], y - .035, y + .035, "Dark steel", 0)
    b.box(x - .06, x + .06, y - .05, y + .05, z - .02, z + .19, "Dark steel")
    for e in (-1, 1):
        b.prism([(x + e * half - .04, z + .22), (x + e * half + .04, z + .22), (x + e * half + .07, top), (x + e * half - .07, top)], y - .045, y + .045, "Dark grey")


# ---------------------------------------------------------------- shared pieces
def lamps_back(scene, b, frame, x, z, y=.95):
    b.box(x, x + .05, -1.22, 1.22, z - .09, z + .09, "Dark grey")
    made = []
    for s in (-1, 1):
        for y0, m in ((y + .14, "Lens amber"), (y, "Lens red"), (y - .14, "Lens white")):
            b.box(x - .018, x, s * y0 - .062, s * y0 + .062, z - .058, z + .058, m, .006)
        made.append((s, (x - .03, s * y, z), (x - .03, s * (y - .14), z)))
    return made


def tipper_bed(scene, c, frame, x0, x1, z0, h, pin, tips=True):
    """Steel bed with ribs, front wall, tailgate, hinge, hoist and load box. z0 = top of the floor. Not tips: the same bed, fixed to the frame."""
    IN, OUT = 1.17, 1.21
    B = Builder("Bed", c[0], c[1])
    B.box(x0, x1, -OUT, OUT, z0 - .012, z0, "Steel", 0)
    n = max(4, int((x1 - x0) / .42))
    for k in range(n + 1):
        x = x0 + .05 + k * (x1 - x0 - .10) / n
        B.box(x - .03, x + .03, -OUT, OUT, z0 - .085, z0 - .012, "Second", .004)
    for s in (-1, 1):
        y0, y1 = sorted((s * .36, s * .46))
        B.box(x0 + .02, x1 - .05, y0, y1, z0 - .20, z0 - .085, "Dark grey")                                                     # runners that rest on the frame
        a, e = sorted((s * IN, s * OUT))
        B.box(x0, x1, a, e, z0, z0 + h - .02, "Second", 0)
        a, e = sorted((s * (IN - .01), s * (OUT + .045)))
        B.box(x0 - .02, x1 + .03, a, e, z0 + h - .10, z0 + h, "Second", .015)                                                  # top rail
        B.box(x0, x1, a, e, z0 - .10, z0 + .03, "Second", .012)
        m = max(3, int((x1 - x0) / .95))
        for k in range(m + 1):
            x = x0 + .06 + k * (x1 - x0 - .12) / m
            a, e = sorted((s * OUT, s * (OUT + .055)))
            B.prism([(x - .055, z0 + .02), (x + .055, z0 + .02), (x + .045, z0 + h - .09), (x - .045, z0 + h - .09)], a, e, "Second", .012)
        # hinge ears
        a, e = sorted((s * .47, s * .53))
        if tips:
            B.prism([(pin.x - .16, z0 - .08), (pin.x + .20, z0 - .08), (pin.x + .08, pin.z - .07), (pin.x - .08, pin.z - .07)], a, e, "Dark steel", .008)
    B.box(x1, x1 + .05, -OUT, OUT, z0 - .05, z0 + h + .12, "Second", .010)                                                       # front wall
    B.box(x1 - .02, x1 + .10, -OUT - .04, OUT + .04, z0 + h + .06, z0 + h + .14, "Second", .016)
    for y in (-.8, -.4, 0, .4, .8):
        B.box(x1 + .05, x1 + .10, y - .035, y + .035, z0, z0 + h + .07, "Second", .012)
    L = x1 - pin.x
    cb, ca = Vector((pin.x + L * .76, 0, pin.z + .12)), Vector((pin.x + L * .40, 0, pin.z - .26))
    gate_pin = Vector((x0 - .045, 0, z0 + h + .035))
    for s in (-1, 1):                                        # gate hangers
        a, e = sorted((s * (OUT - .02), s * (OUT + .04)))
        B.prism([(x0 + .16, z0 + h - .02), (x0 + .16, z0 + h + .03), (gate_pin.x, gate_pin.z + .05), (gate_pin.x - .045, gate_pin.z), (gate_pin.x, gate_pin.z - .05)], a, e, "Dark grey", .006)
    bed = B.object(scene, (pin.x, 0, pin.z), frame)
    bed.ddm.role, bed.ddm.mass = "BED", round(330 * (x1 - x0) + 260 * h * 2, -1)
    rig.hinge(scene, bed, pin, -48, 0, name="PIN_Bed")
    G = Builder("Tailgate", c[0], c[1])
    G.box(x0 - .050, x0 - .020, -IN, IN, z0 - .07, z0 + h - .03, "Second", .004)
    for z1, z2 in ((z0 - .08, z0 + .03), (z0 + h - .13, z0 + h - .02)):
        G.box(x0 - .090, x0 - .045, -IN - .02, IN + .02, z1, z2, "Second", .012)
    for y in (-1.08, -.54, 0, .54, 1.08):
        G.box(x0 - .085, x0 - .045, y - .045, y + .045, z0, z0 + h - .08, "Second", .012)
    for s in (-1, 1):
        a, e = sorted((s * (IN - .05), s * (IN + .0)))
        G.box(x0 - .075, x0 - .035, a, e, z0 + h - .10, gate_pin.z + .02, "Dark grey", .006)
    G.cyl((gate_pin.x, -OUT - .02, gate_pin.z), (gate_pin.x, OUT + .02, gate_pin.z), .022, "Steel", 14)
    for k in range(6):
        G.box(x0 - .094, x0 - .089, -1.05 + k * .35, -.70 + k * .35, z0 - .055, z0 + .005, "Lens red" if k % 2 else "White", 0)
    gate = G.object(scene, tuple(gate_pin), bed)
    gate.ddm.role, gate.ddm.mass, gate.ddm.gate = "GATE", round(95 * 2.3 * h + 60, -1), "GAME"
    rig.hinge(scene, gate, gate_pin, 0, 75, name="PIN_Tailgate")
    box = rig.load_box(scene, bed, (x0, x1, -IN, IN, z0 - .003, z0 + h))
    box.ddm.tail_open, box.ddm.tail_lip = 12, 0.0
    if not tips:
        return rig.fix_bed(scene, bed), None, ca
    a = rig.ram(scene, "Hoist", ca, cb, frame, bed, "tip", 8, .095)
    a.ddm.mount = a.ddm.partner.ddm.mount = "PIN"            # its brackets are no part of the models, so they go along when an end is moved
    return bed, a, ca


# ---------------------------------------------------------------- trucks
def truck(scene, c, tipper, front, rear, length, height):
    r, w, tw = .53, .31, .62
    rail0, rail1 = .76, 1.02
    floor = 1.372
    hy, ty = 1.02, .925
    xf = 0.0                                                 # first axle
    second = -1.85
    bx1 = xf - 1.05 if front == 1 else xf - 1.05
    bx0 = bx1 - length
    rears = [bx0 + 1.05 + k * 1.35 for k in range(rear)][::-1]
    if front == 2 and second - rears[0] < 1.25:
        rears = [x for x in rears if second - x >= 1.25] or rears[-1:]
    fronts = [0.0] + ([second] if front == 2 else [])
    tail = bx0 + .06
    b = Builder("Chassis", c[0], c[1])
    # frame beams with flanges, cross members
    for s in (-1, 1):
        a, e = sorted((s * .385, s * .397))
        b.box(tail, xf + 1.05, a, e, rail0, rail1, "Dark grey", 0)
        a, e = sorted((s * .385, s * .465))
        for z in (rail0, rail1 - .012):
            b.box(tail, xf + 1.05, a, e, z, z + .012, "Dark grey", 0)
    for x in [tail + .06, xf + .95, xf - .55] + [q + .55 for q in rears] + [rears[-1] - .5]:
        b.box(x - .05, x + .05, -.39, .39, rail0 + .02, rail1 - .05, "Dark grey")
    # axles, springs, drive shaft
    for x in rears:
        axle(b, x, r, ty - .12, .065)
    for x in fronts:
        b.box(x - .05, x + .05, -hy + .16, hy - .16, r - .13, r - .03, "Dark steel", .015)
        for s in (-1, 1):
            leaf(b, x, r - .06, s * .43, rail0 + .02, .55)
    for x in rears:
        for s in (-1, 1):
            leaf(b, x, r, s * .43, rail0 + .02, .46)
    b.cyl((rears[0] + .3, 0, r + .03), (xf - .75, 0, .74), .045, "Dark steel", 14)
    b.box(xf - .95, xf + .65, -.30, .30, .50, 1.02, "Dark steel", .05)                                                          # engine and gearbox
    # tanks, boxes, side guards between the axles
    g0, g1 = rears[0] + r + .18, fronts[-1] - r - .18
    if g1 - g0 > .7:
        m = (g0 + g1) / 2
        L = min(1.15, g1 - g0 - .1)
        b.cyl((m - L / 2, .86, .74), (m + L / 2, .86, .74), .27, "Chrome", 28, bevel=.03)
        for x in (m - L * .3, m + L * .3):
            b.cyl((x - .03, .86, .74), (x + .03, .86, .74), .276, "Dark grey", 28)
            b.box(x - .03, x + .03, .46, .86, .98, 1.02, "Dark grey")
        b.box(m - L / 2, m + L * .05, -1.10, -.58, .52, 1.0, "Dark grey", .02)
        b.cyl((m + L * .12, -.80, .62), (m + L / 2, -.80, .62), .12, "Dark grey", 20, bevel=.02)
        b.cyl((m + L * .12, -.80, .90), (m + L / 2, -.80, .90), .12, "Dark grey", 20, bevel=.02)
        for s in (-1, 1):
            a, e = sorted((s * 1.13, s * 1.16))
            for z in (.48,):
                b.box(g0, g1, a, e, z, z + .10, "Second", .008)
            for x in (g0 + .1, g1 - .1):
                a2, e2 = sorted((s * .46, s * 1.14))
                b.box(x - .02, x + .02, a2, e2, .56, .60, "Dark grey")
    # mudguards behind, flaps
    for x in rears:
        for s in (-1, 1):
            a, e = sorted((s * .60, s * 1.24))
            b.arch(x, r, r + .145, 28, 152, a, e, .010, "Black")
            b.box(x - .02, x + .02, min(s * .40, s * .62), max(s * .40, s * .62), r + .60, r + .64, "Dark grey", .004)
    for s in (-1, 1):
        a, e = sorted((s * .62, s * 1.22))
        b.box(rears[-1] - r - .10, rears[-1] - r - .085, a, e, .28, .98, "Rubber", 0)
    # tail: cross beam, lamps, under-run bar, tow pin
    b.box(tail - .07, tail, -.46, .46, rail0 - .02, rail1, "Dark grey")
    lamps = lamps_back(scene, b, None, tail - .10, .80)
    b.box(tail - .05, tail + .03, -1.18, 1.18, .44, .56, "Dark grey", .012)
    for s in (-1, 1):
        b.box(tail - .02, tail + .03, s * .50 - .04, s * .50 + .04, .50, .80, "Dark grey")
    tow = Vector((tail - .22, 0, .80))
    b.box(tail - .12, tail - .06, -.14, .14, .68, .92, "Dark steel", .01)
    for z in (.735, .865):
        b.prism([(tail - .10, z - .02), (tow.x - .06, z - .014), (tow.x - .06, z + .014), (tail - .10, z + .02)], -.07, .07, "Dark steel", .006)
    b.cyl((tow.x, 0, .70), (tow.x, 0, .91), .025, "Steel", 14)
    # hinge of the bed
    pin = Vector((bx0 + .33, 0, 1.10))
    if tipper:
        for s in (-1, 1):
            a, e = sorted((s * .40, s * .46))
            b.prism([(pin.x - .16, 1.0), (pin.x + .16, 1.0), (pin.x + .06, 1.16), (pin.x - .06, 1.16)], a, e, "Dark steel")
        b.cyl((pin.x, -.54, pin.z), (pin.x, .54, pin.z), .036, "Steel", 16)
        for x in (bx1 - .25, bx1 - 1.4):
            for s in (-1, 1):
                b.box(x - .07, x + .07, s * .41 - .04, s * .41 + .04, 1.015, 1.165, "Rubber", .01)
    frame = b.object(scene)
    frame.ddm.role = "FRAME"
    axles = len(fronts) + len(rears)
    frame.ddm.mass = round(2600 + 2050 * axles + 180 * length, -2)
    cab(scene, c, frame, xf)
    front_mesh = wheel_mesh(scene, "Wheel_front", c, r, w, .29)
    twin = wheel_mesh(scene, "Wheel_twin", c, r, tw, .29, True)
    n = 0
    for x in fronts:
        n += 1
        for s, q in ((1, "L"), (-1, "R")):
            put_wheel(scene, frame, "Wheel%d%s" % (n, q), front_mesh, (x, s * hy, r), r, w, True, "4WD")
    for x in rears:
        n += 1
        for s, q in ((1, "L"), (-1, "R")):
            put_wheel(scene, frame, "Wheel%d%s" % (n, q), twin, (x, s * ty, r), r, tw, False, "YES")
    if tipper:
        tipper_bed(scene, c, frame, bx0, bx1, floor, height, pin)
    else:
        D = Builder("Deck", c[0], c[1])
        deck(D, bx0, bx1, 1.28, 1.02)
        for y in (-1.0, -.5, 0, .5, 1.0):
            D.box(bx1 - .02, bx1 + .04, y - .03, y + .03, 1.28, 2.10, "Dark grey")
        for z in (1.55, 1.82, 2.10):
            D.box(bx1 - .03, bx1 + .03, -1.2, 1.2, z - .03, z + .03, "Dark grey")
        D.object(scene, (0, 0, 0), frame).ddm.fixed = "DECK"
    for s, at, rev in lamps:
        q = "L" if s > 0 else "R"
        back = Matrix.Rotation(math.pi, 4, "Z")
        rig.handle(scene, "LAMP", "LAMP_Tail" + q, at, frame, back).ddm.lamp = "tail"
        rig.handle(scene, "LAMP", "LAMP_Reverse" + q, rev, frame, back).ddm.lamp = "reverse"
    t = rig.handle(scene, "TOW", "TOW_Point", tow, frame)
    t.ddm.tow = "eye"
    s = scene.ddm
    s.shelf, s.drive = "truck", "HEAVY"
    s.power_kw, s.torque = (480, 3200) if axles > 2 else (330, 2100)
    s.payload = round(length * 2.34 * height * 1.9 * 800, -3) if tipper else 5000 * axles
    s.price = int(60000 + 32000 * axles)
    return frame


def deck(D, x0, x1, z, under, hw=1.22):
    """Wooden deck on cross beams with lashing points."""
    n = 10
    for k in range(n):
        y = -hw + .05 + k * (2 * hw - .10) / n
        D.box(x0 + .05, x1 - .05, y + .004, y + (2 * hw - .10) / n - .004, z - .035, z, "Wood", .003)
    for s in (-1, 1):
        a, e = sorted((s * (hw - .05), s * (hw + .02)))
        D.box(x0, x1, a, e, z - .13, z + .012, "Paint", .008)
        a, e = sorted((s * .37, s * .46))
        D.box(x0 + .05, x1 - .05, a, e, under, z - .11, "Dark grey")
        k = max(3, int((x1 - x0) / .9))
        for i in range(k):
            x = x0 + .3 + i * (x1 - x0 - .6) / (k - 1)
            D.tube([(x - .05, s * (hw + .02), z - .06), (x - .05, s * (hw + .065), z - .08), (x + .05, s * (hw + .065), z - .08), (x + .05, s * (hw + .02), z - .06)], .008, "Steel", 8)
    for x in (x0, x1 - .06):
        D.box(x, x + .06, -hw, hw, z - .13, z + .012, "Paint", .008)
    k = max(4, int((x1 - x0) / .6))
    for i in range(k + 1):
        x = x0 + .08 + i * (x1 - x0 - .16) / k
        D.box(x - .03, x + .03, -hw + .04, hw - .04, z - .115, z - .035, "Dark grey", 0)


def cab(scene, c, frame, xf):
    """Hollow cab with open windows (the game shows no glass), a dash and two seats."""
    b = Builder("Cab", c[0], c[1])
    x0, x1, hw = xf - .80, xf + 1.30, 1.20
    z0, zw, z1 = 1.20, 2.02, 3.02                            # floor, lower window edge, roof edge
    t = .05
    b.box(x0, x1 - .04, -hw + .02, hw - .02, z0, z0 + .05, "Dark grey")
    b.box(xf - .72, xf + .72, -.42, .42, z0 + .02, z0 + .30, "Dark grey", .05)                                                  # engine hump
    b.window("x", x0, t, -hw, hw, z0, z1, (-.72, .72, 2.15, 2.75), "Paint")
    for s in (-1, 1):
        y = s * hw - (t if s > 0 else 0)
        b.window("y", y, t, x0, x1 - .10, z0, z1, (x0 + .55, x1 - .22, zw, z1 - .14), "Paint")
        a, e = sorted((s * (hw + .001), s * (hw + .004)))
        for q in (x0 + .47, x1 - .16):                       # door gaps
            b.box(q, q + .010, a, e, z0 + .02, z1 - .08, "Black", 0)
        b.box(x0 + .47, x1 - .15, a, e, z0 + .02, z0 + .030, "Black", 0)
        b.box(x0 + .56, x0 + .74, min(s * hw, s * (hw + .03)), max(s * hw, s * (hw + .03)), zw - .16, zw - .12, "Black", .008)      # handle
        # wheel arch and steps under the door
        a, e = sorted((s * .78, s * (hw + .03)))
        b.arch(xf, .53, .70, 18, 160, a, e, .035, "Dark grey")
        b.box(xf + .70, x1 + .04, a, e, .42, z0, "Paint", .03)
        for k, z in enumerate((.50, .86)):
            b.box(xf + .76, xf + 1.08, min(s * (hw + .02), s * (hw + .05)), max(s * (hw + .02), s * (hw + .05)), z, z + .07, "Black", .006)
        b.box(x0 - .02, xf - .66, a, e, .95, z0, "Paint", .02)
        # corner pillar, mirror
        b.prism([(x1 - .13, zw - .02), (x1 + .0, zw - .02), (x1 - .14, z1), (x1 - .26, z1)], s * hw - (.09 if s > 0 else 0), s * hw + (0 if s > 0 else .09), "Paint", .012)
        b.tube([(x1 - .12, s * hw, 2.86), (x1 + .12, s * (hw + .20), 2.90), (x1 + .12, s * (hw + .20), 2.30), (x1 - .02, s * hw, 2.26)], .016, "Black", 8)
        b.box(x1 + .07, x1 + .16, s * (hw + .20) - .115, s * (hw + .20) + .115, 2.34, 2.84, "Black", .03)
        b.box(x1 + .062, x1 + .070, s * (hw + .20) - .095, s * (hw + .20) + .095, 2.38, 2.80, "Cab glass", 0)
        # headlights
        b.box(x1 - .02, x1 + .065, s * .94 - .20, s * .94 + .20, .70, .95, "Black", .03)
        b.cyl((x1 + .05, s * .86, .825), (x1 + .078, s * .86, .825), .085, "Lens white", 24)
        b.cyl((x1 + .05, s * 1.04, .825), (x1 + .076, s * 1.04, .825), .062, "Lens white", 20)
        b.box(x1 + .05, x1 + .072, s * 1.10 - .04, s * 1.10 + .04, .89, .93, "Lens amber", .004)
        b.cyl((xf + .2, s * .88, z1 + .16), (xf + .2, s * .88, z1 + .28), .075, "Lens amber", 20, .060)                          # beacon
    # front: lower wall, grille, bumper, visor
    b.box(x1 - .06, x1, -hw, hw, z0, zw, "Paint", .02)
    b.box(x1 - .01, x1 + .018, -.80, .80, 1.12, 1.78, "Black", .02)
    for k in range(6):
        b.box(x1 + .010, x1 + .038, -.76, .76, 1.17 + k * .10, 1.205 + k * .10, "Second", .008)
    b.box(x1 - .30, x1 + .05, -hw, hw, .42, 1.10, "Paint", .05)
    b.box(x1 + .03, x1 + .065, -.62, .62, .46, .64, "Black", .015)
    b.box(x1 + .055, x1 + .068, -.26, .26, .68, .79, "White", .003)
    b.box(x1 - .28, x1 - .16, -hw + .05, hw - .05, z1 - .10, z1, "Paint", .015)
    b.prism([(x1 - .16, z1 - .02), (x1 + .13, z1 - .14), (x1 + .14, z1 - .12), (x1 - .14, z1 + .03)], -hw + .03, hw - .03, "Black", .004)
    b.tube([(x1 - .02, .5, zw + .02), (x1 - .10, .1, zw + .52)], .008, "Black", 6)
    b.tube([(x1 - .02, -.4, zw + .02), (x1 - .10, -.8, zw + .52)], .008, "Black", 6)
    # roof
    rings = []
    for q, k in ((0, 1.0), (.07, .985), (.13, .93), (.16, .80)):
        rings.append([((x0 + x1 - .16) / 2 + sx * (x1 - .16 - x0) / 2 * k, sy * hw * k, z1 + q) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    b.loft(rings, "Paint")
    # inside
    b.prism([(x1 - .08, zw - .05), (x1 - .08, zw + .04), (x1 - .34, zw + .02), (x1 - .48, zw - .10), (x1 - .44, zw - .32), (x1 - .08, zw - .45)], -hw + .06, hw - .06, "Dark grey", .02)
    b.box(x1 - .495, x1 - .47, .30, .74, zw - .16, zw + .0, "Black", .01)
    for s in (-1, 1):
        y = s * .56
        b.box(xf - .35, xf + .17, y - .25, y + .25, z0 + .34, z0 + .48, "Seat", .05)
        b.prism([(xf - .32, z0 + .46), (xf - .20, z0 + .46), (xf - .32, z0 + 1.10), (xf - .42, z0 + 1.10)], y - .24, y + .24, "Seat", .04)
        b.box(xf - .43, xf - .34, y - .14, y + .14, z0 + 1.11, z0 + 1.29, "Seat", .03)
        b.box(xf - .25, xf + .08, y - .18, y + .18, z0 + .05, z0 + .34, "Dark grey", .02)
    o = b.object(scene, (0, 0, 0), frame)
    o.ddm.role = "CAB"
    w = Builder("Steering wheel", c[0], c[1])
    hub = Vector((xf + .60, .56, z0 + .86))
    R = Matrix.Translation(hub) @ Matrix.Rotation(math.radians(-58), 4, "Y")
    ring = [R @ Vector((.21 * math.cos(a), .21 * math.sin(a), 0)) for a in (2 * math.pi * k / 25 for k in range(26))]
    w.tube(ring, .016, "Black", 8)
    for a in (90, 210, 330):
        a = math.radians(a)
        w.tube([hub, R @ Vector((.205 * math.cos(a), .205 * math.sin(a), 0))], .012, "Dark grey", 8)
    w.cyl(hub, R @ Vector((0, 0, .03)), .055, "Black", 20)
    w.cyl(hub, hub + Vector((.24, 0, -.30)), .030, "Dark grey", 14)
    o = w.object(scene, (0, 0, 0), frame)
    o.ddm.role = "STEERWHEEL"
    for s, q in ((1, "L"), (-1, "R")):
        rig.handle(scene, "LAMP", "LAMP_Head" + q, (x1 + .08, s * .86, .825), frame).ddm.lamp = "head"
        rig.handle(scene, "LAMP", "LAMP_Beacon" + q, (xf + .2, s * .88, z1 + .22), frame).ddm.lamp = "beacon"
    rig.handle(scene, "SEAT", "SEAT", (xf - .05, .56, z0 + .52), frame)
    rig.handle(scene, "CAM", "CAM_Cab", (xf + .08, .56, z0 + 1.28), frame)
    rig.handle(scene, "EXIT", "EXIT_L", (xf + .2, 2.2, .3), frame, Matrix.Rotation(math.pi / 2, 4, "Z"))


# ---------------------------------------------------------------- trailers
def trailer(scene, c, tipper, axles, length, height):
    r, w, hy = .53, .62, .925
    b = Builder("Trailer", c[0], c[1])
    x0, x1 = -length * .52, length * .48
    step = 1.36
    xs = [((axles - 1) / 2 - k) * step - .10 for k in range(axles)]
    z0, z1 = .76, 1.02
    eye = Vector((x1 + 1.75, 0, .80))
    if tipper:
        pin = Vector((x0 + .33, 0, 1.10))
    tail = x0 + .10
    for s in (-1, 1):
        a, e = sorted((s * .385, s * .397))
        b.box(tail, x1 + .02, a, e, z0, z1, "Paint", 0)
        a, e = sorted((s * .385, s * .465))
        for z in (z0, z1 - .012):
            b.box(tail, x1 + .02, a, e, z, z + .012, "Paint", 0)
        ring = lambda x, y, z, hy_, hz: [(x, y - hy_, z - hz), (x, y + hy_, z - hz), (x, y + hy_, z + hz), (x, y - hy_, z + hz)]
        b.loft([ring(x1 - .2, s * .42, .89, .05, .13), ring(x1 + .7, s * .24, .86, .05, .11), ring(eye.x - .45, s * .09, .80, .05, .08)], "Paint")
    for x in [tail + .05, x1 - .08] + [q + .60 for q in xs] + [xs[-1] - .60]:
        b.box(x - .05, x + .05, -.39, .39, z0 + .02, z1 - .05, "Paint")
    b.box(eye.x - .62, eye.x - .30, -.15, .15, .71, .89, "Paint", .015)
    b.cyl((eye.x - .30, 0, .80), (eye.x - .07, 0, .80), .060, "Dark steel", 20, .042)
    b.tube([eye + Vector((.068 * math.cos(a), .068 * math.sin(a), 0)) for a in (2 * math.pi * k / 24 for k in range(25))], .026, "Steel", 12)
    for k, m in enumerate(("Lens red", "Lens amber", "Black")):
        y = -.07 + k * .07
        b.tube([(eye.x - .30, y, 1.16), (eye.x - .55, y, 1.12), (eye.x - .9, y, 1.00), (x1 + .2, y, .98), (x1 - .4, y, .98)], .012, m, 8)
    b.box(eye.x - .50, eye.x - .46, -.12, .12, .88, 1.15, "Dark grey")
    for x in xs:
        axle(b, x, r, hy - .12, .065, False)
        for s in (-1, 1):
            leaf(b, x, r, s * .43, z0 + .02, .46)
            a, e = sorted((s * .60, s * 1.24))
            b.arch(x, r, r + .12, 28, 152, a, e, .010, "Black")
            b.box(x - .02, x + .02, min(s * .40, s * .62), max(s * .40, s * .62), r + .575, r + .615, "Dark grey", .004)
    for s in (-1, 1):
        a, e = sorted((s * .62, s * 1.22))
        b.box(xs[-1] - r - .10, xs[-1] - r - .085, a, e, .28, .95, "Rubber", 0)
        b.box(tail - .02, tail + .03, s * .50 - .04, s * .50 + .04, .50, .80, "Dark grey")
    b.box(tail - .07, tail, -.46, .46, z0 - .02, z1, "Dark grey")
    lamps = lamps_back(scene, b, None, tail - .10, .80)
    b.box(tail - .05, tail + .03, -1.18, 1.18, .44, .56, "Dark grey", .012)
    # leg, drawn folded up; the game stands the trailer on its own invisible leg
    jx = x1 + .30
    b.cyl((jx, .46, .70), (jx, .46, 1.16), .050, "Dark steel", 18)
    b.cyl((jx, .46, .62), (jx, .46, .70), .038, "Chrome", 18)
    b.cyl((jx, .46, .595), (jx, .46, .62), .11, "Dark steel", 18)
    b.box(jx - .05, jx + .05, .30, .46, .86, .96, "Dark grey")
    b.tube([(jx, .46, 1.16), (jx, .46, 1.20), (jx, .60, 1.20), (jx, .60, 1.28)], .012, "Steel", 8)
    if tipper:
        for s in (-1, 1):
            a, e = sorted((s * .40, s * .46))
            b.prism([(pin.x - .16, 1.0), (pin.x + .16, 1.0), (pin.x + .06, 1.16), (pin.x - .06, 1.16)], a, e, "Dark steel")
            for x in (x1 - .25, x1 - 1.4):
                b.box(x - .07, x + .07, s * .41 - .04, s * .41 + .04, 1.015, 1.165, "Rubber", .01)
        b.cyl((pin.x, -.54, pin.z), (pin.x, .54, pin.z), .036, "Steel", 16)
    frame = b.object(scene)
    frame.ddm.role = "FRAME"
    frame.ddm.mass = round(900 + 900 * axles + 160 * length, -2)
    mesh = wheel_mesh(scene, "Wheel_twin", c, r, w, .29, True)
    for k, x in enumerate(xs):
        for s, q in ((1, "L"), (-1, "R")):
            put_wheel(scene, frame, "Wheel%d%s" % (k + 1, q), mesh, (x, s * hy, r), r, w, False, "NO")
    if tipper:
        tipper_bed(scene, c, frame, x0, x1, 1.372, height, pin)
    else:
        D = Builder("Deck", c[0], c[1])
        deck(D, x0, x1 + .05, 1.36, 1.02)
        D.object(scene, (0, 0, 0), frame).ddm.fixed = "DECK"
    back = Matrix.Rotation(math.pi, 4, "Z")
    for s, at, _ in lamps:
        rig.handle(scene, "LAMP", "LAMP_Tail" + ("L" if s > 0 else "R"), at, frame, back).ddm.lamp = "tail"
    h = rig.handle(scene, "HITCH", "HITCH_Eye", eye, frame)
    h.ddm.hitch = "eye"
    rig.handle(scene, "JACK", "JACK_Leg", (jx, .46, .95), frame)
    q = scene.ddm
    q.shelf, q.damping, q.travel, q.sag = "trailer", .7, .08, .08
    q.payload = round(length * 2.34 * height * 1.9 * 800, -3) if tipper else 6000 * axles
    q.price = int(16000 + 12000 * axles)
    return frame


# ---------------------------------------------------------------- tractor
def tractor(scene, c):
    rr, rw, fr, fw = .92, .62, .68, .48
    wb = 2.75
    yr, yf = .92, .88
    b = Builder("Tractor", c[0], c[1])
    # gearbox, engine, front axle
    b.box(-.45, .95, -.30, .30, .62, 1.22, "Dark grey", .05)
    b.box(.85, wb + .45, -.24, .24, .78, 1.30, "Dark steel", .04)
    b.cyl((0, -yr + .15, rr), (0, yr - .15, rr), .16, "Dark grey", 24, bevel=.02)
    b.cyl((wb, -yf + .12, fr), (wb, yf - .12, fr), .085, "Dark grey", 20)
    b.box(wb - .16, wb + .16, -.20, .20, fr - .10, .86, "Dark grey", .03)
    # bonnet
    rings = []
    for x, h, z, w in ((1.25, .38, 1.28, .43), (1.9, .38, 1.27, .42), (2.7, .33, 1.25, .40), (3.22, .24, 1.22, .36), (3.34, .16, 1.20, .30)):
        rings.append([(x, -w, z - .12), (x, w, z - .12), (x, w, z + h * .80), (x, w * .72, z + h + .10), (x, -w * .72, z + h + .10), (x, -w, z + h * .80)])
    b.loft(rings, "Paint")
    b.box(3.28, 3.37, -.26, .26, 1.10, 1.42, "Black", .02)
    for s in (-1, 1):
        for k in range(5):
            a, e = sorted((s * .425, s * .438))
            b.box(1.55 + k * .22, 1.70 + k * .22, a, e, 1.25, 1.48, "Black", .004)
        b.box(3.30, 3.385, s * .19 - .075, s * .19 + .075, 1.42, 1.50, "Lens white", .015)
    b.box(3.18, 3.75, -.30, .30, .62, .98, "Dark grey", .04)                                                                    # front weight
    b.cyl((1.42, -.56, 1.2), (1.42, -.56, 2.85), .045, "Dark steel", 18)                                                        # exhaust
    b.cyl((1.42, -.56, 1.5), (1.42, -.56, 2.2), .075, "Steel", 18, bevel=.02)
    # cab: posts, roof, floor, fenders
    z0, z1 = 1.26, 2.82
    b.box(-.55, 1.18, -.62, .62, z0 - .06, z0, "Dark grey")
    for s in (-1, 1):
        for x, xt in ((1.15, 1.02), (.28, .24), (-.55, -.50)):
            a, e = sorted((s * .70, s * .64))
            b.loft([[(x - .035, a, z0), (x + .035, a, z0), (x + .035, e, z0), (x - .035, e, z0)], [(xt - .03, a, z1), (xt + .03, a, z1), (xt + .03, e, z1), (xt - .03, e, z1)]], "Black")
        a, e = sorted((s * .62, s * 1.26))
        b.arch(0, rr, rr + .11, 12, 165, a, e, .035, "Paint", 20)
        a, e = sorted((s * .60, s * .64))
        b.arch(0, rr, rr - .10, 35, 150, a, e, .20, "Paint", 14)
        b.box(.30, 1.16, min(s * .66, s * .70), max(s * .66, s * .70), z0 - .04, z0 + .42, "Paint", .01)
        for k in range(3):
            b.box(.62, 1.0, min(s * .62, s * .92), max(s * .62, s * .92), .52 + k * .26, .55 + k * .26, "Dark grey", .006)
        a, e = sorted((s * .64, s * 1.14))
        b.arch(wb, fr, fr + .09, 35, 145, a, e, .018, "Black", 12)
        b.box(-.80, -.74, s * .98 - .10, s * .98 + .10, 1.62, 1.72, "Lens red", .01)
        b.box(-.76, -.60, s * .98 - .05, s * .98 + .05, 1.64, 1.70, "Dark grey", .01)
        b.tube([(1.04, s * .67, 2.6), (1.16, s * 1.05, 2.62), (1.16, s * 1.05, 2.2)], .013, "Black", 8)
        b.box(1.13, 1.18, s * 1.05 - .09, s * 1.05 + .09, 2.18, 2.48, "Black", .015)
    b.box(-.55, -.50, -.62, .62, z0, z0 + .5, "Paint", .01)
    b.loft([[(-.68 + q, -.80 + q, z1 + q * .9), (1.22 - q, -.80 + q, z1 + q * .9), (1.22 - q, .80 - q, z1 + q * .9), (-.68 + q, .80 - q, z1 + q * .9)] for q in (0, .06, .14)], "Paint")
    for s in (-1, 1):
        b.box(1.18, 1.25, s * .55 - .07, s * .55 + .07, z1 + .02, z1 + .10, "Lens white", .01)
        b.box(-.71, -.64, s * .55 - .07, s * .55 + .07, z1 + .02, z1 + .10, "Lens white", .01)
    b.cyl((-.3, .55, z1 + .10), (-.3, .55, z1 + .26), .065, "Lens amber", 18, .055)
    # seat, dash, wheel
    b.box(-.14, .34, -.25, .25, z0 + .32, z0 + .46, "Seat", .05)
    b.prism([(-.18, z0 + .42), (-.06, z0 + .42), (-.16, z0 + 1.02), (-.27, z0 + 1.02)], -.24, .24, "Seat", .04)
    b.box(-.05, .22, -.16, .16, z0, z0 + .32, "Dark grey", .02)
    b.box(.84, 1.10, -.22, .22, z0, z0 + .78, "Dark grey", .04)
    hub = Vector((.78, 0, z0 + .82))
    R = Matrix.Translation(hub) @ Matrix.Rotation(math.radians(-50), 4, "Y")
    b.tube([R @ Vector((.19 * math.cos(a), .19 * math.sin(a), 0)) for a in (2 * math.pi * k / 24 for k in range(25))], .015, "Black", 8)
    b.tube([R @ Vector((-.18, 0, 0)), R @ Vector((.18, 0, 0))], .012, "Dark grey", 6)
    b.cyl(hub, hub + Vector((.18, 0, -.16)), .028, "Dark grey", 12)
    # tow pin and lift brackets
    tow = Vector((-1.02, 0, .80))
    b.box(-.62, -.42, -.22, .22, .62, 1.10, "Dark grey", .02)
    for z in (.735, .865):
        b.prism([(-.60, z - .02), (tow.x - .06, z - .014), (tow.x - .06, z + .014), (-.60, z + .02)], -.07, .07, "Dark steel", .006)
    b.cyl((tow.x, 0, .70), (tow.x, 0, .91), .025, "Steel", 14)
    b.box(-.62, -.46, -.40, .40, 1.10, 1.22, "Dark grey", .02)
    pin = Vector((-.40, 0, .56))
    b.cyl((pin.x, -.46, pin.z), (pin.x, .46, pin.z), .030, "Steel", 14)
    b.box(-.46, -.36, -.30, .30, .50, .70, "Dark grey")
    frame = b.object(scene)
    frame.ddm.role, frame.ddm.mass = "FRAME", 8200
    L = Builder("Rear lift", c[0], c[1])
    for s in (-1, 1):
        a, e = sorted((s * .39, s * .43))
        L.prism([(pin.x + .05, pin.z - .045), (pin.x + .05, pin.z + .045), (-1.30, pin.z + .035), (-1.36, pin.z), (-1.30, pin.z - .045)], a, e, "Dark steel")
        L.ball((-1.36, s * .41, pin.z), .055, "Steel")
        L.box(-1.02, -.94, a - .01, e + .01, pin.z + .03, pin.z + .09, "Dark steel")
    lift = L.object(scene, tuple(pin), frame)
    lift.ddm.role, lift.ddm.mass = "MOVING", 160
    rig.hinge(scene, lift, pin, 0, 30, name="PIN_Lift")      # behind the hinge, so a positive turn raises it
    for s, q in ((1, "L"), (-1, "R")):
        rig.ram(scene, "Lift" + q, (-.54, s * .41, 1.16), (-.98, s * .41, pin.z + .07), frame, lift, "boom", 2.5, .035)
    rear = wheel_mesh(scene, "Wheel_rear", c, rr, rw, .48, lugs=20)
    front = wheel_mesh(scene, "Wheel_front", c, fr, fw, .34, lugs=18)
    for x, y, m, r, w, n, st in ((wb, yf, front, fr, fw, 1, True), (0, yr, rear, rr, rw, 2, False)):
        for s, q in ((1, "L"), (-1, "R")):
            put_wheel(scene, frame, "Wheel%d%s" % (n, q), m, (x, s * y, r), r, w, st, "4WD" if st else "YES")
    rig.handle(scene, "SEAT", "SEAT", (.08, 0, z0 + .50), frame)
    rig.handle(scene, "CAM", "CAM_Cab", (.18, 0, z0 + 1.24), frame)
    rig.handle(scene, "EXIT", "EXIT_L", (.8, 2.0, .3), frame, Matrix.Rotation(math.pi / 2, 4, "Z"))
    back = Matrix.Rotation(math.pi, 4, "Z")
    for s, q in ((1, "L"), (-1, "R")):
        rig.handle(scene, "LAMP", "LAMP_Head" + q, (3.40, s * .19, 1.46), frame).ddm.lamp = "head"
        rig.handle(scene, "LAMP", "LAMP_Work" + q, (1.27, s * .55, z1 + .06), frame).ddm.lamp = "work"
        rig.handle(scene, "LAMP", "LAMP_Tail" + q, (-.82, s * .98, 1.67), frame, back).ddm.lamp = "tail"
    rig.handle(scene, "LAMP", "LAMP_Beacon", (-.3, .55, z1 + .2), frame).ddm.lamp = "beacon"
    rig.handle(scene, "TOW", "TOW_Pin", tow, frame).ddm.tow = "eye"
    s = scene.ddm
    s.shelf, s.drive, s.payload, s.sag, s.price = "tractor", "TRACTOR", 2500, .10, 128000
    rig.handle(scene, "COM", "Weight_centre", (wb * .44, 0, 1.0), frame)
    return frame
