# SPDX-License-Identifier: GPL-3.0-or-later
"""Moving tracks (game 0.5.11 and later): one link the game lays all the way round, and the sprockets, idlers and rollers that turn with it.
The link is modelled once, lying on the ground: forward along +X, its inner side up. The copies seen in Blender are only shown, they are not exported."""
import math
import re

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, StringProperty
from mathutils import Matrix, Vector

from . import rules
from .model import Vehicle, up
from .shapes import Builder, attach, world_of

JOBS = (("SPROCKET", "Sprocket", "The toothed wheel that drives the track"), ("IDLER", "Idler", "The plain wheel at the other end"), ("ROLLER", "Roller", "A small wheel between them, below or above"))
KEY = {"SPROCKET": "sprocket", "IDLER": "idler", "ROLLER": "rollers"}
SHOWN = "Track (preview)"


# ---------------------------------------------------------------- where the links lie
def length(s):
    """Once round the track, in metres: two straight runs and two half circles, measured on its outer line."""
    return 4 * s.trk_xe + 2 * math.pi * s.trk_re


def count(s):
    """Links on each side: the number given, else as many as the distance between shoes asks for."""
    if s.trk_links:
        return s.trk_links
    return max(rules.TRACK_LINKS[0], min(rules.TRACK_LINKS[1], round(length(s) / s.trk_pitch))) if s.trk_pitch > 0 else 48


def spot(xe, r, d):
    """(x, z, angle about Y) of the point d metres along the track, from the front of the ground run backwards. The way it runs when the machine goes forward."""
    d %= 4 * xe + 2 * math.pi * r
    if d < 2 * xe:
        return xe - d, 0.0, 0.0
    d -= 2 * xe
    if d < math.pi * r:
        a = d / r
        return -xe - r * math.sin(a), r - r * math.cos(a), a
    d -= math.pi * r
    if d < 2 * xe:
        return -xe + d, 2 * r, math.pi
    a = (d - 2 * xe) / r
    return xe + r * math.sin(a), r + r * math.cos(a), math.pi + a


def middle(v):
    """(x, z) of the ground right under the middle of the tracks."""
    P = [o.matrix_world.translation for o in v.role("TRACK")]
    return (sum(p.x for p in P) / len(P), sum(p.z for p in P) / len(P) - v.s.trk_re) if P else (0.0, 0.0)


def laid(v, turn=0.0):
    """[(x, y, z, angle)] of every link, left track first. turn: metres the track has run."""
    s = v.s
    n, L = count(s), length(s)
    if L <= 0 or s.trk_xe <= 0 or s.trk_re <= 0:
        return []
    x0, z0 = middle(v)
    out = []
    for y in (s.trk_yc, -s.trk_yc):
        for i in range(n):
            x, z, a = spot(s.trk_xe, s.trk_re, L * i / n + turn)
            out.append((x0 + x, y, z0 + z, a))
    return out


def box_of(v, o):
    P = v.points(o)
    if not len(P):
        p = o.matrix_world.translation
        return p.copy(), p.copy()
    return Vector(P.min(0).tolist()), Vector(P.max(0).tolist())


def link_matrix(v, o):
    """The link's zero point: the middle of its underside, unless the opened mod had its own."""
    if o.ddm.link_fixed:
        return Matrix.Translation(o.matrix_world.translation) @ o.matrix_world.to_quaternion().to_matrix().to_4x4()
    lo, hi = box_of(v, o)
    return Matrix.Translation(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))


def triangles(v, o):
    return len(v.corners(o))


# ---------------------------------------------------------------- the copies on screen
def _tree(obj, detail, back):
    """Geometry nodes that put the link on every point of the preview."""
    name = "Track links"
    g = next((m.node_group for m in obj.modifiers if m.type == "NODES" and m.node_group is not None), None)
    if g is None:
        g = bpy.data.node_groups.new(name, "GeometryNodeTree")
        g.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        obj.modifiers.new(name, "NODES").node_group = g
    key = "|".join([o.name for o in detail])
    if g.get("ddm_key") != key:
        N, L = g.nodes, g.links
        N.clear()
        a, z = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
        put, join, turn = N.new("GeometryNodeInstanceOnPoints"), N.new("GeometryNodeJoinGeometry"), N.new("GeometryNodeInputNamedAttribute")
        turn.data_type, turn.inputs[0].default_value = "FLOAT_VECTOR", "ddm_turn"
        for i, o in enumerate(detail):
            q, t = N.new("GeometryNodeObjectInfo"), N.new("GeometryNodeTransform")
            q.transform_space, q.inputs[0].default_value, t.name = "ORIGINAL", o, "place%d" % i
            L.new(q.outputs["Geometry"], t.inputs[0])
            L.new(t.outputs[0], join.inputs[0])
        L.new(a.outputs[0], put.inputs["Points"])
        L.new(join.outputs[0], put.inputs["Instance"])
        L.new(turn.outputs[0], put.inputs["Rotation"])
        L.new(put.outputs[0], z.inputs[0])
        g["ddm_key"] = key
    for i, o in enumerate(detail):
        p, q, k = (back @ o.matrix_world).decompose()
        t = g.nodes["place%d" % i]
        for sock, x in (("Translation", p), ("Rotation", q.to_euler()), ("Scale", k)):
            if max(abs(b - c) for b, c in zip(t.inputs[sock].default_value, x)) > 1e-6:
                t.inputs[sock].default_value = x


def shown(scene):
    return next((o for o in scene.objects if o.get("ddm_belt")), None)


def lay(scene, turn=0.0, v=None):
    """Shows the track: a copy of the link at every place. turn: metres it has run."""
    v = v or Vehicle(scene)
    s, o, link = scene.ddm, shown(scene), v.one("TRACKLINK")
    P = laid(v, turn) if s.kind == "tracked" and link is not None and v.frame is not None else []
    if not P or len(P) > 2 * rules.TRACK_LINKS[1]:
        if o is not None:
            g, me = [m.node_group for m in o.modifiers if m.type == "NODES"], o.data
            bpy.data.objects.remove(o, do_unlink=True)
            for d, q in [(bpy.data.meshes, me)] + [(bpy.data.node_groups, x) for x in g if x is not None]:
                if q.users == 0:
                    d.remove(q)
        return None
    if o is None:
        o = bpy.data.objects.new(SHOWN, bpy.data.meshes.new(SHOWN))
        scene.collection.objects.link(o)
        o["ddm_belt"] = 1
        o.ddm.role, o.hide_select, o.hide_render = "HELPER", True, True
        attach(o, v.frame, Matrix.Identity(4))
    me = o.data
    if len(me.vertices) != len(P):
        me.clear_geometry()
        me.vertices.add(len(P))
    if "ddm_turn" not in me.attributes:
        me.attributes.new("ddm_turn", "FLOAT_VECTOR", "POINT")
    A = np.array(P, "f4")
    now = np.empty(len(P) * 3, "f4")
    me.vertices.foreach_get("co", now)
    R = np.zeros((len(P), 3), "f4")
    R[:, 1] = A[:, 3]
    old = np.empty(len(P) * 3, "f4")
    me.attributes["ddm_turn"].data.foreach_get("vector", old)
    if np.abs(now - A[:, :3].reshape(-1)).max() > 1e-6 or np.abs(old - R.reshape(-1)).max() > 1e-6:
        me.vertices.foreach_set("co", A[:, :3].reshape(-1))
        me.attributes["ddm_turn"].data.foreach_set("vector", R.reshape(-1))
        me.update()
    _tree(o, v.details(link), link_matrix(v, link).inverted())
    if max(abs(a - b) for p, q in zip(world_of(o), Matrix.Identity(4)) for a, b in zip(p, q)) > 1e-5 or o.parent is not v.frame:
        attach(o, v.frame, Matrix.Identity(4))
    return o


def wheel_radius(v, o):
    lo, hi = box_of(v, o)
    return max(.02, max(hi.x - lo.x, hi.z - lo.z) / 2)


def axle(o):
    """The middle a sprocket, idler or roller turns round."""
    return o.matrix_world @ Vector(o.ddm.center)


# ---------------------------------------------------------------- reading and writing the sheet
def take(scene, q, named):
    s, t = scene.ddm, q.get("tracks") if isinstance(q.get("tracks"), dict) else {}
    n = t.get("link_count")
    s.trk_links = n if isinstance(n, int) and not isinstance(n, bool) and 0 < n <= 400 else 0
    s.trk_shoe = t.get("default_shoe") is not False


def jobs(q):
    """{body: job} a sheet gives the wheels of its tracks."""
    t = q.get("tracks") if isinstance(q.get("tracks"), dict) else {}
    return {n: j for j, k in KEY.items() for n in (t.get(k) if isinstance(t.get(k), list) else ()) if isinstance(n, str)}


def write(v, top, old, in_order):
    """The link and the turning wheels in the sheet's "tracks"."""
    s, link = v.s, v.one("TRACKLINK")
    for k in ("link_mesh", "link_count", *KEY.values()):
        top.pop(k, None)
    if link is not None:
        top["link_mesh"], top["link_count"] = v.tag(link), count(s)
        for j, k in KEY.items():
            names = [v.tag(o) for o in v.role("TRACKWHEEL") if o.ddm.track_job == j]
            if names:
                top[k] = in_order(names, old.get(k))
    if not s.trk_shoe:
        top["default_shoe"] = False
    elif old.get("default_shoe") is not True:
        top.pop("default_shoe", None)


# ---------------------------------------------------------------- what is wrong
def standing(v):
    """Belts that are only modelled: they stand still while the machine drives."""
    from . import pages
    return [o for o in pages.track_meshes(v) if o.ddm.role != "FRAME" and not o.hide_render and not o.get("ddm_beam")]


def most_pull(v):
    """kN the game lets the tracks pull at most: 1.2 times the weight."""
    return 1.2 * v.mass() * 9.81 / 1000


def check(v, stop, warn, tip):
    s, links, wheels = v.s, v.role("TRACKLINK"), v.role("TRACKWHEEL")
    if len(links) > 1:
        stop("There are %d track links. The game lays one, all the way round." % len(links), "detail", "Make \"%s\" a detail" % links[1].name, links[1])
    if links:
        o = links[0]
        t, n, gap = triangles(v, o), count(s), length(s) / max(1, count(s))
        lo, hi = box_of(v, o)
        if not t:
            stop("The track link \"%s\" has no shape." % o.name, target=o)
        elif t > rules.LINK_TRIS:
            stop("The track link has %d triangles, the game takes %d. It is drawn %d times, so keep it simple." % (t, rules.LINK_TRIS, 2 * n), target=o)
        if not rules.TRACK_LINKS[0] <= n <= rules.TRACK_LINKS[1]:
            stop("%d links on each side, the game takes %d to %d." % (n, *rules.TRACK_LINKS), "linkcount", "Work it out", o)
        elif t and hi.x - lo.x < gap * .8:
            warn("The links are %.0f cm long but lie %.0f cm apart, so you see gaps. More links close them." % ((hi.x - lo.x) * 100, gap * 100), "linkcount", "Work it out", o)
        elif t and hi.x - lo.x > gap * 1.8:
            warn("The links are %.0f cm long but lie only %.0f cm apart, so they stick deep in each other." % ((hi.x - lo.x) * 100, gap * 100), "linkcount", "Work it out", o)
        if t and hi.y - lo.y < hi.x - lo.x:
            warn("The track link is longer than it is wide. It should lie across the way the machine drives.", target=o)
        old = standing(v)
        if old:
            warn("\"%s\" is a track that stands still, and the moving one runs in the same place." % old[0].name, "beltaside", "Set the old one aside", old[0])
        for j, t_ in (("SPROCKET", "sprocket"), ("IDLER", "idler")):
            if not any(o.ddm.track_job == j for o in wheels):
                tip("No %s turns with the track yet. Mark it as a track wheel, or leave it standing." % t_, target=o)
    elif wheels:
        warn("\"%s\" only turns with a moving track, and there is no track link yet." % wheels[0].name, "makebelt", "Make a moving track", wheels[0])
    elif s.trk_xe and s.trk_re and s.trk_pitch:
        if standing(v):
            tip("The tracks are modelled in one piece, so they stand still while it drives. A moving track runs round.", "makebelt", "Make a moving track", standing(v)[0])
        elif s.trk_shoe:
            tip("There is no track in the model. The game lays plain dark shoes of its own.", "makebelt", "Make a moving track")
        else:
            warn("There is no track in the model, and the game's own shoes are switched off.", "makebelt", "Make a moving track")
    if s.trk_xe and s.trk_re:
        x0, z0 = middle(v)
        for o in wheels:
            p, r = axle(o), wheel_radius(v, o)
            if abs(p.x - x0) > s.trk_xe + s.trk_re or not z0 - .02 <= p.z <= z0 + 2 * s.trk_re + .02:
                warn("The track wheel \"%s\" sits outside the track." % o.name, target=o)
            elif abs(p.z - z0 - s.trk_re) + r > s.trk_re + .03 and o.ddm.track_job != "ROLLER":
                warn("\"%s\" is bigger than its track, it would stick out through the links." % o.name, target=o)
    if s.trk_pull_kn > most_pull(v) + .5:
        tip("The tracks pull %.0f kN, but the game never lets them pull more than 1.2 times the machine's weight: %.0f kN here." % (s.trk_pull_kn, most_pull(v)), "trackpull", "Set %.0f kN" % most_pull(v))
    top = turntable(v)
    cam = v.one("CAM")
    if top is not None and cam is not None and top not in up(cam):
        tip("The driver's view doesn't turn with \"%s\". Hang the camera, the seat and the cab on it." % top.name, "viewturns", "Let it turn along", cam)


def turntable(v):
    """The upper body that turns on the undercarriage, or None."""
    for o in v.role("MOVING"):
        h = v.hinge(o)
        if h is not None and h.ddm.axis == "z" and v.parent_part(o) is v.frame and (h.ddm.all_round or h.ddm.motor or h.ddm.hi - h.ddm.lo > 170):
            return o
    return None


def seat_of(v, o):
    """What a new part of a tracked machine hangs on: the turning upper body when it sits up there, else the frame."""
    top = turntable(v) if v.s.kind == "tracked" else None
    if top is None or top is o or top in up(o):
        return v.frame
    from . import rig
    lo, hi = rig.box_of(o)
    return top if (lo.z + hi.z) / 2 > v.hinge(top).matrix_world.translation.z else v.frame


def aside(scene, obs):
    """Takes the old belts out of the vehicle without deleting anything: hidden, and not exported."""
    vl = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
    for o in obs:
        o.hide_render = True
        if o.name in vl.objects:
            o.hide_set(True, view_layer=vl)


# ---------------------------------------------------------------- ready made
def link_mesh(b, w, p, t, rubber):
    """One link, lying on the ground round x = 0: width w, length p, thickness t."""
    h = w / 2
    if rubber:
        b.box(-p * .52, p * .52, -h, h, t * .30, t * .74, "Rubber", 0)
        for y0, y1, x in ((-h, -.03 * w, -.16), (.03 * w, h, .16)):          # the lugs, staggered left and right
            b.prism([(p * (x - .20), 0), (p * (x + .20), 0), (p * (x + .27), t * .32), (p * (x - .27), t * .32)], y0, y1, "Rubber", 0)
        for s in (-1, 1):                                    # guides on the inside, the wheels run between them
            y = s * w * .17
            b.prism([(-p * .26, t * .72), (p * .26, t * .72), (p * .14, t * 1.15), (-p * .14, t * 1.15)], y - w * .035, y + w * .035, "Rubber", 0)
        return
    b.box(-p * .47, p * .49, -h, h, t * .24, t * .40, "Dark steel", 0)
    b.prism([(p * .30, 0), (p * .40, 0), (p * .45, t * .26), (p * .25, t * .26)], -h, h, "Steel", 0)                             # the bar that bites
    b.prism([(-p * .16, t * .10), (-p * .08, t * .10), (-p * .05, t * .26), (-p * .19, t * .26)], -h, h, "Dark steel", 0)
    for s in (-1, 1):                                        # chain: two side bars, wider at the back so the next link fits in
        y, e = s * w * .115, w * .022
        b.prism([(-p * .58, t * .40), (p * .02, t * .40), (p * .02, t), (-p * .50, t), (-p * .58, t * .86)], y + s * e * 1.1 - e, y + s * e * 1.1 + e, "Dark steel", 0)
        b.prism([(-p * .02, t * .40), (p * .56, t * .40), (p * .56, t * .86), (p * .48, t), (-p * .02, t)], y - e, y + e, "Dark steel", 0)
        for x in (-p * .22, p * .16):                        # bolts
            b.cyl((x, s * w * .28, t * .39), (x, s * w * .28, t * .50), min(.014, p * .10), "Steel", 6)
    b.cyl((p * .46, -w * .175, t * .68), (p * .46, w * .175, t * .68), t * .15, "Steel", 8)                                    # bushing


def disc(b, c, r, y0, y1, m, seg=36, rim=.0):
    b.cyl((c[0], y0, c[2]), (c[0], y1, c[2]), r, m, seg, bevel=rim)


def end_wheel(b, x, y, z, r, w, side, teeth=0, tooth=.0):
    """Sprocket (teeth) or idler of one track. side: 1 left, -1 right."""
    f = w * .30
    if teeth:
        disc(b, (x, 0, z), r * .97, y - w * .05, y + w * .05, "Dark steel", 48)
        for k in range(teeth):
            a, e = 2 * math.pi * k / teeth, math.pi / teeth
            P = [(x + math.cos(a + q * e) * rr, z + math.sin(a + q * e) * rr) for q, rr in ((-.62, r * .95), (-.24, r + tooth), (.24, r + tooth), (.62, r * .95))]
            b.prism(P, y - w * .045, y + w * .045, "Steel", 0)
        disc(b, (x, 0, z), r * .55, y - f, y + f, "Second", 32, .012)
    else:
        for s in (-1, 1):
            a, e = sorted((y + s * w * .05, y + s * w * .16))
            disc(b, (x, 0, z), r, a, e, "Dark steel", 44, .008)
        disc(b, (x, 0, z), r * .80, y - w * .06, y + w * .06, "Dark grey", 32)
        disc(b, (x, 0, z), r * .42, y - f, y + f, "Second", 28, .012)
    out = y + side * f
    disc(b, (x, 0, z), r * .26, min(out, out + side * .03), max(out, out + side * .03), "Dark steel", 20, .006)
    for k in range(8):                                       # hub bolts show that it turns
        a = 2 * math.pi * k / 8
        q, m = (x + math.cos(a) * r * .34, z + math.sin(a) * r * .34), out + side * .012
        b.cyl((q[0], min(out - side * .002, m), q[1]), (q[0], max(out - side * .002, m), q[1]), r * .035, "Steel", 6)


def parts_left(v):
    return rules.MAX_BODIES - len(v.parts())


def make(scene, c, rubber=False, wheels=True, rollers=True, beams=True):
    """A link, sprockets, idlers, rollers and the track frames, from the numbers of the tracks. Returns what was made."""
    bpy.context.view_layer.update()
    s, v = scene.ddm, Vehicle(scene)
    f = v.frame
    w, r, t, xe, yc = s.trk_width, s.trk_re, s.trk_belt or .08, s.trk_xe, s.trk_yc
    x0, z0 = middle(v)
    p = length(s) / count(s)
    ri = r - t
    out = []
    for o in v.role("TRACKLINK") + (v.role("TRACKWHEEL") if wheels else []):       # made anew: the old ones become plain details, set aside
        o.ddm.role = "NONE"
        aside(scene, [o])

    def add(b, name, role, at, job=None):
        o = b.object(scene, at, f)
        o.name = name
        o.ddm.role = role
        if job:
            o.ddm.track_job = job
        out.append(o)
        return o
    b = Builder("Track link", *c)
    link_mesh(b, w, p, t, rubber)
    o = add(b, "Track link", "TRACKLINK", (0, 0, 0))
    room = parts_left(Vehicle(scene))
    if wheels and room >= 4:
        teeth = max(9, round(2 * math.pi * ri / p))
        for job, name, x in (("SPROCKET", "Sprocket ", -xe), ("IDLER", "Idler ", xe)):
            for side, q in ((1, "L"), (-1, "R")):
                b = Builder(name + q, *c)
                end_wheel(b, x0 + x, side * yc, z0 + r, ri, w, side, teeth if job == "SPROCKET" else 0, t * .55)
                add(b, name + q, "TRACKWHEEL", (x0 + x, side * yc, z0 + r), job)
        room -= 4
    rr = min(s.trk_roller_r or r * .3, ri * .6)
    xs = sorted((x for x in floats(s.trk_rollers) if abs(x) < xe), reverse=True)
    still = Builder("Track frames", *c)
    for k, x in enumerate(xs):                               # one part for the left and the right roller: 24 parts are soon used up
        turns = rollers and wheels and room > 0
        b = Builder("Roller %d" % (k + 1), *c) if turns else still
        z = z0 + t + rr
        for side in (1, -1):
            y = side * yc
            for q in (-1, 1):
                a, e = sorted((y + q * w * .07, y + q * w * .20))
                disc(b, (x0 + x, 0, z), rr, a, e, "Dark steel", 20, .004)
            disc(b, (x0 + x, 0, z), rr * .55, y - w * .27, y + w * .27, "Steel", 14)
        if turns:
            add(b, "Roller %d" % (k + 1), "TRACKWHEEL", (x0 + x, 0, z), "ROLLER")
            room -= 1
    if beams:
        z1, z2 = z0 + t + rr * 1.15, z0 + 2 * r - t * 1.35
        for side in (1, -1):
            y, h = side * yc, w * .24
            e = max(.15, xe - ri * .55)
            still.prism([(x0 - e, z0 + r - .10 * r), (x0 - e + .12, z1), (x0 + e - .12, z1), (x0 + e, z0 + r - .10 * r), (x0 + e, z0 + r + .22 * r), (x0 + e * .72, z2 - .04), (x0 - e * .72, z2 - .04), (x0 - e, z0 + r + .22 * r)],
                        y - h, y + h, "Dark grey", .012)
            for q in (-1, 1):                                # the forks that hold the idler
                a, g = sorted((y + q * w * .315, y + q * w * .375))
                still.box(x0 + e * .55, x0 + xe + ri * .16, a, g, z0 + r - .14 * r, z0 + r + .14 * r, "Dark grey", .006)
                a, g = sorted((y + q * w * .20, y + q * w * .375))
                still.box(x0 + e * .55, x0 + e * .55 + .10, a, g, z0 + r - .14 * r, z0 + r + .14 * r, "Dark grey", .006)
    if len(still.bm.faces):
        o = still.object(scene, (0, 0, 0), f)
        o.name = "Undercarriage beams"
        o["ddm_beam"] = 1
        out.append(o)
    bpy.context.view_layer.update()
    return out


def floats(text):
    from . import kit9
    return kit9.floats(text)


def paints(v):
    """The two main colours for new pieces: what the frame has."""
    for o in v.details(v.frame) if v.frame else ():
        for q in o.material_slots:
            m = q.material
            if m is not None and re.sub(r"\.\d+$", "", m.name) in rules.COLOUR:
                n = re.sub(r"\.\d+$", "", m.name)
                if n not in ("Dark grey", "Dark steel", "Black", "Rubber", "Steel"):
                    return (n, rules.COLOUR[n]), (n, rules.COLOUR[n])
    return ("Dark steel", rules.COLOUR["Dark steel"]), ("Dark grey", rules.COLOUR["Dark grey"])


def ready(s):
    return s.kind == "tracked" and s.trk_xe > 0 and s.trk_re > 0 and s.trk_width > 0 and s.trk_yc > 0


def guess_job(v, o):
    """Sprocket, idler or roller, from its name, else from where it sits: the sprocket is usually at the back."""
    n = o.name.lower()
    for j, w in (("SPROCKET", "sprocket|drive"), ("IDLER", "idler"), ("ROLLER", "roller|bogie|carrier|support")):
        if re.search(w, n):
            return j
    lo, hi = box_of(v, o)
    x0, z0 = middle(v)
    c = (lo + hi) / 2
    if hi.z - lo.z > v.s.trk_re * .9 and abs(abs(c.x - x0) - v.s.trk_xe) < v.s.trk_re * .6:
        return "SPROCKET" if c.x < x0 else "IDLER"
    return "ROLLER"


def mark_wheel(scene, o):
    """Finds the axle, so it turns round its own middle."""
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    lo, hi = box_of(v, o)
    o.ddm.center = world_of(o).inverted() @ ((lo + hi) / 2)
    o.ddm.track_job = guess_job(v, o)


# ---------------------------------------------------------------- the page
def panel(l, context):
    from . import ui
    sc = context.scene
    s, v = sc.ddm, Vehicle(sc)
    c = ui.fold(l, "ddm_belt", "Moving track")
    if not c:
        return
    link, wheels = v.one("TRACKLINK"), v.role("TRACKWHEEL")
    if link is None:
        ui.wrap(c, "The game lays one link all the way round and runs it as the machine drives. Take a ready one, or model your own link.", context, "INFO", 8)
        q = c.column()
        q.scale_y = 1.3
        q.enabled = ready(s)
        q.operator("ddm.belt_make", icon="MOD_ARRAY")
        if not ready(s):
            ui.wrap(c, "First the numbers: press Measure from the model.", context, "ERROR", 8)
        c.operator("ddm.mark", text="The selected piece is my link", icon="LINKED").role = "TRACKLINK"
        c.prop(s, "trk_shoe")
        return
    t, n = triangles(v, link), count(s)
    c.operator("ddm.goto", text="\"%s\", %d of %d triangles" % (link.name, t, rules.LINK_TRIS), icon="MOD_ARRAY", depress=context.object is link).target = link.name
    ui.wrap(c, "Change this one link and all the others follow. It lies flat: forward is forward, its inner side up.", context, "INFO", 8)
    q = c.column(align=True)
    q.prop(s, "trk_links", text="Links on each side" if s.trk_links else "Links on each side (0: %d)" % n)
    q.label(text="%.1f cm apart, %.2f m round" % (length(s) / n * 100, length(s)))
    q = c.column(align=True)
    q.prop(s, "pose_roll", text="Run the track", slider=True)
    q.prop(s, "trk_show")
    c.label(text="Wheels that turn with it: %d" % len(wheels))
    q = c.column(align=True)
    for o in wheels:
        r = q.row(align=True)
        r.operator("ddm.goto", text=o.name, depress=context.object is o).target = o.name
        r.prop(o.ddm, "track_job", text="")
    c.operator("ddm.mark", text="The selected piece turns too", icon="MESH_CIRCLE").role = "TRACKWHEEL"
    left = parts_left(v)
    ui.wrap(c, "%d of %d parts used. The link and every turning wheel count as one each. Left and right roller can be one piece." % (rules.MAX_BODIES - left, rules.MAX_BODIES), context, "INFO" if left >= 0 else "ERROR", 8)
    c.operator("ddm.belt_make", text="Make it again", icon="FILE_REFRESH")
    if standing(v):
        c.operator("ddm.belt_aside", icon="HIDE_ON")


class Ready:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.scene.ddm.active and not context.scene.ddm.playtest


class DDM_OT_belt_make(Ready, bpy.types.Operator):
    """Makes one link and lays it round, with sprockets, idlers and rollers that turn"""
    bl_idname = "ddm.belt_make"
    bl_label = "Make a moving track"
    style: EnumProperty(name="Links", items=[("STEEL", "Steel shoes", "Excavators and dumpers: steel plates on a chain"), ("RUBBER", "Rubber track", "Compact loaders and small machines")])
    wheels: BoolProperty(name="Sprockets and idlers", default=True)
    rollers: BoolProperty(name="Rollers turn too", description="As many as fit into the 24 parts a machine may have. The others stand still", default=True)
    beams: BoolProperty(name="Track frames", description="The beam between the wheels of each track", default=True)
    clear: BoolProperty(name="Set the old track aside", description="Pieces with \"track\" or \"belt\" in their name are hidden and no longer exported. Nothing is deleted", default=True)

    @classmethod
    def poll(cls, context):
        return Ready.poll.__func__(cls, context) and ready(context.scene.ddm)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Make it")

    def draw(self, context):
        c = self.layout.column()
        c.prop(self, "style", expand=True)
        c.prop(self, "wheels")
        r = c.row()
        r.enabled = self.wheels
        r.prop(self, "rollers")
        c.prop(self, "beams")
        old = standing(Vehicle(context.scene))
        if old:
            c.prop(self, "clear", text="Set the old track aside (%s%s)" % (old[0].name, " and %d more" % (len(old) - 1) if len(old) > 1 else ""))

    def execute(self, context):
        from . import moving, ops
        sc = context.scene
        moving.rest(sc)
        v = Vehicle(sc)
        if v.frame is None:
            self.report({"WARNING"}, "Mark the frame first")
            return {"CANCELLED"}
        if self.clear:
            aside(sc, standing(v))
        old = [o for o in sc.objects if o.get("ddm_beam") and not o.hide_render]
        if self.beams:
            aside(sc, old)
        out = make(sc, paints(v), self.style == "RUBBER", self.wheels, self.rollers, self.beams)
        ops.refresh(sc)
        ops.only(context, out[:1])
        self.report({"INFO"}, "The track is laid: %d links on each side. Pull \"Run the track\" to see it move" % count(sc.ddm))
        return {"FINISHED"}


class DDM_OT_belt_aside(Ready, bpy.types.Operator):
    """Hides the track that is modelled in one piece. It isn't exported any more, but nothing is deleted"""
    bl_idname = "ddm.belt_aside"
    bl_label = "Set the old track aside"

    def execute(self, context):
        from . import ops
        old = standing(Vehicle(context.scene))
        aside(context.scene, old)
        ops.refresh(context.scene)
        self.report({"INFO"}, "%d pieces hidden and no longer exported" % len(old))
        return {"FINISHED"}


class DDM_OT_turntable(Ready, bpy.types.Operator):
    """The selected pieces become an upper body that turns all the way round on the undercarriage. What stands on it turns along"""
    bl_idname = "ddm.turntable"
    bl_label = "This turns all the way round"
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        from . import moving, ops, rig
        sc = context.scene
        moving.rest(sc)
        v = Vehicle(sc)
        obs = [o for o in context.selected_objects if o.type == "MESH"]
        if v.frame is None or not obs or v.frame in obs:
            self.report({"WARNING"}, "Mark the undercarriage as the frame, then select the upper body")
            return {"CANCELLED"}
        a = context.active_object
        o = a if a in obs and a.ddm.role == "MOVING" else rig.mark(sc, obs, "MOVING", a)[0]
        spin(sc, o)
        ops.refresh(sc)
        ops.only(context, [o])
        self.report({"INFO"}, "\"%s\" turns all the way round on the lever \"swing\"" % o.name)
        return {"FINISHED"}


def spin(scene, o):
    """An upright hinge in the middle of the undercarriage, a slewing motor, and everything that stands on the part goes along."""
    from . import rig
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    lo, hi = rig.box_of(o)
    x = middle(v)[0] if v.role("TRACK") else (lo.x + hi.x) / 2
    rig.unhinge(scene, o)
    h = rig.hinge(scene, o, Vector((x, 0, lo.z)), -180, 180, "z", "PIN_Swing").ddm
    h.all_round, h.motor, h.motor_lever, h.motor_speed = True, True, "swing", 40
    h.motor_nm, h.motor_flow = round(max(8000, o.ddm.mass * 7), -3), .0008
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    for q in list(v.frame.children):
        if q is o or q.ddm.role not in ("CAB", "BED", "MOVING", "SEAT", "CAM", "LAMP", "LOAD"):
            continue
        z = q.matrix_world.translation.z if q.type == "EMPTY" else sum(p.z for p in rig.box_of(q)) / 2
        if z > lo.z + .02:
            attach(q, o, world_of(q))
            for g in [g for g in v.role("HINGE") if g.ddm.target is q]:
                attach(g, o, world_of(g))
    bpy.context.view_layer.update()


CLASSES = (DDM_OT_belt_make, DDM_OT_belt_aside, DDM_OT_turntable)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
