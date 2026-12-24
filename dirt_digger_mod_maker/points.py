# SPDX-License-Identifier: GPL-3.0-or-later
"""Tow ball, coupling, lamps, seat and all the other places: with a ready model, or tied to something you modelled yourself."""
import math

import bpy
import numpy as np
from bpy.props import StringProperty
from mathutils import Matrix, Vector

from . import check, moving, ops, rig
from .model import GEOMETRY, Vehicle, owner
from .shapes import Builder, attach, world_of

LAMPS = (("head", "Headlights"), ("tail", "Tail lights"), ("reverse", "Reversing lights"), ("work", "Work lights"), ("beacon", "Beacons"))
NAMES = {"SEAT": "Driver's seat", "CAM": "Driver's camera", "EXIT": "Exit point", "TOW": "Tow point", "HITCH": "Coupling", "JACK": "Support leg", "COM": "Middle of the weight", "LOAD": "Dump area", "WINCH": "Winch", "TIE": "Tie-down rings",
         "TRACK": "Track ends", "COUPLER": "Coupler", "EDGE": "Bucket edges", "FIFTH": "Fifth wheel"}
ONLY = {"wheeled": ("SEAT", "CAM", "EXIT", "COUPLER", "EDGE", "FIFTH", "TOW", "WINCH", "TIE", "COM"), "trailer": ("HITCH", "JACK", "TOW", "WINCH", "TIE", "COM"),
        "tracked": ("SEAT", "CAM", "EXIT", "LOAD", "TRACK", "COUPLER", "EDGE", "TOW", "WINCH", "TIE", "COM"), "attachment": ("COUPLER", "EDGE", "COM")}
HELP = ("CAM", "EXIT", "COM")                                # the game draws nothing there, so their model is only a help in Blender
BACK = ("tail", "reverse")


def shape(h):
    """Which ready model belongs to a place."""
    r = h.ddm.role
    return r + {"TOW": h.ddm.tow, "HITCH": h.ddm.hitch, "LAMP": h.ddm.lamp}.get(r, "")


def ring(b, c, R, r, m):
    n = 20
    b.tube([(c[0] + R * math.cos(2 * math.pi * k / n), c[1] + R * math.sin(2 * math.pi * k / n), c[2]) for k in range(n + 1)], r, m, 10)


def model(b, h):
    """The ready model round the place itself. Forward is +X."""
    k, z = shape(h), world_of(h).translation.z
    if k == "TOWball":
        b.ball((0, 0, 0), .025, "Chrome")
        b.cyl((0, 0, -.075), (0, 0, -.015), .014, "Chrome", 14)
        b.box(-.04, .16, -.04, .04, -.095, -.075, "Dark steel")
        b.box(.14, .16, -.09, .09, -.15, .03, "Dark steel")
    elif k == "TOWpintle":
        b.tube([(.10, 0, -.02), (.03, 0, -.045), (-.02, 0, -.045), (-.045, 0, -.015), (-.04, 0, .03)], .022, "Dark steel", 10)
        b.box(.08, .16, -.05, .05, -.07, .07, "Dark steel")
        b.box(.15, .175, -.11, .11, -.11, .11, "Dark steel")
    elif k == "TOWeye":
        b.cyl((0, 0, -.10), (0, 0, .12), .024, "Steel", 16)
        b.cyl((0, 0, .11), (0, 0, .135), .04, "Steel", 16)
        for s in (-.075, .055):
            b.box(-.06, .16, -.07, .07, s, s + .02, "Dark steel")
        b.box(.14, .17, -.13, .13, -.12, .12, "Dark steel")
    elif k == "HITCHball":
        b.ball((0, 0, .005), .043, "Dark steel")
        b.box(-.28, .0, -.035, .035, -.01, .045, "Dark steel", .012)
        b.tube([(-.05, 0, .05), (-.12, 0, .085), (-.2, 0, .09)], .01, "Steel", 8)
    elif k == "HITCHeye":
        ring(b, (0, 0, 0), .05, .02, "Dark steel")
        b.cyl((-.32, 0, 0), (-.06, 0, 0), .03, "Dark steel", 16)
    elif k == "JACK":
        # drawn folded up: the game stands the trailer on its own invisible leg, a foot on the ground would drag along
        q = Vehicle(h.users_scene[0] if h.users_scene else bpy.context.scene).one("HITCH")
        foot = min(-.20, (world_of(q).translation.z if q else z) - .06 - z)
        b.box(-.05, .05, -.05, .05, foot + .10, .20, "Dark steel")
        b.box(-.035, .035, -.035, .035, foot + .02, foot + .12, "Steel")
        b.box(-.12, .12, -.12, .12, foot, foot + .025, "Dark steel")
        b.tube([(0, .05, -.05), (0, .12, -.05), (0, .12, -.16), (0, .17, -.16)], .01, "Steel", 8)
    elif k == "WINCH":                                       # the drum lies across, the rope comes off at the top
        b.cyl((0, -.16, 0), (0, .16, 0), .065, "Dark steel", 24)
        b.lathe([(-.145, .05), (-.145, .095), (.145, .095), (.145, .05)], "Steel", seg=24)
        for s in (-1, 1):
            b.cyl((0, s * .15, 0), (0, s * .175, 0), .14, "Dark steel", 24)
            a, e = sorted((s * .18, s * .20))
            b.prism([(-.16, -.19), (.16, -.19), (.10, .12), (-.10, .12)], a, e, "Second", .004)
        b.box(-.18, .18, -.22, .22, -.21, -.185, "Dark steel")
        b.cyl((0, .20, 0), (0, .36, 0), .075, "Second", 20, bevel=.008)
    elif k == "TIE":                                         # a plate with a ring that lies a little up
        b.box(-.05, .05, -.035, .035, -.012, 0, "Dark steel", .003)
        b.box(-.02, .02, -.03, .03, 0, .018, "Dark steel", .004)
        n, t = 18, math.radians(35)
        P = [(.042 * math.cos(2 * math.pi * q / n), .03 + .042 * math.sin(2 * math.pi * q / n)) for q in range(n + 1)]
        b.tube([(x, y * math.cos(t) - .02, .02 + y * math.sin(t)) for x, y in P], .008, "Steel", 8)
    elif k == "LAMPbeacon":
        b.cyl((0, 0, -.09), (0, 0, -.05), .075, "Black", 20)
        b.cyl((0, 0, -.05), (0, 0, .07), .06, "Lens amber", 20, r2=.05)
    elif h.ddm.role == "LAMP":                               # these look along the place's own arrow
        w, t = {"head": (.15, .085), "tail": (.13, .06), "reverse": (.06, .05), "work": (.07, .05)}[h.ddm.lamp]
        b.box(-.07, -.012, -w - .015, w + .015, -t - .015, t + .015, "Black")
        b.box(-.02, 0, -w, w, -t, t, "Lens red" if h.ddm.lamp == "tail" else "Lens white")
    elif k == "SEAT":
        b.box(-.24, .26, -.25, .25, -.17, -.05, "Black", .04)
        b.loft([[(x, y, zz) for x, y in ((a, -.24), (a + .12, -.24), (a + .12, .24), (a, .24))] for a, zz in ((-.30, -.12), (-.42, .55))], "Black")
        b.box(-.43, -.33, -.13, .13, .56, .74, "Black", .03)
        b.box(-.16, .16, -.16, .16, -.45, -.17, "Dark grey")
    elif k == "CAM":
        b.box(-.10, .02, -.045, .045, -.04, .04, "Black")
        b.cyl((.02, 0, 0), (.07, 0, 0), .03, "Dark grey", 16, r2=.045)
    elif k == "EXIT":                                        # somebody who stands there, 1.8 m tall
        b.box(-.12, .12, -.20, .20, .80 - z, 1.45 - z, "Lens amber", .05)
        for s in (-.1, .1):
            b.box(-.07, .07, s - .07, s + .07, -z, .80 - z, "Dark grey", .02)
        b.ball((0, 0, 1.64 - z), .13, "Lens amber")
    elif k == "COM":
        b.ball((0, 0, 0), .14, "Lens amber")


def build(scene, h):
    """Puts the ready model at a place and ties the two together."""
    v = Vehicle(scene)
    o = h.ddm.partner
    if o is not None and o.ddm.made != "POINT":
        untie(scene, h)
        o = None
    W = world_of(h)
    P = Matrix.Translation(W.translation) @ W.to_quaternion().to_matrix().to_4x4()
    b = Builder(NAMES.get(h.ddm.role, "Lamp %s" % h.ddm.lamp).replace("'", ""))
    model(b, h)
    part = owner(h) or v.frame
    if o is None:
        o = b.object(scene, (0, 0, 0), None)
        attach(o, part, P)
    else:
        b.write(o.data)
    if h.ddm.role in HELP:
        o.ddm.role, o.hide_render = "HELPER", True
    o.ddm.made = "POINT"
    o.data["ddm_key"] = shape(h)
    tie(h, o)
    return o


def tie(h, o):
    """The place rides on the model from now on: move one and both move."""
    W = world_of(h)
    h.ddm.partner = o
    attach(h, o, W)


def untie(scene, h):
    """Lets go of the model. One the add-on made goes away, your own stays."""
    o, W = h.ddm.partner, world_of(h)
    if o is None:
        return
    attach(h, owner(o) or Vehicle(scene).frame, W)
    h.ddm.partner = None
    if o.ddm.made == "POINT" and not any(q.ddm.partner is o for q in scene.objects):
        for c in list(o.children):                           # whatever was hung on it stays where it is
            attach(c, o.parent, world_of(c))
        bpy.data.objects.remove(o, do_unlink=True)


def spot(h, lo, hi, P):
    """Where the place sits on a model of one's own: the ball, the ring, the front of the lamp and so on."""
    c = (lo + hi) / 2
    k = shape(h)

    def part(i, front, deep):
        """The box of just the end of a long piece."""
        m = P[:, i] > hi[i] - deep if front else P[:, i] < lo[i] + deep
        a, b = P[m].min(0), P[m].max(0)
        return Vector(((a + b) / 2).tolist())
    if k == "TOWball":
        q = part(2, True, .03)
        return Vector((q.x, q.y, hi.z - .025))
    if k in ("TOWeye", "TOWpintle"):
        return part(0, False, .14) if hi.x - lo.x > .35 else c
    if h.ddm.role == "HITCH":
        return part(0, True, .14) if hi.x - lo.x > .35 else c
    if h.ddm.role == "LAMP":
        return Vector((c.x if h.ddm.lamp == "beacon" else lo.x - .01 if h.ddm.lamp in BACK else hi.x + .01, c.y, c.z))
    if k == "SEAT":
        return Vector((c.x, c.y, lo.z + min(.55, (hi.z - lo.z) * .45) + .05))
    if k == "EXIT":
        return Vector((c.x, c.y, .3))
    if k == "JACK":
        return Vector((c.x, c.y, hi.z))
    return c


def have(scene, role, lamp=""):
    return [h for h in scene.objects if h.ddm.role == role and (role != "LAMP" or h.ddm.lamp == lamp)]


def ensure(scene, role, lamp=""):
    """The place itself. Lamps come as a pair."""
    H = have(scene, role, lamp)
    if H:
        return H
    v = Vehicle(scene)
    if role in ("SEAT", "CAM", "EXIT"):
        rig.seat_set(scene)
    elif role == "COM":
        rig.com_handle(scene)
    elif role == "LAMP":
        lamp_pair(scene, lamp)
    elif role == "TIE":
        ring_rows(scene, scene.ddm.rings)
    elif role == "WINCH":
        lo, hi = rig.box_of(v.frame)
        cab = v.one("CAB")
        x = rig.box_of(cab)[0].x - .45 if cab else hi.x - 1.6 if scene.ddm.kind == "wheeled" else lo.x + (hi.x - lo.x) * .72
        rig.handle(scene, "WINCH", "WINCH_Drum", (x, 0, deck_at(v, v.frame, x)[1] + .21), v.frame)
        spread(scene)
    elif role in ("TRACK", "COUPLER", "EDGE"):
        from . import pages
        if role == "TRACK":
            pages.measure_tracks(scene)
        elif role == "COUPLER":
            pages.coupler(scene, "PLATE")
        else:
            pages.edges(scene)
    elif role == "FIFTH":
        xs = v.axles()
        x = sum(xs[1:] or xs) / max(1, len(xs[1:] or xs)) if xs else rig.box_of(v.frame)[0].x + 1.2
        rig.handle(scene, "FIFTH", "FIFTH_Plate", (x, 0, max(1.25, deck_at(v, v.frame, x)[1] + .12)), v.frame)
    else:
        check.fix(scene, role.lower())
    bpy.context.view_layer.update()
    return have(scene, role, lamp)


def deck_at(v, part, x, wide=.5):
    """(distance of the edge from the middle, height) of a flat deck near a place along the vehicle."""
    T = v.corners(part)
    if len(T):
        T = T[(T[:, :, 0].max(1) > x - wide) & (T[:, :, 0].min(1) < x + wide)]
    if not len(T):
        lo, hi = rig.box_of(part)
        return hi.y, hi.z
    P = T.reshape(-1, 3)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])       # the highest big face that looks up
    flat = (n[:, 2] > .9 * np.maximum(1e-9, np.linalg.norm(n, axis=1))) & (n[:, 2] > 1e-3)
    if not flat.any():
        return float(np.abs(P[:, 1]).max()), float(P[:, 2].max())
    T, n = T[flat], n[flat]
    z = np.round(T.mean(1)[:, 2], 2)
    area = {}
    for q, a in zip(z.tolist(), n[:, 2].tolist()):
        area[q] = area.get(q, 0) + a
    most = max(area.values())
    top = max(q for q, a in area.items() if a > most * .25)
    Q = T[np.abs(z - top) < .015].reshape(-1, 3)
    return float(np.abs(Q[:, 1]).max()), float(Q[:, 2].max())


def spots(v):
    """[(name, place, object)] where the player presses Use on foot."""
    out, s = [], v.s
    for r, n in (("HITCH", "coupling"), ("JACK", "support leg"), ("WINCH", "winch"), ("TOW", "tow point"), ("EXIT", "door")):
        o = v.one(r)
        if o is not None and (r != "JACK" or o.ddm.jack_travel):
            out.append((n, o.matrix_world.translation.copy(), o))
    R = [v.hinge(o).matrix_world.translation for o in v.role("MOVING") if o.ddm.ramp and v.hinge(o)]
    if R:
        out.append(("ramps", sum(R, Vector()) / len(R), None))
    return out


def crowded(v):
    """[(name, name, distance, distance the game needs, object, other object)]: two places too close together take the key from each other (seen in the game)."""
    S, out = spots(v), []
    far = lambda p, q: math.hypot(p.x - q.x, p.y - q.y)
    for i, (a, p, o) in enumerate(S):
        for b, q, w in S[i + 1:]:
            want = .7 if {a, b} == {"coupling", "support leg"} else (.6 if v.s.kind == "trailer" else .95) if {a, b} == {"ramps", "tow point"} else 1.15 if {a, b} == {"support leg", "winch"} else 1.05
            if far(p, q) < want:
                out.append((a, b, far(p, q), want, o, w))
    R = [v.hinge(o) for o in v.role("MOVING") if o.ddm.ramp and v.hinge(o)]
    for o in v.role("TIE"):                                  # a ring too near a ramp's hinge took its key too (game test 20 December 2026)
        t = o.matrix_world.translation
        for b, q, w in [x for x in S if x[0] != "ramps"] + [("ramps", h.matrix_world.translation, h) for h in R]:
            if far(t, q) < 1:
                out.append(("tie-down ring", b, far(t, q), 1.0, o, w))
    return out


def spread(scene):
    """Moves rings, winch, leg or door along the vehicle until every Use place has room."""
    for _ in range(40):
        bpy.context.view_layer.update()
        v = Vehicle(scene)
        C = crowded(v)
        if not C:
            return True
        order = ("TIE", "WINCH", "JACK", "EXIT")
        o = min((q for c in C for q in c[4:] if q is not None and q.ddm.role in order), key=lambda q: order.index(q.ddm.role), default=None)
        if o is None:
            return False
        part, M = owner(o) or v.frame, world_of(o)
        lo, hi = rig.box_of(part)
        n0, at = sum(o in c[4:] for c in C), M.translation.copy()
        for k in range(1, 41):
            x = at.x + .1 * ((k + 1) // 2) * (1 if k % 2 else -1)
            if not lo.x + .1 < x < hi.x - .1:
                continue
            M.translation.x = x
            if o.ddm.role in ("TIE", "WINCH"):
                y, z = deck_at(v, part, x, .3)
                M.translation.z = z + (.21 if o.ddm.role == "WINCH" else 0)
                if o.ddm.role == "TIE":
                    M.translation.y = math.copysign(y - .09, at.y)
            attach(o, o.parent, M)
            bpy.context.view_layer.update()
            if sum(o in c[4:] for c in crowded(Vehicle(scene))) == 0:
                break
        else:
            M.translation = at
            attach(o, o.parent, M)
            return False
    return False


def ring_rows(scene, n):
    """Tie-down rings along both edges of the deck, evenly spread. The old ones go."""
    for h in have(scene, "TIE"):
        untie(scene, h)
        bpy.data.objects.remove(h, do_unlink=True)
    v = Vehicle(scene)
    part = v.deck()
    lo, hi = rig.box_of(part)
    a, b = lo.x, hi.x
    cab = v.one("CAB")
    if part is v.frame and cab:
        b = min(b, rig.box_of(cab)[0].x - .5)
    elif part is v.frame and scene.ddm.kind == "trailer":    # the drawbar is narrow: only as far as the deck goes
        w = max(deck_at(v, part, a + (b - a) * q)[0] for q in (.2, .4, .6))
        while b > a + 1 and deck_at(v, part, b, .05)[0] < w * .85:
            b -= .1
    m = min(.5, (b - a) * .08)
    for k in range(n):
        x = b - m - (b - a - 2 * m) * k / max(1, n - 1)
        y, z = deck_at(v, part, x, .3)
        for s, q in ((1, "L"), (-1, "R")):
            rig.handle(scene, "TIE", "TIE_%s%d" % (q, k + 1), (x, s * (y - .09), z), part)
    spread(scene)


def lamp_pair(scene, lamp):
    f = Vehicle(scene).frame
    lo, hi = rig.box_of(f)
    back = lamp in BACK
    y = (hi.y - lo.y) * .5 * (.78 if lamp != "reverse" else .6)
    at = {"head": (hi.x + .02, y, .85), "tail": (lo.x - .03, y, .85), "reverse": (lo.x - .03, y, .85), "work": (hi.x - .4, y, hi.z), "beacon": (hi.x - .8, y, hi.z + .1)}[lamp]
    for s, q in ((1, "L"), (-1, "R")):
        h = rig.handle(scene, "LAMP", "LAMP_%s%s" % (lamp.capitalize(), q), (at[0], at[1] * s, at[2]), f, Matrix.Rotation(math.pi, 4, "Z") if back else None)
        h.ddm.lamp = lamp


def put(h, at):
    M = world_of(h)
    M.translation = at
    attach(h, h.parent, M)


def link(scene, role, lamp, objs):
    """Ties a place to objects that exist already. Returns the places."""
    objs = rig.top_of([o for o in objs if o.type in GEOMETRY and o.ddm.role in ("NONE", "CAB")], scene)
    if not objs:
        return []
    f = Vehicle(scene).frame
    for o in objs:
        if owner(o) is None:
            attach(o, f, world_of(o))
    H = ensure(scene, role, lamp)
    for h in H:
        untie(scene, h)

    def fit(h, o, side=0):
        fam = [o] + [c for c in o.children_recursive if c.ddm.role == "NONE"]
        P = rig.points_of(fam)
        at = spot(h, *rig.box_of(o), P)
        if side:
            at.y += side
        put(h, at)
        tie(h, o)
    if role == "TIE":                                        # every ring of one's own gets a place
        while len(H) < len(objs):
            n = H[0].copy()
            scene.collection.objects.link(n)
            n.ddm.partner = None
            attach(n, f, world_of(H[0]))
            H.append(n)
        for h, o in zip(H, objs):
            fit(h, o)
        for h in H[len(objs):]:
            bpy.data.objects.remove(h, do_unlink=True)
        return H[:len(objs)]
    if role != "LAMP":
        fit(H[0], objs[0])
        return H[:1]
    lo, hi = rig.box_of(objs[0])
    mid, wide = (lo.y + hi.y) / 2, hi.y - lo.y
    while len(H) < (2 if len(objs) == 1 else len(objs)):
        n = H[0].copy()
        scene.collection.objects.link(n)
        n.ddm.partner = None
        attach(n, f, world_of(H[0]))
        H.append(n)
    if len(objs) == 1 and abs(mid) > .15 and wide < 1:       # one lamp on one side: the other side gets the same one
        o = objs[0]
        c = o.copy()
        scene.collection.objects.link(c)
        M = world_of(o)
        M.translation.y -= 2 * mid
        attach(c, o.parent, M)
        objs = [o, c]
    elif len(objs) == 1 and wide >= 1:                       # one lamp bar right across: a light at both ends
        for h, s in zip(H, (1, -1)):
            fit(h, objs[0], s * wide * .4)
        return H[:2]
    for h, o in zip(H, objs):
        fit(h, o)
    for h in H[len(objs):]:
        bpy.data.objects.remove(h, do_unlink=True)
    return H[:len(objs)]


def tub(scene):
    """An open steel tub round the dump area."""
    v = Vehicle(scene)
    c, l, w, h, part = v.load_box()
    b = Builder("Tub")
    t, y = .04, w / 2
    b.box(0, l + t, -y - t, y + t, -t, 0, "Steel")
    for s in (-1, 1):
        a, e = sorted((s * y, s * (y + t)))
        b.box(0, l + t, a, e, 0, h, "Second")
    b.box(l, l + t, -y, y, 0, h, "Second")
    o = b.object(scene, (0, 0, 0), None)
    attach(o, part or v.frame, Matrix.Translation(c))
    return o


def sync(scene):
    """Ready models follow the kind of their place, and a place whose model was deleted finds back."""
    f, v = None, None
    for h in [o for o in scene.objects if o.ddm.role in NAMES or o.ddm.role == "LAMP"]:
        o = h.ddm.partner
        if h.parent is None or o is None or o.name not in scene.objects:
            if "ddm_at" in h and (h.parent is None or o is not None and h.parent is o):
                v = v or Vehicle(scene)
                f = v.frame
                if f is not None:
                    attach(h, f, world_of(f) @ ops_matrix(h["ddm_at"]))
                    h.ddm.partner = None
            if h.ddm.partner is None and "ddm_at" in h:
                del h["ddm_at"]
            continue
        if o.ddm.made == "POINT" and o.data.get("ddm_key") != shape(h):
            build(scene, h)
        v = v or Vehicle(scene)
        if v.frame is not None:
            h["ddm_at"] = [x for r in world_of(v.frame).inverted() @ world_of(h) for x in r]


def ops_matrix(a):
    return Matrix([list(a[i * 4:i * 4 + 4]) for i in range(4)])


class DDM_OT_point(ops.Vehicled, bpy.types.Operator):
    """Adds this place"""
    bl_idname = "ddm.point"
    bl_label = "Add a place"
    role: StringProperty(options={"HIDDEN"})
    lamp: StringProperty(options={"HIDDEN"})
    how: StringProperty(default="MODEL", options={"HIDDEN"})

    @classmethod
    def description(cls, context, p):
        return {"MODEL": "Puts a ready model there. It moves together with the place, and you can change its shape", "LINK": "Select something you modelled first: the place moves onto it and both stay together",
                "FREE": "Lets go of the model. Your own stays, a ready one goes away"}.get(p.how, "Selects it, or adds it if it isn't there yet")

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        sc.ddm.place = "%s %s" % (self.role, self.lamp)
        if Vehicle(sc).frame is None:
            self.report({"WARNING"}, "Mark or add the frame first")
            return {"CANCELLED"}
        if self.role == "LOAD":
            return self.load(context)
        if self.how == "LINK":
            out = link(sc, self.role, self.lamp, context.selected_objects)
            if not out:
                self.report({"WARNING"}, "Select the piece you modelled first, then press Use my selected model")
                return {"CANCELLED"}
        else:
            if self.how == "ROWS":
                ring_rows(sc, sc.ddm.rings)
                bpy.context.view_layer.update()
            out = ensure(sc, self.role, self.lamp)
            if self.how in ("MODEL", "ROWS"):
                for h in out:
                    build(sc, h)
            elif self.how == "FREE":
                for h in out:
                    untie(sc, h)
        ops.refresh(sc)
        ops.only(context, [h.ddm.partner for h in out if h.ddm.partner] + out)
        return {"FINISHED"}

    def load(self, context):
        sc = context.scene
        v = Vehicle(sc)
        if self.how == "LINK":
            o = next((o for o in [context.object] + list(context.selected_objects) if o and o.type in GEOMETRY and o.select_get()), None)
            if o is None:
                self.report({"WARNING"}, "Select the bed or tub you modelled first")
                return {"CANCELLED"}
            part = next((p for p in ops._ups(o) if v.physics(p)), None) or v.frame
            if owner(o) is None:
                attach(o, part, world_of(o))
            for b in v.role("LOAD"):
                bpy.data.objects.remove(b, do_unlink=True)
            b = rig.load_box(sc, o)
            attach(b, part, world_of(b))
        elif v.one("LOAD") is None:
            rig.load_box(sc, v.deck())
        bpy.context.view_layer.update()
        if self.how == "MODEL":
            tub(sc)
        ops.refresh(sc)
        ops.only(context, [Vehicle(sc).one("LOAD")])
        return {"FINISHED"}


def register():
    bpy.utils.register_class(DDM_OT_point)


def unregister():
    bpy.utils.unregister_class(DDM_OT_point)
