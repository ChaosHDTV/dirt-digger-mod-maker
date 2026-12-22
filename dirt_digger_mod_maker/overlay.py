# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hinges, cylinders, wheels and the centre of weight over the 3D view, with names."""
import math

import bpy
from mathutils import Matrix, Vector

from . import blockedit, keys, moving, solid, tint, view
from . import axles
from .model import Vehicle, axis_of, column, middle, turn, wheel_centre
from .props import ROLES

ROLE = {a: b for a, b, _ in ROLES}
ORANGE, BLUE, GREEN, GREY, YELLOW, RED, WHITE, DARK = (1, .50, .05, 1), (.25, .65, 1, 1), (.30, .95, .40, 1), (.75, .75, .75, .8), (1, .85, .15, 1), (1, .25, .2, 1), (1, 1, 1, 1), (.05, .06, .08, .85)
_handles = []


def focus_of(v):
    """The wheels that are shown with everything: the axle that was clicked, in step 4 else the one open in the menu."""
    W = v.wheels()
    P = [w for w in W if w.select_get()]
    if P:
        return {q for w in P for q in v.axle_of(w)}
    if v.s.step != "WHEELS" or not W:
        return set()
    xs = v.axles()
    x = xs[min(v.s.axle, len(xs) - 1)]
    return {w for w in W if abs(wheel_centre(w).x - x) <= .25}


ZONE = {"ok": GREEN, "warn": RED, "info": BLUE}


def outline(z):
    """The line pieces (two points each) that draw one item of zones.zones."""
    if z["shape"] == "disc" and z["radius"] > 0:
        c, r = z["centre"], z["radius"]
        P = [Vector((c.x + r * math.cos(k * math.pi / 20), c.y + r * math.sin(k * math.pi / 20), c.z)) for k in range(41)]
    else:
        P = z["points"]
    return [p for a, b in zip(P, P[1:]) for p in (a, b)]


def shown(scene, v, on, picked):
    """The items of zones.zones to draw: all of them in step 6, the ramps in step 3, and the ones of whatever is selected."""
    s = scene.ddm
    if not getattr(s, "show_zones", True) or s.mod != "VEHICLE" or s.playtest:
        return []
    some = s.step == "PLACES" and "PLACE" in on or s.step == "MOVE" and "HINGE" in on
    hot = v.role("HITCH", "JACK", "WINCH", "TOW", "EXIT", "TIE", "HINGE") + [o for o in v.role("MOVING") if o.ddm.ramp]
    if not some and not any(picked(o) for o in hot):
        return []
    from . import zones
    return [z for z in zones.zones(scene, v) if some and (s.step == "PLACES" or z["kind"] == "ramp") or any(picked(o) for o in z["objects"])]


def lines(scene):
    """([(colour, thickness, [points, two per line])], [([points, the nearest one is used], text, colour, [what a click on it selects, one for each point])]): what the step needs, and what is selected."""
    v, L, T = Vehicle(scene), [], []
    on = view.layers(scene)
    if scene.ddm.mod == "PAINT":
        from . import livery
        if scene.ddm.step == "STICKERS":
            for at, t, i, o in livery.spots(scene):
                T.append((at, t, ORANGE if i == livery.current(scene).sticker else WHITE, [o]))
        return L, T
    if scene.ddm.mod == "BLOCKS":
        from . import blocks
        if "SOLID" in on and scene.ddm.step != "START":
            T += solid.names(v)
        if "NAME" in on:
            for o in blocks.pieces(scene):
                a, b, h = blocks.size(o)
                p = blocks.base(o)
                T.append(([p + Vector((0, 0, h))], "%s: %.2f x %.2f x %.2f m, %s" % (o.ddm.piece.title, a, b, h, "%.1f t" % (blocks.mass(o) / 1000) if blocks.mass(o) >= 1000 else "%.0f kg" % blocks.mass(o)), WHITE, [o]))
                if o.select_get():                           # its zero point, and which way its length runs
                    L.append((GREEN, 3, [p, p + Vector((.5, 0, 0)), p + Vector((.5, 0, 0)), p + Vector((.4, .06, 0)), p + Vector((.5, 0, 0)), p + Vector((.4, -.06, 0))]))
                    L.append((GREEN, 3, [p - Vector((0, .15, 0)), p + Vector((0, .15, 0))]))
        return L, T
    picked = lambda *obs: any(o is not None and not o.hide_get() and o.select_get() for o in obs)
    if "SOLID" in on and scene.ddm.step != "START":
        T += solid.names(v)
    for p, (o, at) in moving.held(v).items():
        L.append((RED, 5, [at + Vector((math.cos(k * math.pi / 12), math.sin(k * math.pi / 12) * q, math.sin(k * math.pi / 12) * (1 - q))) * .16 for q in (0, 1) for j in range(24) for k in (j, j + 1)]))
        T.append(([at], "\"%s\" stops \"%s\"" % (o.name, p.name), RED, [o]))
    if "NAME" in on:
        q = v.bed()
        if q and q.ddm.fixed:
            T.append(([middle(q)], "%s: fixed bed" % q.name, WHITE, [q]))
        for q in v.role("FRAME", "BED", "GATE", "MOVING"):
            job = ROLE[q.ddm.role].lower()
            T.append(([middle(q)], q.name if q.name.lower() == job else "%s: %s" % (q.name, job), WHITE, [q]))
    now = moving.angles(v) if scene.ddm.posing else {}
    for h in v.role("HINGE"):
        p, part = h.matrix_world.translation, h.ddm.target
        if part is None or "HINGE" not in on and not picked(h):
            continue
        ax = axis_of(h)
        L.append((ORANGE, 3, [p - ax * .75, p + ax * .75]))
        r = middle(part) - p
        r -= ax * r.dot(ax)
        if r.length < .05:
            r = ax.orthogonal()
        r *= min(1.0, 1.6 / r.length)
        if now.get(part):
            r = Matrix.Rotation(math.radians(-now[part]), 3, ax) @ r
        n = 24
        arc = [p + Matrix.Rotation(math.radians(h.ddm.lo + (h.ddm.hi - h.ddm.lo) * k / n), 3, ax) @ r for k in range(n + 1)]
        pts = [p, arc[0], p, arc[-1]]
        for a, b in zip(arc, arc[1:]):
            pts += [a, b]
        L.append((ORANGE, 1.5, pts))
        if now.get(part):
            L.append((YELLOW, 3, [p, p + Matrix.Rotation(math.radians(now[part]), 3, ax) @ r]))
        T.append(([p + ax * .78], "%s at %.0f°" % (part.name, abs(now[part])) if now.get(part) else "Hinge %s: %g° to %g°" % (part.name, round(h.ddm.lo, 1), round(h.ddm.hi, 1)), ORANGE, [h]))
    shut = {r.a: r.closed for r in moving.rams(v)} if now else {}                       # worked out where everything belongs
    said = keys.for_scene(scene, v)[1] if v.role("RAM_A") else {}
    for a in v.role("RAM_A"):
        b = a.ddm.partner
        if b is None or "RAM" not in on and not picked(a, b):
            continue
        p, q = a.matrix_world.translation, b.matrix_world.translation
        bad = a.ddm.why or a.ddm.held
        if bad or not any(tint.ends(v, a)):                  # else its own tube and rod are coloured
            L.append((RED if bad else BLUE, 6 if a.ddm.why else 3, [p, q]))
        if bad:
            T.append(([p + (q - p) * .3], ("Would physically not work: " if a.ddm.why else "Stopped here, further on ") + bad, RED, [a]))
        if picked(a, b):                                     # both ends can be pulled with the mouse
            T += [([p.copy()], "Lower end: drag me", BLUE, [a]), ([q.copy()], "Rod end: drag me", tint.ROD + (1,), [b])]
        T.append(([(p + q) / 2], "Cylinder (%s)" % lever_text(said, keys.ram_lever(a)) if not now else "%.2f m out" % max(0, (p - q).length - shut.get(a, a.ddm.closed)), BLUE, [a]))
    same, focus = {}, focus_of(v)
    clicked = focus if any(w.select_get() for w in focus) else ()                    # both wheels of it, so every name is there once
    S, lift = moving.springs(v) if "SPRING" in on or any(picked(w) for w in v.wheels()) else ({}, {})
    for w, (down, up, full) in S.items():
        near = w in clicked
        soft = full > up + .001
        if not near and ("SPRING" not in on or w not in focus and not soft and not (scene.ddm.posing and scene.ddm.pose_ride)):
            continue
        r, side = w.ddm.radius, 1 if wheel_centre(w).y > 0 else -1
        c = wheel_centre(w) - Vector((0, 0, lift.get(w, 0)))
        p = c + Vector((0, side * (w.ddm.width / 2 + .05), 0))
        at = lambda z, x=0.0: p + Vector((x, 0, z))
        L.append((DARK, 7, [at(-down), at(up)]))             # the room the wheel has
        L.append((RED if soft else YELLOW, 4, [at(0), at(min(full, up))]))
        for z, col in ((up, ORANGE), (-down, BLUE)):
            L.append((col, 2.5, [at(z, -.10), at(z, .10)]))
            if w not in focus and not near and not (scene.ddm.posing and scene.ddm.pose_ride):
                continue                                     # only a warning: no rings
            ring = [at(z) + Vector((r * math.cos(k * math.pi / 24), 0, r * math.sin(k * math.pi / 24))) for k in range(49)]
            L.append((col[:3] + (.75,), 1.2, [ring[k + j] for k in range(0, 48, 2) for j in (0, 1)], True))        # dashed: the tyre right up and hanging
        L.append((WHITE, 3, [at(lift.get(w, 0), -.09), at(lift.get(w, 0), .09)]))
        x = round(c.x, 1)                                    # one name for both wheels of an axle
        if near:
            same.setdefault((x, "Highest: %.1f cm up" % (up * 100), ORANGE), []).append((at(up, .10), w))
            same.setdefault((x, "Hangs %.1f cm down" % (down * 100), BLUE), []).append((at(-down, .10), w))
            same.setdefault((x, "A load of %.1f t sinks it %.1f cm%s" % (scene.ddm.payload / 1000, full * 100, ", it hits the stop" if soft else ""), RED if soft else YELLOW), []).append((at(min(full, up), -.10), w))
        elif soft:
            same.setdefault((x, "Spring hits the stop when full", RED), []).append((at(up), w))
        elif scene.ddm.step == "WHEELS":
            same.setdefault((x, "Spring: %.0f cm up, %.0f cm down" % (up * 100, down * 100), ORANGE), []).append((at(up), w))
    for w in v.wheels():
        if "WHEEL" not in on and not picked(w):
            continue
        c, r = wheel_centre(w), w.ddm.radius
        q, h = w.matrix_world.to_3x3().normalized() if scene.ddm.pose_steer and scene.ddm.posing else Matrix.Identity(3), w.ddm.width / 2
        rim = [(r * math.cos(k * math.pi / 16), r * math.sin(k * math.pi / 16)) for k in range(33)]
        edge = [[c + q @ Vector((a, s * h, b)) for a, b in rim] for s in (-1, 1)]         # both edges of the tyre, so its width shows
        col = GREEN if w.ddm.drive != "NO" else GREY
        near = w in clicked
        more = near or w in focus                            # the others stay faint, so the model shows
        if more or not tint.wheel(v, w):                     # the size the game rolls on, round the coloured model
            for E in edge:
                L.append((col[:3] + (.8,), 1.5, [x for a, b in zip(E, E[1:]) for x in (a, b)], True))
        y = c.y + (1 if c.y > 0 else -1) * h
        t = ", ".join(x for x in ("steers" if w.ddm.steer else "", {"YES": "driven", "4WD": "driven in 4WD", "NO": ""}[w.ddm.drive], "tilts %.0f°" % w.ddm.rock if w.ddm.rock else "") if x) or "rolls"
        if axles.wobbles(w) and not scene.ddm.posing:        # its own axle against the one the game turns it on
            T.append(([c.copy()], "Would wobble: %s" % ("%.1f° crooked" % w.ddm.tilt if w.ddm.tilt > 1.2 else "%.1f cm off its middle" % (w.ddm.off * 100)), RED, [w]))
            col = RED
        if more:               # the axle it turns on, and which way it rolls forward
            s_ = 1 if c.y > 0 else -1
            face = lambda a, k: c + q @ Vector((r * k * math.sin(a), s_ * (h + .01), r * k * math.cos(a)))
            A = [face(math.radians(a), .62) for a in range(-50, 51, 10)]
            L.append((WHITE[:3] + (.8,), 1.5, [x for a, b in zip(A, A[1:]) for x in (a, b)] + [A[-1], face(math.radians(36), .74), A[-1], face(math.radians(34), .50)], True))
            L.append((WHITE[:3] + (.8,), 1.5, [c - q @ Vector((0, h + .12, 0)), c + q @ Vector((0, h + .12, 0))]))
        spot = Vector((c.x, y, c.z))
        n = next((i for i, x in enumerate(v.axles()) if abs(x - c.x) <= .25), 0) + 1
        same.setdefault((round(c.x, 1), "Axle %d: %s%s" % (n, t, ", radius %.2f m, width %.2f m" % (r, w.ddm.width) if near else ""), col), []).append((spot, w))
    for x in v.axles() if "WHEEL" in on or any(picked(w) for w in v.wheels()) else ():        # how far an axle tips to either side
        ax = [w for w in v.wheels() if abs(wheel_centre(w).x - x) <= .25]
        k = math.radians(max(w.ddm.rock for w in ax))
        if not k or not (focus & set(ax) or scene.ddm.posing and scene.ddm.pose_rock) or scene.ddm.posing and scene.ddm.pose_steer:
            continue
        C = [wheel_centre(w) - Vector((0, 0, lift.get(w, 0))) for w in ax]
        m, e = sum(C, Vector()) / len(C), max(abs(c.y - sum(p.y for p in C) / len(C)) for c in C)
        for s_ in (1, -1):
            R = [m + Vector((0, s_ * e * math.cos(k * j / 6), e * math.sin(k * j / 6))) for j in range(-6, 7)]
            L.append((ORANGE, 2.5, [p for a, b in zip(R, R[1:]) for p in (a, b)]))
            L.append((ORANGE, 1, [m, R[0], m, R[-1]]))
    for o in v.role("STEERWHEEL"):
        if "WHEEL" in on and scene.ddm.step == "WHEELS" or picked(o):
            c, n = column(o)
            L.append((GREEN, 3, [c, c + n * .25]))
            T.append(([c + n * .25], "Steering wheel: %.2g turns each way" % scene.ddm.wheel_turns, GREEN, [o]))
    for (_, t, col), spots in same.items():                  # one name for both wheels of an axle
        T.append(([p for p, _ in spots], t, col, [w for _, w in spots]))
    if v.frame and v.wheels() and ("WEIGHT" in on or picked(v.one("COM"))):
        c = v.com_all()
        L.append((YELLOW, 2.5, [c - Vector((.25, 0, 0)), c + Vector((.25, 0, 0)), c - Vector((0, .25, 0)), c + Vector((0, .25, 0)), c - Vector((0, 0, .25)), c + Vector((0, 0, .25)), c, Vector((c.x, c.y, 0))]))
        T.append(([c], "Middle of all weight", YELLOW, [v.one("COM") or v.frame]))
    Z = shown(scene, v, on, picked)                          # where Use works, with the sizes the game uses
    covered = {o for z in Z for o in z["objects"]}
    for z in Z:
        col = ZONE[z["colour"]]
        pts = outline(z)
        if pts:
            L.append((col, 2.5 if z["colour"] == "warn" else 2 if z["kind"] in ("use", "ramp", "chain") else 1.5, pts))
        if z["label"] and z["objects"]:
            T.append((z["at"], z["label"], col, [z["objects"][0]] * len(z["at"])))
    for role, t in (("SEAT", "Seat"), ("CAM", "Driver's camera"), ("EXIT", "Exit point"), ("HITCH", "Coupling"), ("JACK", "Support leg"), ("TOW", "Tow point"), ("WINCH", "Winch"), ("LOAD", "Dump area %.1f m³" % v.volume())):
        o = v.one(role)
        if o and o not in covered and (view.OF[role] in on or picked(o)):
            T.append(([o.matrix_world.translation.copy()], t, GREEN, [o]))
    ties = [o for o in v.role("TIE") if ("PLACE" in on or picked(o)) and o not in covered]
    if ties:
        T.append(([o.matrix_world.translation.copy() for o in ties], "Tie-down rings (%d)" % len(v.role("TIE")), GREEN, ties))
    lamps = {}
    for o in v.role("LAMP"):
        if "LAMP" in on or picked(o):
            lamps.setdefault(o.ddm.lamp, []).append(o)
    for k, spots in lamps.items():
        T.append(([o.matrix_world.translation.copy() for o in spots], {"head": "Headlights", "tail": "Tail lights", "reverse": "Reversing lights", "work": "Work lights", "beacon": "Beacons"}.get(k, "Lights"), YELLOW, spots))
    return L, T


def lever_text(said, name):
    """A cylinder's keys for its label."""
    if name == "steer":
        return "steering"
    e = said.get(name)
    return name if e is None else keys.text(e) if e["where"] not in ("none", "panel") else "%s: %s" % (name, keys.text(e))


def _on(context):
    s = context.scene.ddm
    return s.active and s.show_lines and not s.playtest and context.space_data.overlay.show_overlays


_fresh = {}


def draw_lines():
    c = bpy.context
    _fresh.clear()
    if not _on(c):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    full = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("NONE")
    sh.bind()
    sh.uniform_float("viewportSize", (c.region.width, c.region.height))
    s = c.scene.ddm
    on = view.layers(c.scene)
    if s.step != "START" and "SOLID" in on or "LOAD" in on or solid.tub_picked(c.scene):
        solid.draw(c.scene, (c.region.width, c.region.height), s.solid_fill, s.step != "START" and "SOLID" in on, "LOAD" in on)
        gpu.state.blend_set("ALPHA")
        sh.bind()
        sh.uniform_float("viewportSize", (c.region.width, c.region.height))
    if s.step == "SOLID" and s.mod == "VEHICLE":                         # where a ramp meets the deck badly, a red line
        for _, good, ends in blockedit.fit(c.scene):
            if ends:
                sh.uniform_float("lineWidth", 4 if not good else 2)
                sh.uniform_float("color", RED if not good else GREEN)
                batch_for_shader(sh, "LINES", {"pos": ends}).draw(sh)
    tint.draw(c.scene)
    gpu.state.blend_set("ALPHA")
    sh.bind()
    sh.uniform_float("viewportSize", (c.region.width, c.region.height))
    L, T = lines(c.scene)
    _fresh[c.scene.name] = T                                 # the names are drawn right after this
    for col, w, pts, *hides in L:
        if not w:
            full.bind()
            full.uniform_float("color", col)
            batch_for_shader(full, "TRIS", {"pos": [tuple(p) for p in pts]}).draw(full)
            sh.bind()
            sh.uniform_float("viewportSize", (c.region.width, c.region.height))
            continue
        sh.uniform_float("lineWidth", w)
        sh.uniform_float("color", col)
        hides = any(hides) and not s.through                 # only where nothing stands in front of it
        gpu.state.depth_test_set("LESS_EQUAL" if hides else "NONE")
        with gpu.matrix.push_pop():
            if hides:
                gpu.matrix.load_matrix(tint.nearer(.004))
            batch_for_shader(sh, "LINES", {"pos": [tuple(p) for p in pts]}).draw(sh)
    gpu.state.depth_test_set("NONE")
    gpu.state.blend_set("NONE")


labels = {}                                                  # {view: [(x, y, width, height, name of the object)]}, for clicks


def under(region, x, y):
    """The object whose label or dot is at this place of the view."""
    for a, b, w, h, n in reversed(labels.get(region.as_pointer(), ())):
        if a <= x <= a + w and b <= y <= b + h:
            return n
    return None


def draw_names():
    c = bpy.context
    labels[c.region.as_pointer()] = []
    from . import make
    if make.hint:                                            # something is being clicked on the model
        k, g = view.scale(), 17 * view.scale()
        a, b = view.room(c)
        w = view.wide(make.hint, g) + 40 * k
        x, y = (a + b - w) / 2, c.region.height - 120 * k
        view.card(x, y, w, 42 * k, view.ACCENT, 9 * k)
        view.write(x + 20 * k, y + 21 * k - g * .36, make.hint, g, view.INK)
        view.write(x + 20 * k, y - 18 * k, "Esc stops", 12 * k, view.DIM)
    elif c.scene.ddm.solid_edit is not None:
        k, g = view.scale(), 15 * view.scale()
        a, b = view.room(c)
        t = "Editing the collision of \"%s\"" % c.scene.ddm.solid_edit.name
        w = min(view.wide(t, g) + 32 * k, b - a)
        x, y = (a + b - w) / 2, c.region.height - 84 * k
        view.card(x, y, w, 34 * k, view.ACCENT, 8 * k)
        view.write(x + 16 * k, y + 17 * k - g * .36, t, g, view.INK)
    if not _on(c):
        return
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    k = view.scale()
    size, h = 13 * k, 22 * k
    eye = c.region_data.view_matrix.inverted().translation
    T = _fresh.pop(c.scene.name, None) or lines(c.scene)[1]
    left, right = view.room(c)
    used, out = [], []
    dock = [(q.x - 8 * k, q.y - 8 * k, q.w + 16 * k, q.h + 16 * k) for q in view.arrange(c)] if c.space_data.show_gizmo else []
    floor = max([y + h_ for _, y, _, h_ in dock] or [0])
    x0, x1 = min([x for x, _, _, _ in dock] or [0]), max([x + w for x, _, w, _ in dock] or [0])
    for spots, t, col, what in sorted(T, key=lambda q: min((p - eye).length for p in q[0])):
        near = min(range(len(spots)), key=lambda i: (spots[i] - eye).length)
        o = what[near]
        q = location_3d_to_region_2d(c.region, c.region_data, spots[near])
        if q is None or not (left < q.x < right and 0 < q.y < c.region.height):
            continue
        w = view.wide(t, size) + 28 * k
        x, y = min(q.x + 10 * k, right - w), q.y + 6 * k
        if y < floor + 2 and x < x1 and x + w > x0:          # never over the buttons
            if q.y < floor - 60 * k:
                continue
            y = floor + 2
        for n in range(30):                                  # up or down until it covers no other name
            z = y + (n + 1) // 2 * (h + 3 * k) * (1 if n % 2 else -1)
            if z < floor and x < x1 and x + w > x0:
                continue
            if not any(x < a + m and a < x + w and z < b + h + 2 and b < z + h + 2 for a, b, m in used):
                y = z
                break
        used.append((x, y, w))
        out.append((q, x, y, w, t, col, o))
    for q, x, y, w, t, col, o in out:
        d = 6 * k
        if abs(y - q.y) > 34 * k:
            view.thread(q.x, q.y, x + 12 * k, y + h / 2, col[:3] + (.55,))
        view.card(q.x - d / 2, q.y - d / 2, d, d, col[:3] + (1,), d / 2)
    for q, x, y, w, t, col, o in out:
        hot, on = view.hot_name == o.name, o.select_get()
        view.card(x, y, w, h, view.HOT if hot else (.36, .22, .04, .95) if on else (.07, .08, .10, .82), 6 * k)
        labels[c.region.as_pointer()] += [(q.x - 8 * k, q.y - 8 * k, 16 * k, 16 * k, o.name), (x, y, w, h, o.name)]
        view.card(x + 8 * k, y + h / 2 - 4 * k, 8 * k, 8 * k, col[:3] + (1,), 4 * k)
        view.write(x + 21 * k, y + h / 2 - size * .36, t, size)


def register():
    if bpy.app.background:
        return
    S = bpy.types.SpaceView3D
    _handles.append(S.draw_handler_add(draw_lines, (), "WINDOW", "POST_VIEW"))
    _handles.append(S.draw_handler_add(draw_names, (), "WINDOW", "POST_PIXEL"))


def unregister():
    while _handles:
        bpy.types.SpaceView3D.draw_handler_remove(_handles.pop(), "WINDOW")
