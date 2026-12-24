# SPDX-License-Identifier: GPL-3.0-or-later
"""Looks for everything the game would refuse or handle badly, says it in plain words and offers a repair.
Levels: STOP (the game refuses the mod or the vehicle isn't made), WARN (works, but badly), TIP (nice to have)."""
import json
import re

import bpy
from mathutils import Matrix, Vector

from . import belt, build, engine, keys, kit9, moving, reach, rig, rules, follow
from .model import GEOMETRY, Vehicle, apply, extra, middle, owner, roundest, turn, tyre, up, wheel_centre
from .shapes import attach, world_of


class P:
    def __init__(self, level, text, fix="", label="", target=None):
        self.level, self.text, self.fix, self.label = level, re.sub(r"\.\d{3}(?=\")", "", text), fix, label
        self.target = target.name if target is not None else ""


def words(s, out, tips=True):
    """Name, id and text: the same rules for every kind of mod."""
    stop = lambda *a, **k: out.append(P("STOP", *a, **k))
    tip = lambda *a, **k: out.append(P("TIP", *a, **k))
    if not s.name.strip():
        stop("The %s has no name." % ("vehicle" if s.mod == "VEHICLE" else "mod"), "name", "Name it")
    if not rules.ID_RE.match(s.mod_id):
        stop("The file id \"%s\" must be 4 to 40 small letters, figures, _ or -." % s.mod_id, "id", "Make one")
    elif "dozer" in s.mod_id or "blade" in s.mod_id:
        stop("The game takes no mods with \"dozer\" or \"blade\" in the file id.", "id", "Make a new one")
    for what, t in (("name", s.name), ("author", s.author), ("description", s.text)):
        why = rules.filter_trap(t)
        if why:
            stop("The game's word filter would refuse the %s: it reads across spaces and finds %s. Change the words a little." % (what, why))
    if not s.text.strip():
        tip("Write a short description, players see it in the mod list.")
    elif len(s.text) > rules.TEXT_SHOWN:
        tip("The description has %d letters. The game shows the first 600." % len(s.text))


def motor(s, v, ws, stop, warn):
    """Gearbox, engine speeds and brakes (step 5, Engine and brakes)."""
    n = engine.numbers(s) if s.kind == "wheeled" else None
    if n:
        g = n["gears"]
        bad = next((i for i, x in enumerate(g) if x <= 0), None)
        if bad is not None:
            stop("Gear %d has a ratio of %.2f. Every gear needs a ratio above 0." % (bad + 1, g[bad]))
        else:
            bad = next((i for i in range(1, len(g)) if g[i] >= g[i - 1]), None)
            if bad is not None:
                stop("The gears must get smaller from gear 1 up (gear 1 is the strongest), but gear %d (%.2f) is not smaller than gear %d (%.2f)." % (bad + 1, g[bad], bad, g[bad - 1]))
        if n["reverse"] <= 0:
            stop("The reverse gear needs a ratio above 0.")
        if engine.final_of(n, s.top_speed, max(w.ddm.radius for w in ws)) <= 0:
            stop("The final drive needs a number above 0.")
        i, lo, hi, mx = n["idle"], n["peak"][0], n["peak"][1], n["max"]
        if not i < lo <= hi < mx:
            warn("The engine speeds are not in order. They should go: idle %.0f, full torque from %.0f up to %.0f, highest %.0f rpm (each higher than the one before)." % (i, lo, hi, mx))
        if n["friction"] < 0:
            warn("The engine friction is below 0.")
    b = v.brakes()
    if min(b) < 0 or not s.park_auto and s.park_brake < 0:
        warn("A brake is set below 0 Nm.")


def look(scene):
    """[P] for the mod in a scene."""
    if scene.ddm.mod != "VEHICLE":
        from . import blocks, livery
        out = []
        words(scene.ddm, out)
        return out + (livery if scene.ddm.mod == "PAINT" else blocks).look(scene, P)
    s, v, out = scene.ddm, Vehicle(scene), []
    stop = lambda *a, **k: out.append(P("STOP", *a, **k))
    warn = lambda *a, **k: out.append(P("WARN", *a, **k))
    tip = lambda *a, **k: out.append(P("TIP", *a, **k))
    for o in v.role("STEERWHEEL"):
        if Vector(o.ddm.column).length < .5:
            rig.steering_wheel(o)
    loose = [o for o in v.objects if o.ddm.role == "NONE" and o.type in GEOMETRY and owner(o) is None and not o.hide_render]
    if v.frame is None:
        stop("There is no frame yet. Select the main body of your model and press Frame.", "frame", "Take the biggest", loose[0] if loose else None)
        return out
    f = v.frame
    parts = v.parts()

    # ---- text
    words(s, out)

    # ---- scene
    u = scene.unit_settings
    if u.system == "IMPERIAL" or abs(u.scale_length - 1) > 1e-6:
        warn("Blender isn't set to plain metres, so sizes will look wrong.", "units", "Set metres")
    if loose:
        n = len(loose)
        warn("%s to no part and will be left out." % ("\"%s\" belongs" % loose[0].name if n == 1 else "%d objects (\"%s\" ...) belong" % (n, loose[0].name)), "loose", "Add to the frame", loose[0])
    if len(v.by.get("FRAME", [])) > 1:
        o = v.by["FRAME"][1]
        stop("There are two frames. A vehicle has one.", "detail", "Make \"%s\" a detail" % o.name, o)

    # ---- parts
    s_parts = len(parts)
    if s_parts > rules.MAX_BODIES:
        stop("%d parts, the game takes %d. Join parts that move together, or let cylinders go undrawn (each drawn one counts twice)." % (s_parts, rules.MAX_BODIES))
    tris, dg, bare = 0, v.depsgraph(), []
    heavy = (0, None)
    for o in parts:
        det = v.details(o)
        t, cols, pics, textures = 0, set(), False, None
        for q in det:
            e = q.evaluated_get(dg)
            m = e.data if q.type == "MESH" else None
            if m is not None and hasattr(m, "polygons"):
                t += max(0, len(m.loops) - 2 * len(m.polygons))
            for sl in q.material_slots:
                c = build.colour(sl.material)
                cols.add(tuple(round(x, 3) for x in c[1]))
                if c[4]:
                    textures = q
            if not q.material_slots:
                cols.add("none")
        tris += t
        heavy = max(heavy, (t, o), key=lambda x: x[0])
        if not det or (t == 0 and all(q.type == "MESH" for q in det)):
            stop("\"%s\" has no shape to show." % o.name, target=o)
        if len(cols) > rules.MAX_COLOURS:
            warn("\"%s\" uses %d colours. The game keeps 16 per part, so the closest ones are merged when you export." % (o.name, len(cols)), target=o)
        if cols == {"none"}:
            bare.append(o)
        if textures is not None:
            warn("\"%s\" uses a picture for its colour. A picture in the model's own material is not used: it gets the material's viewport colour. Baked pictures go in through \"Pictures\" in the Colours step." % textures.name, target=textures)
        if v.physics(o) and o.ddm.collision == "MANUAL":
            own = build.own_shapes(v, o)
            if not own:
                warn("\"%s\" is set to its own collision shapes but has none. It gets automatic ones." % o.name, "autocol", "Use automatic", o)
            elif len(own) > rules.MAX_SHAPES:
                stop("\"%s\" has %d collision shapes, the game takes 32." % (o.name, len(own)), "autocol", "Use automatic", o)
    if bare:
        warn("%s no colour yet and will be grey." % ("\"%s\" has" % bare[0].name if len(bare) == 1 else "%d parts have" % len(bare)), "colours", "Give them colours", bare[0])
    if tris > rules.MAX_TRIS:
        stop("{:,} triangles, the game takes 300,000. The heaviest part is \"{}\" with {:,}.".format(tris, heavy[1].name, heavy[0]), "lighter", "Make it lighter", target=heavy[1])
    elif tris > rules.MAX_TRIS * .9:
        tip("{:,} of 300,000 triangles are used.".format(tris))
    s_tris = tris
    for o in v.objects:
        if o.ddm.role != "NONE" and o.matrix_world.translation.length > rules.MAX_EXTENT:
            stop("\"%s\" lies more than 25 m from the middle." % o.name, "stand", "Move the vehicle to the middle", o)
            break

    # ---- wheels
    from . import axles
    ws = v.wheels()
    axles.look(v)
    bad = [w for w in ws if axles.wobbles(w)]
    if bad:
        w = max(bad, key=lambda w: (w.ddm.tilt, w.ddm.off))
        why = "stands %.1f degrees crooked on its axle" % w.ddm.tilt if w.ddm.tilt > 1.2 else "turns %.1f cm beside its own middle" % (w.ddm.off * 100)
        warn("\"%s\" %s%s. It would wobble when it rolls." % (w.name, why, " (%d wheels do)" % len(bad) if len(bad) > 1 else ""), "straight", "Straighten", w)
    for x in v.axles():
        ax = [w for w in ws if abs(wheel_centre(w).x - x) <= .25]
        L, R = [wheel_centre(w) for w in ax if wheel_centre(w).y > .05], [wheel_centre(w) for w in ax if wheel_centre(w).y < -.05]
        if len(L) == len(R) == 1 and (abs(L[0].y + R[0].y) > .06 or abs(L[0].z - R[0].z) > .03 or abs(L[0].x - R[0].x) > .03):
            tip("The wheels of the axle at %.2f m don't stand the same on both sides." % x, "axleline", "Line them up", ax[0])
        if any(w.ddm.rock for w in ax) and not (L and R):
            tip("The axle at %.2f m can only rock with a wheel on each side." % x, target=ax[0])
    if ws and not rules.rolls(s.kind):
        warn("\"%s\" is a wheel, but %s has no wheels. Make it a detail." % (ws[0].name, "a tracked machine" if s.kind == "tracked" else "an attachment"), "detail", "Make it a detail", ws[0])
    if len(ws) < 2 and rules.rolls(s.kind):
        stop("The vehicle needs wheels. Select one wheel after the other and press Wheel." if not ws else "The vehicle needs at least two wheels.")
    elif len(ws) > rules.MAX_WHEELS:
        stop("%d wheels, the game takes 16. Twin tyres count as one wheel if they are one object." % len(ws))
    if ws and rules.rolls(s.kind):
        low = min(wheel_centre(w).z - w.ddm.radius for w in ws)
        fx, rx = v.front_back()
        side = sum(wheel_centre(w).y for w in ws) / len(ws)
        if abs(low) > .03 or abs((fx + rx) / 2) > 6 or abs(side) > .10:
            warn("The wheels don't stand on the ground line in the middle (%.2f m off)." % max(abs(low), abs(side)), "stand", "Put it on the ground")
        ysp = max(wheel_centre(w).y for w in ws) - min(wheel_centre(w).y for w in ws)
        xsp = max(wheel_centre(w).x for w in ws) - min(wheel_centre(w).x for w in ws)
        if ysp < .3 and xsp > .3:
            stop("All wheels are on one line. The front must point along the red X axis.", "turn", "Turn the model")
        for w in ws:
            if w.ddm.radius < .12 or w.ddm.radius > 2.2:
                warn("\"%s\" has a radius of %.2f m. Is the model in metres?" % (w.name, w.ddm.radius), target=w)
                break
        off = []
        for w in ws:
            pts = v.points(w) if not w.ddm.auto_tyre else ()
            if len(pts):
                _, r, b = tyre(pts, roundest(v.details(w)))
                if abs(r - w.ddm.radius) > max(.03, .08 * r) or abs(b - w.ddm.width) > max(.08, .3 * b):
                    off.append(w)
        if off:
            tip("%s: the numbers for radius and width don't match the model. The tyre may sink in or float." % ("\"%s\"" % off[0].name if len(off) == 1 else "%d wheels" % len(off)), "tyres", "Measure them", off[0])
        if s.kind == "wheeled":
            if not any(w.ddm.steer for w in ws) and not any(h.ddm.axis == "z" and h.ddm.target and v.parent_part(h.ddm.target) is f for h in v.role("HINGE")):
                stop("No wheel steers. The game doesn't make such a vehicle.", "wheels", "Front axle steers")
            if not any(w.ddm.drive != "NO" for w in ws):
                stop("No wheel is driven. The game doesn't make such a vehicle.", "wheels", "Rear wheels drive")

    # ---- weights
    for o in parts:
        if v.physics(o) and o.ddm.mass < 10:
            warn("\"%s\" weighs almost nothing, that makes the physics shake." % o.name, target=o)
    m = v.mass()
    if ws and s.kind == "wheeled" and s.power_kw > m:
        warn("%.0f kW in %.0f kg is more than 1 kW per kg, the game finds that odd." % (s.power_kw, m))
    if ws and rules.rolls(s.kind):
        motor(s, v, ws, stop, warn)
    if ws and rules.rolls(s.kind):
        c = v.com_all()
        xs, ys = [wheel_centre(w).x for w in ws], [wheel_centre(w).y for w in ws]
        if s.kind == "wheeled" and not min(xs) < c.x < max(xs):
            stop("The weight sits outside the wheels, the vehicle would tip over.", "com", "Put it between the axles", v.one("COM"))
        if c.z > (max(ys) - min(ys)) * .75 and max(ys) > min(ys):
            warn("The weight sits %.2f m high on a track of %.2f m. It will tip over in bends." % (c.z, max(ys) - min(ys)), "com", "Lower it", v.one("COM"))
        if s.kind == "trailer" and v.one("HITCH"):
            mid, h = sum(v.front_back()) / 2, v.one("HITCH").matrix_world.translation.x
            if c.x < mid - .02:
                warn("The trailer is heavier behind its axles, it will swing and lift the hitch. Move the axles back or the weight forward.", "com", "Move the weight", v.one("COM"))

    # ---- hinges
    for o in parts:
        r = o.ddm.role
        if r not in ("BED", "GATE", "MOVING"):
            continue
        h = v.hinge(o)
        if h is None:
            stop("\"%s\" has no hinge, so it can't move." % o.name, "hinge", "Add a hinge", o)
            continue
        d = h.ddm
        if d.motor and (not d.motor_lever.strip() or d.motor_speed <= 0 or d.motor_nm <= 0):
            stop("The motor of \"%s\" needs a lever, a speed and a torque above 0." % o.name, target=h)
        if d.hi - d.lo < 1.1 and v.physics(o) and not d.all_round:
            stop("The hinge of \"%s\" turns less than about 1 degree. The game freezes such a hinge." % o.name, target=h)
        if not d.lo - .01 <= d.start <= d.hi + .01:
            stop("The hinge of \"%s\" starts outside its own limits." % o.name, "start", "Start at the nearest end", h)
        if not d.lo - .01 <= 0 <= d.hi + .01 and not d.start:
            warn("The pose you modelled \"%s\" in (0 degrees) is outside its limits." % o.name, target=h)
        if r == "GATE":
            lo, hi = rig.box_of(o)
            p = h.matrix_world.translation
            if p.z < (lo.z + hi.z) / 2:
                warn("The tailgate's hinge is at the bottom. The game's tailgates hang from their top edge.", "gatehinge", "Put it on top", h)
            if o.ddm.gate == "GAME" and not v.role("BED"):
                stop("A tailgate that opens by itself needs a tipping bed.", "freegate", "Let it swing freely", o)

    # ---- ramps
    rs = [o for o in v.role("MOVING") if o.ddm.ramp and v.hinge(o)]
    if len(rs) > rules.MAX_RAMPS:
        stop("%d ramps, the game takes 4." % len(rs), target=rs[-1])
    for o in rs:
        h = v.hinge(o)
        z = 0 if not len(v.points(o)) else ramp_low(v, o, h, h.ddm.lo if abs(h.ddm.lo) > abs(h.ddm.hi) else h.ddm.hi)
        if z > .06:
            warn("The ramp \"%s\" ends %.0f cm above the ground when it is down." % (o.name, z * 100), "rampangle", "Let it reach the ground", o)
        elif z < -.6:
            tip("The ramp \"%s\" would go %.0f cm into the ground. It stops there, but then it can't lie flat." % (o.name, -z * 100), "rampangle", "Stop at the ground", o)

    # ---- cylinders
    worked = set()
    turned = {}
    for r in v.rams():
        n = build.ram_name(v, r.a)
        if not r.ok:
            stop("Cylinder \"%s\": %s." % (n, "; ".join(b for b in r.bad if b != "DEAD")), "noram", "Take it out", r.a)
            continue
        worked.add(r.moves)
        turned.setdefault((r.moves, keys.ram_lever(r.a)), []).append(r)
        if "DEAD" in r.bad or r.min_arm < .03:
            warn("Cylinder \"%s\" points at its own hinge somewhere on the way. It has no lever there and gets stuck. Move one of its ends away from the hinge." % n, "ramplace", "Find a better place", r.a)
        elif r.need > r.force:
            warn("Cylinder \"%s\" is too weak: it needs %.0f kN and has %.0f kN." % (n, r.need / 1000, r.force / 1000), "ramsize", "Work out the size", r.a)
        e = [h.ddm.mount == "FIXED" for h in (r.a, r.b)]
        if all(e):
            stop("Cylinder \"%s\" is fixed at both ends, so it can't move anything. One end has to turn." % n, "rampin", "Use a turning pin", r.b)
        elif any(e):
            deg = follow.swing(r)[0 if e[0] else 1]
            if deg > 2.5:
                warn("Cylinder \"%s\" is fixed at one end, but its other end swings %.0f degrees to the side. The rod would come out through the wall of the tube." % (n, deg), "rampin", "Use a turning pin", r.a if e[0] else r.b)
        if not s.ram_follow and follow.pending(r):
            warn("The points of cylinder \"%s\" were moved, but its model stayed at the old place." % n, "ramfit", "Fit the model", r.a)
        w = reach.why(r)
        if w and "hinge" not in w and "hardly" not in w and "game" not in w and "push with" not in w:
            (stop if reach.Probe(r).seen and ("slide out" not in w or r.stroke > 2 * r.closed) else warn)("Cylinder \"%s\" would physically not work: %s." % (n, w), "ramreach", "Move it to where it works", r.a)
        for what, val, (a, b) in (("thick", r.bore, rules.BORE), ("long", r.closed, rules.CLOSED)):
            if not a <= val <= b:
                stop("Cylinder \"%s\" is %.3f m %s, the game takes %g to %g m." % (n, val, what, a, b), target=r.a)
        if not rules.STROKE[0] <= r.stroke <= rules.STROKE[1]:
            stop("Cylinder \"%s\" moves %.3f m, the game takes 0.01 to 6 m." % (n, r.stroke), target=r.a)
        if r.rod >= r.bore:
            stop("Cylinder \"%s\": the rod must be thinner than the bore." % n, "ramsize", "Work out the size", r.a)
        if keys.ram_lever(r.a) == "aux2" and s.kind == "wheeled":
            tip("Cylinder \"%s\" is on Extra 2: its keys (Home and End) work in work mode (B)." % n, target=r.a)
        if s.kind == "trailer" and keys.GROUP.get(keys.ram_lever(r.a)) != "tip":
            tip("Cylinder \"%s\": a trailer has no keys for it. It is worked from the work panel (; from the towing machine) or a work station on foot." % n, target=r.a)
    for (part, lever), rs in turned.items():
        if len(rs) > 2:
            stop("%d cylinders push \"%s\". The game takes two at most." % (len(rs), part.name), target=rs[-1].a)
    for o in v.role("BED"):
        if v.hinge(o) and o not in worked:
            stop("Nothing lifts the bed \"%s\" yet. It needs a cylinder, or make it a fixed bed." % o.name, "ram", "Add a cylinder", o)
    for o in v.role("MOVING"):
        if o.ddm.ramp and o in worked:
            warn("\"%s\" is a ramp and has a cylinder too. The game folds ramps by itself." % o.name, "noramp", "It's no ramp", o)
        if v.hinge(o) and o not in worked and not o.ddm.ramp and not v.hinge(o).ddm.motor and not extra(v.hinge(o)).get("motor") and v.hinge(o) is not v.bends():
            tip("\"%s\" has no cylinder, so it swings loose." % o.name, "ram", "Add a cylinder", o)

    # ---- load
    b = v.load_box()
    if b is None and v.role("BED"):
        warn("The bed has no dump area, so it can't hold dirt.", "load", "Add one", v.role("BED")[0])
    elif b:
        box = v.one("LOAD")
        if b[4] is None:
            stop("The dump area hangs on nothing.", "loadparent", "Hang it on the bed", box)
        for val, (k, (a, z)) in zip(b[1:4], rules.BED.items()):
            if not a - .002 <= val <= z + .002:
                stop("The dump area is %.2f m %s. The game takes %g to %g m." % (val, {"length": "long", "width": "wide", "height": "high"}[k], a, z), "loadsize", "Make it fit", box)
        rot = box.matrix_world.to_3x3().normalized()
        if abs(rot[0][0]) < .999 or abs(rot[2][2]) < .999:
            warn("The dump area is turned. The game keeps it straight along the vehicle.", "loadturn", "Straighten it", box)
        h = v.hinge(b[4]) if b[4] else None
        if h:
            far = max(abs(h.ddm.lo), abs(h.ddm.hi))
            if far - .3 < box.ddm.tail_open:
                stop("The bed tips %.0f degrees, but the tail opens only at %.0f." % (far, box.ddm.tail_open), "tail", "Open earlier", box)
            if far > 60:
                warn("The game tips a bed 60 degrees at most.", "tip60", "Set 60 degrees", h)
            if h.ddm.axis == "y" and b[4].ddm.role == "BED" and abs(h.ddm.lo) < abs(h.ddm.hi):
                warn("The bed would tip forward, over the cab. Beds that were tested in the game go from -48 to 0 degrees.", "tipback", "Tip it backward", h)

    # ---- places
    if rules.has_seat(s.kind):
        for r, t in (("SEAT", "a driver's seat"), ("CAM", "the driver's eyes"), ("EXIT", "a way out beside the door")):
            if not v.one(r):
                stop("The vehicle needs %s." % t, "seat", "Place it for me")
        if v.one("HITCH"):
            tip("A trailer coupling on a machine that drives does nothing. To pull trailers add a tow point.", target=v.one("HITCH"))
        if not v.one("TOW") and not v.one("FIFTH") and s.kind == "wheeled":
            tip("Without a tow point it can't pull trailers.", "tow", "Add one")
        e = v.one("EXIT")
        if e and s.kind == "tracked" and abs(e.matrix_world.translation.y) < s.trk_yc + s.trk_width / 2:
            warn("The way out lies inside the tracks, the driver would get stuck.", target=e)
        if e and s.kind == "wheeled" and ws and abs(e.matrix_world.translation.y) < max(abs(wheel_centre(w).y) for w in ws):
            warn("The way out lies inside the vehicle, the driver would get stuck.", "exit", "Move it outside", e)
    elif s.kind == "trailer":
        if not v.one("HITCH"):
            stop("A trailer needs a coupling at the front of its drawbar.", "hitch", "Add one")
        elif not v.one("JACK"):
            tip("Without a support leg the drawbar lies on the ground when the trailer is unhooked.", "jack", "Add one")
        if v.one("HITCH") and v.one("HITCH").ddm.hitch != "kingpin" and not .25 < v.one("HITCH").matrix_world.translation.z < 1.3:
            warn("The coupling is %.2f m above the ground. Trucks here tow at about 0.8 m, pickups at 0.6 m." % v.one("HITCH").matrix_world.translation.z, target=v.one("HITCH"))
    from . import points
    C = points.crowded(v)
    if C:
        a, b, d, w, o, q = C[0]
        warn("%s and %s are only %.2f m apart%s. In the game they take the Use key from each other, %.1f m is needed." % (a[0].upper() + a[1:], b, d, " (and %d more like this)" % (len(C) - 1) if len(C) > 1 else "", w), "spots", "Give them room", o or q)
    n = len(v.role("TIE"))
    if n and not 4 <= n <= 16:
        stop("%d tie-down ring%s. The game takes 4 to 16." % (n, "" if n == 1 else "s"), "ties", "Place them for me", v.role("TIE")[0])
    elif n:
        ys = [o.matrix_world.translation.y for o in v.role("TIE")]
        if not (max(ys) > .2 and min(ys) < -.2):
            warn("All tie-down rings are on one side. Chains need rings on both sides of the deck.", "ties", "Place them for me", v.role("TIE")[0])
    if v.one("STEERWHEEL") and not rules.has_steering(s.kind):
        tip("A steering wheel turns nothing here: only a wheeled machine is steered with one.", "detail", "Make it a detail", v.one("STEERWHEEL"))
    if f is not None and not any(p.level == "STOP" for p in out):
        from . import clash
        for level, t, o in clash.report(v):
            (warn if level == "WARN" else tip)(t, target=o)
    for r in ("SEAT", "CAM", "EXIT", "HITCH", "JACK", "TOW", "LOAD", "COM", "WINCH", "FIFTH"):
        if len(v.role(r)) > 1:
            warn("There are %d of \"%s\". Only the first one is used." % (len(v.role(r)), v.role(r)[0].name), "extra", "Delete the others", v.role(r)[1])
    if len(v.role("STEERWHEEL")) > 1:
        o = v.role("STEERWHEEL")[1]
        warn("There are two steering wheels. Only \"%s\" turns." % v.one("STEERWHEEL").name, "detail", "Make \"%s\" a detail" % o.name, o)
    kit7(scene, v, out)
    kit9_look(scene, v, out)
    advice(scene, v, out)
    look.stats = (s_parts, s_tris, m)
    return out


def kit7(scene, v, out):
    """What kit 7 added: pictures, tipping keys, the tailgate, the support leg, levers, rolling frames and decks."""
    s = scene.ddm
    stop = lambda *a, **k: out.append(P("STOP", *a, **k))
    warn = lambda *a, **k: out.append(P("WARN", *a, **k))
    tip = lambda *a, **k: out.append(P("TIP", *a, **k))
    # ---- pictures
    block, have = build.tex_block(scene), build.tex_list(scene)
    if block:
        for t in rules.tex_problems(block, {k: tuple(x[1:4]) for k, x in have.items()}):
            warn("Pictures: %s." % t, "textures", "Open the pictures")
    mine = set(rules.tex_files(block))
    for k in have:
        if k not in mine:
            tip("The picture \"%s\" is kept with the vehicle, but no layer uses it." % k, "textures", "Open the pictures")
    from . import baking
    for level, text in baking.check_lines(scene):
        (warn if level == "WARN" else tip)(text, "textures", "Open the pictures")
    # ---- the bed
    box = v.one("LOAD")
    if box is not None and box.ddm.tip_control == "press" and s.kind == "wheeled":
        tip("\"One press runs it\" is for trailers. A truck works its bed on the lever, always while the key is held.", target=box)
    # ---- lamps shine along their own +X in Blender (+Z in glTF): forward for head lamps, rearward for tail and reversing lamps
    for o in v.role("LAMP"):
        a = (o.matrix_world.to_3x3() @ Vector((1, 0, 0))).normalized().x
        k = o.ddm.lamp
        if k in ("head", "tail", "reverse", "work") and a * (-1 if k in ("tail", "reverse") else 1) < .5:
            (tip if k == "work" else warn)("The lamp \"%s\" shines %s, a %s lamp should shine %s. Turn it so its red X line points that way." % (o.name, "sideways or the wrong way", {"head": "head", "tail": "tail", "reverse": "reversing", "work": "work"}[k], "rearward" if k in ("tail", "reverse") else "forward"), target=o)
    # ---- the support leg
    for o in v.role("JACKLEG"):
        j = v.one("JACK")
        if s.kind != "trailer":
            warn("\"%s\" is a support leg, but only a trailer has one." % o.name, "detail", "Make it a detail", o)
        elif j is None:
            warn("\"%s\" is a moving support leg, but the trailer has no support leg place, so it doesn't move." % o.name, "jack", "Add one", o)
        elif (o.matrix_world.translation - j.matrix_world.translation).length > .12:
            warn("\"%s\" should have its zero point at the support leg place (it is %.2f m away): it slides from there." % (o.name, (o.matrix_world.translation - j.matrix_world.translation).length), "jackleg", "Put it there", o)
        if v.parent_part(o) is not v.frame:
            warn("\"%s\" must hang on the frame." % o.name, target=o)
    if len(v.role("JACKLEG")) > 1:
        warn("There are two moving support legs. Only \"%s\" slides." % v.one("JACKLEG").name, "detail", "Make \"%s\" a detail" % v.role("JACKLEG")[1].name, v.role("JACKLEG")[1])
    # ---- frames that roll
    for h in v.role("HINGE"):
        if h.ddm.roll_deg > 0:
            if h.ddm.axis != "z":
                warn("\"%s\" lets the frames roll, but only the upright hinge of an articulated machine does that. The game ignores it here." % h.name, target=h)
            elif h is not v.bends():
                tip("\"%s\" lets the frames roll, but it is not the steering hinge of an articulated machine." % h.name, target=h)
    # ---- a deck
    if s.deck == "YES":
        tip("A deck needs flat collision shapes where the wheels run (the deck and the ramps), or machines can't stand on it.")
    elif s.deck == "NO" and (any(o.ddm.ramp for o in v.role("MOVING")) or v.role("TIE")):
        tip("It has ramps or tie-down rings, but \"Machines can drive onto it\" is off.")
    # ---- levers
    L = list(s.levers)
    if len(L) > rules.MAX_LEVERS:
        stop("%d levers with their own keys, the game takes %d at most." % (len(L), rules.MAX_LEVERS), "levers", "Open the levers")
    owner_of = {}
    names = set()
    for d in L:
        n = d.name.strip()
        w = "Lever \"%s\"" % (n or "(no name)")
        if not n:
            warn("A lever has no name.", "levers", "Open the levers")
            continue
        if n in names:
            warn("Two levers are called \"%s\". Only one is written." % n, "levers", "Open the levers")
        names.add(n)
        used = []
        plus, minus = d.plus.strip(), d.minus.strip()
        if plus or minus:
            bad = [k for k in (plus, minus) if k in rules.LEVER_TAKEN or k not in rules.LEVER_KEYS]
            if not plus or not minus:
                stop("%s needs two keys, a plus and a minus." % w, "levers", "Open the levers")
            elif bad:
                stop("%s: \"%s\" is not a key it can use. Not the driving's (W A S D Q E T G B X Z N C V M, Space, Page Up / Down), no F keys, Esc or Tab. Names like O, Insert, Home, Comma, NumPadEight." % (w, bad[0]), "levers", "Open the levers")
            elif plus == minus:
                stop("%s has the same key twice." % w, "levers", "Open the levers")
            else:
                used += [plus, minus]
        if d.pad == "PAIR":
            if d.pad_a == d.pad_b:
                stop("%s has the same controller button twice." % w, "levers", "Open the levers")
            else:
                used += [d.pad_a, d.pad_b]
        elif d.pad not in ("DEFAULT", "none"):
            used.append(d.pad)
        known = n.lower() in rules.LEVER_KNOWN or n.lower() == "blade" and (s.controls in rules.EXCAVATOR_CONTROLS or not s.controls and s.kind == "tracked")
        if not known and not (plus or minus) and d.pad in ("DEFAULT", "none") and s.kind != "trailer":
            warn("%s is no lever the game knows, and it has no keys or controller. It is on no key." % w, "levers", "Open the levers")
        if len(d.label) > rules.LEVER_LABEL or len(n) > rules.LEVER_LABEL:
            stop("%s: its name or label is longer than 32 letters." % w, "levers", "Open the levers")
        for u in used:
            if u in owner_of and owner_of[u] != n:
                stop("%s and \"%s\" both use %s." % (w, owner_of[u], u), "levers", "Open the levers")
            owner_of.setdefault(u, n)


PLATE = (1.10, 1.40)                                         # where a semi trailer's kingpin and a tractor's fifth wheel usually are (the kit's: 1.25 m)


def advice(scene, v, out):
    """Levers without a key or on spare keys, the choice of controls, and the heights of a semi trailer and its tractor."""
    from . import pages
    s = scene.ddm
    warn = lambda *a, **k: out.append(P("WARN", *a, **k))
    tip = lambda *a, **k: out.append(P("TIP", *a, **k))
    if s.kind != "attachment":
        found, said = keys.for_scene(scene, v)
        for n in pages.lever_order(found):
            e = said[n]
            if e["where"] == "none":
                warn("The lever \"%s\" (%s) has no key: give it keys, or a name the game knows." % (n, keys.plain(found, n)), "levers", "Open the keys")
            elif e["where"] == "spare" and e["lost"]:
                tip("The lever \"%s\" is on spare keys (%s), \"%s\" has the usual ones." % (n, keys.text(e), e["lost"]), "levers", "Open the keys")
        for level, t in pages.controls_warnings(s, v, found):
            (warn if level == "WARN" else tip)(t, "levers", "Open the keys")
    o = v.one("HITCH")
    if s.kind == "trailer" and o is not None and o.ddm.hitch == "kingpin":
        z = o.matrix_world.translation.z
        j = v.one("JACK")
        if not PLATE[0] <= z <= PLATE[1]:
            warn("The kingpin is %.2f m up. A normal semi tractor's fifth wheel is about 1.25 m up: put the kingpin there, or no tractor gets under it." % z, target=o)
        if j is None:
            warn("A semi trailer needs landing legs: add the Support leg, or it rests on its coupler.")
        elif float(extra(j).get("jack_m", j.matrix_world.translation.z)) - j.matrix_world.translation.z < .08:
            warn("The landing legs hold the plate only as high as drawn. The trailer settles on them, and the tractor can't get under it.", "jackm", "Make the legs 17 cm longer", j)
    o = v.one("FIFTH")
    if o is not None and s.kind == "wheeled" and not PLATE[0] <= o.matrix_world.translation.z <= PLATE[1]:
        tip("The fifth wheel is %.2f m up. Normal semi trailers have their kingpin about 1.25 m up, so they may not fit." % o.matrix_world.translation.z, target=o)


def kit9_look(scene, v, out):
    """Tracks, couplers, tools, the fifth wheel, lamp groups, actions and work stations."""
    s = scene.ddm
    stop = lambda *a, **k: out.append(P("STOP", *a, **k))
    warn = lambda *a, **k: out.append(P("WARN", *a, **k))
    tip = lambda *a, **k: out.append(P("TIP", *a, **k))
    outside = lambda x, r: x and not r[0] <= x <= r[1]

    # ---- tracks
    if s.kind == "tracked":
        ends = kit9.track_places(v)
        two = [e for e in ("front", "rear") if len(ends[e]) == 2 and ends[e][0].matrix_world.translation.y > 0 > ends[e][1].matrix_world.translation.y]
        if len(two) < 2:
            stop("A tracked machine needs four track places: the middle of the front and of the rear wheel of each track, left and right.", target=next(iter(v.role("TRACK")), None))
        if not s.trk_width:
            stop("The tracks have no shoe width. Give the numbers of the tracks.")
        elif outside(s.trk_width, rules.TRACK_WIDTH):
            stop("The track shoes are %.2f m wide. The game takes %g to %g m." % (s.trk_width, *rules.TRACK_WIDTH))
        if outside(s.trk_power, rules.TRACK_POWER) or outside(s.trk_travel_kw, tuple(x / 1000 for x in rules.TRACK_POWER)):
            stop("The power of a tracked machine is 1 to 2,000 kW.")
        if outside(s.trk_pull_kn, tuple(x / 1000 for x in rules.TRACK_PULL)):
            stop("The pull of the tracks is 0.1 to 2,000 kN.")
        if s.trk_kmh_low > s.trk_kmh_high > 0:
            warn("The low travel range is faster than the high one.")
        if not (s.trk_re and s.trk_xe and s.trk_yc):
            warn("The tracks need the radius of their end wheels, how far apart they are and how long they are.")
        if s.trk_xe and any(abs(x) > s.trk_xe + .01 for x in kit9.floats(s.trk_rollers)):
            warn("A roller lies beyond the end wheels of its track.")
        belt.check(v, stop, warn, tip)

    # ---- coupler and tool
    cps = v.role("COUPLER")
    old = kit9.a_dict(kit9.source(s).get("coupler"))
    names = [v.tag(o) for o in cps]
    used = kit9.coupler_names(old, [n if n.startswith("COUPLER_") else "COUPLER_" + n for n in names])
    if len(used) > 2:
        stop("%d coupler places. A coupler is one place (a quick-attach plate) or two (pins)." % len(used), target=cps[-1])
    if s.kind == "attachment":
        if not cps:
            stop("An attachment needs its coupler: one place for a quick-attach plate, or two for pins.")
        if not s.fits.strip():
            stop("Say which machine this attachment goes on: its file id.")
        elif not rules.ID_RE.match(s.fits.strip()):
            stop("\"%s\" is no file id: 4 to 40 small letters, figures, _ or -." % s.fits)
        if s.tool_kind == "NONE":
            stop("Choose what tool it is: a bucket, forks or a hook.")
        elif s.tool_kind == "bucket":
            if len(v.role("EDGE")) < 2:
                warn("A bucket needs a place at each end of its cutting edge, or it can't dig.")
            if len(s.tool_cavity) < 3:
                warn("A bucket needs its side profile (at least 3 points), or it holds nothing.")
        if v.role("SEAT"):
            tip("An attachment has no driver: the seat is left out.", target=v.one("SEAT"))
    fw = v.one("FIFTH")
    if fw is not None and s.kind == "attachment":
        warn("A fifth wheel on an attachment does nothing.", "detail", "Make it a detail", fw)

    # ---- lamp groups
    groups = {o.ddm.group.strip() for o in v.role("LAMP") if o.ddm.group.strip()}
    for o in v.role("LAMP"):
        g = o.ddm.group.strip()
        if g and not rules.ACTION_RE.match(g):
            stop("The light group \"%s\" must be small letters, figures and _, up to 24." % g, target=o)
    lit = {a.group.strip() for a in s.actions if a.type == "lights"}
    for g in sorted(groups - lit):
        warn("The light group \"%s\" has no lights action, so those lamps never come on." % g)

    # ---- actions and stations
    levers = {o.ddm.motor_lever.strip() for o in v.role("HINGE") if o.ddm.motor}
    for o in v.role("RAM_A"):
        own = o.ddm.lever_own.strip() or extra(o).get("lever") or o.ddm.lever
        levers.add(own)
        if isinstance(own, str) and own and (len(own) > 24 or " " in own or own != own.lower()):
            stop("The lever name \"%s\" must be small letters without spaces, up to 24." % own, target=o)
    for o in v.role("HINGE"):
        m = extra(o).get("motor")
        if isinstance(m, dict) and m.get("lever"):
            levers.add(m["lever"])
    if any(o.ddm.ramp for o in v.role("MOVING")):
        levers.add("ramps")
    if len(s.actions) > rules.MAX_ACTIONS:
        stop("%d actions, the game takes %d at most." % (len(s.actions), rules.MAX_ACTIONS))
    seen, kinds = set(), {}
    for a in s.actions:
        n = a.name.strip()
        w = "Action \"%s\"" % (n or "(no name)")
        kinds[a.type] = kinds.get(a.type, 0) + 1
        if not rules.ACTION_RE.match(n):
            stop("%s: its name must be small letters, figures and _, up to 24." % w)
        elif n in levers:
            stop("%s has the name of a lever. Give it another one." % w)
        elif n in seen:
            stop("Two actions are called \"%s\"." % n)
        seen.add(n)
        if a.type == "lights" and a.group.strip() not in groups:
            stop("%s: no lamp has the light group \"%s\"." % (w, a.group.strip()))
        if a.type == "sequence":
            if not 1 <= len(a.steps) <= rules.MAX_STEPS:
                stop("%s needs 1 to %d steps." % (w, rules.MAX_STEPS))
            for i, t in enumerate(a.steps):
                if t.lever.strip() not in levers:
                    stop("%s, step %d: the machine has no lever \"%s\"." % (w, i + 1, t.lever.strip()))
                if t.seconds and not rules.STEP_SECONDS[0] <= t.seconds <= rules.STEP_SECONDS[1]:
                    stop("%s, step %d: a step runs %d to %d seconds." % (w, i + 1, *rules.STEP_SECONDS))
        for k, r in rules.ACTION_RANGE.get(a.type, {}).items():
            x = getattr(a, k)
            if x and not r[0] - 1e-4 <= x <= r[1] + 1e-4:
                stop("%s: %s is %g, the game takes %g to %g." % (w, a.bl_rna.properties[k].name.lower(), round(x, 2), *r))
        if a.type == "water":
            if not a.capacity_l:
                stop("%s needs the size of its tank." % w)
            if not (a.spray is not None and a.spray.ddm.role == "SPRAY"):
                stop("%s needs a spray bar place." % w)
    for t in ("fuel", "water"):
        if kinds.get(t, 0) > 1:
            stop("A machine has one %s tank action at most." % t)
    st = v.role("STATION")
    if len(st) > rules.MAX_STATIONS:
        stop("%d work stations, the game takes %d at most." % (len(st), rules.MAX_STATIONS), target=st[-1])
    for o in st:
        r = o.ddm.radius_m
        if outside(r, rules.STATION_RADIUS):
            stop("The work station \"%s\" has a radius of %.2f m. The game takes %g to %g m." % (o.name, r, *rules.STATION_RADIUS), target=o)
        rows = kit9.words(o.ddm.station_rows)
        if len(rows) > rules.MAX_ROWS:
            stop("The work station \"%s\" lists %d rows, the game takes %d." % (o.name, len(rows), rules.MAX_ROWS), target=o)
        for x in rows:
            if x not in levers and x not in seen:
                stop("The work station \"%s\": \"%s\" is no lever or action of this machine." % (o.name, x), target=o)


def ramp_low(v, o, h, deg):
    """Height of a ramp's lowest point above the ground when it stands at this angle."""
    return float((apply(turn(h, deg), v.points(o)))[:, 2].min())


def ramp_down(v, o):
    """The angle at which a ramp's tip lies on the ground, in the direction of its further limit."""
    h = v.hinge(o)
    k = -1 if abs(h.ddm.lo) >= abs(h.ddm.hi) else 1
    for d in range(30, 176):
        if ramp_low(v, o, h, d * k) <= .015:
            return d * k
    return None


ORDER = {"STOP": 0, "WARN": 1, "TIP": 2}


def run(scene):
    """Checks and puts the result into the panel. Returns the problems."""
    moving.rest(scene)
    s = scene.ddm
    ps = sorted(look(scene), key=lambda p: ORDER[p.level])
    s.problems.clear()
    for p in ps:
        q = s.problems.add()
        q.level, q.text, q.fix, q.label, q.target = p.level, p.text, p.fix, p.label, p.target
    v = getattr(look, "stats", None)
    if v and any(o.ddm.role == "FRAME" for o in scene.objects):
        s.bodies, s.tris, s.weight = v
    s.checked = True
    return ps


# ---------------------------------------------------------------- repairs
def fix(scene, what, target=""):
    """Repairs one problem. Returns a short sentence about what was done."""
    s, o = scene.ddm, scene.objects.get(target) if target else None
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    f = v.frame
    if s.mod != "VEHICLE" and what not in ("name", "id", "units"):
        from . import blocks, livery
        t = livery.fix(scene, what, target) if s.mod == "PAINT" else blocks.fix(scene, what, o)
        return t or "That can't be repaired by itself"
    if what == "frame":
        c = [q for q in v.objects if q.type == "MESH" and q.ddm.role == "NONE" and owner(q) is None and not q.hide_render]
        if not c:
            return "There is no model in this scene yet"
        size = lambda q: q.dimensions.x * q.dimensions.y * q.dimensions.z
        rig.mark(scene, [max(c, key=size)], "FRAME")
        return "Took the biggest object as the frame"
    if what == "name":
        s.name = "My Vehicle" if s.mod == "VEHICLE" else "My Mod"
    elif what == "id":
        s.auto_id = True
        s.mod_id = rules.make_id(s.name)
    elif what == "lighter":
        from . import lighter
        r = lighter.lighten(scene, s.light_keep)
        return "{:,} is now {:,} triangles".format(r["before"], r["after"])
    elif what == "units":
        scene.unit_settings.system, scene.unit_settings.scale_length = "METRIC", 1
    elif what == "colours":
        for q in v.parts():
            det = v.details(q)
            if any(x.material_slots for x in det):
                continue
            n = {"WHEEL": "Rubber", "BED": "Silver", "GATE": "Silver", "FRAME": "Dark grey"}.get(q.ddm.role, "Petrol")
            for x in det:
                m = "Petrol" if x.ddm.role == "CAB" else n
                x.data.materials.append(build.make_material(m, rules.COLOUR[m]))
    elif what == "loose":
        for q in rig.top_of([q for q in v.objects if q.ddm.role == "NONE" and q.type in GEOMETRY and owner(q) is None and not q.hide_render], scene):
            attach(q, f, world_of(q))
    elif what == "detail":
        rig.mark(scene, [o], "NONE")
    elif what == "autocol":
        o.ddm.collision = "AUTO"
    elif what == "stand":
        rig.stand(scene)
    elif what == "turn":
        rig.stand(scene, turn=True)
    elif what == "wheels":
        rig.guess_wheels(scene)
    elif what == "com":
        c = rig.com_handle(scene)
        fx, rx = v.front_back()
        rad = max(w.ddm.radius for w in v.wheels())
        # what the frame's own weight must do so that the whole vehicle balances
        want = Vector((rx + (fx - rx) * .58, 0, rad * 1.7)) if s.kind == "wheeled" else Vector(((fx + rx) / 2 + .25, 0, rad * 1.6))
        rest, p = 0.0, Vector()
        for q in v.parts():
            if v.physics(q) and q is not f:
                rest, p = rest + q.ddm.mass, p + middle(q) * q.ddm.mass
        at = (want * (rest + f.ddm.mass) - p) / f.ddm.mass
        at.y, at.z = 0, max(rad * .8, min(at.z, want.z))
        attach(c, f, Matrix.Translation(at))
    elif what == "hinge":
        was = o.ddm.role
        lo, hi = rig.box_of(o)
        mid = (lo + hi) / 2
        if was == "GATE":
            rig.hinge(scene, o, Vector((mid.x, mid.y, hi.z)), 0, 75)
        elif was == "BED":
            rig.hinge(scene, o, Vector((lo.x + (hi.x - lo.x) * .06, mid.y, lo.z)), -48, 0)
        else:
            rig.hinge(scene, o, Vector((lo.x, mid.y, mid.z)), -45, 0)
    elif what == "linkcount":
        s.trk_links = 0
        lo, hi = belt.box_of(v, v.one("TRACKLINK"))
        n = round(belt.length(s) / max(.02, (hi.x - lo.x) / 1.12))
        s.trk_links = max(rules.TRACK_LINKS[0], min(rules.TRACK_LINKS[1], n))
        s.trk_pitch = round(belt.length(s) / s.trk_links, 4)
    elif what == "beltaside":
        belt.aside(scene, belt.standing(v))
    elif what == "makebelt":
        old = belt.standing(v)
        belt.aside(scene, old + [q for q in scene.objects if q.get("ddm_beam")])
        belt.make(scene, belt.paints(v))
    elif what == "trackpull":
        s.trk_pull_kn = int(belt.most_pull(v))
    elif what == "viewturns":
        top = belt.turntable(v)
        for q in v.role("SEAT", "CAM") + [q for q in v.role("CAB") if q.parent is f]:
            if top not in up(q):
                attach(q, top, world_of(q))
    elif what == "freegate":
        o.ddm.gate = "FREE"
    elif what == "start":
        o.ddm.start = min(max(o.ddm.start, o.ddm.lo), o.ddm.hi)
    elif what == "gatehinge":
        lo, hi = rig.box_of(o.ddm.target)
        M = world_of(o)
        M.translation = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z))
        attach(o, o.parent, M)
        o.ddm.lo, o.ddm.hi = 0, 75
    elif what == "straight":
        from . import axles
        for w in [w for w in v.wheels() if axles.wobbles(w)]:
            axles.straighten(scene, w)
    elif what == "axleline":
        x = wheel_centre(o).x
        ws = [w for w in v.wheels() if abs(wheel_centre(w).x - x) <= .25]
        m = sum((Vector((c.x, abs(c.y), c.z)) for c in map(wheel_centre, ws)), Vector()) / len(ws)
        for w in ws:
            c = wheel_centre(w)
            attach(w, w.parent, Matrix.Translation(Vector((m.x, m.y if c.y > 0 else -m.y, m.z)) - c) @ world_of(w))
    elif what == "rampangle":
        d, h = ramp_down(v, o), v.hinge(o)
        if d is None:
            return "This ramp is too short to reach the ground. Make it longer"
        if d < 0:
            h.ddm.lo = d
        else:
            h.ddm.hi = d
    elif what == "noramp":
        o.ddm.ramp = False
    elif what == "ties":
        from . import points
        made = any(q.ddm.partner for q in v.role("TIE"))
        points.ring_rows(scene, scene.ddm.rings)
        bpy.context.view_layer.update()
        for q in [q for q in scene.objects if q.ddm.role == "TIE"] if made else ():
            points.build(scene, q)
    elif what == "spots":
        from . import points
        if not points.spread(scene):
            return "Not everything found room. Move one of them by hand"
    elif what == "noram":
        rig.remove_ram(scene, o)
    elif what == "ram":
        rig.guess_ram(scene, o)
    elif what == "ramsize":
        o.ddm.auto_size = True
    elif what == "rampin":
        o.ddm.mount = "PIN"
    elif what == "ramfit":
        build.draw_rams(scene, force=True)
    elif what == "ramreach":
        r = v.ram(o)
        p = reach.Probe(r)
        P = [(h, p.nearest(r.A, r.B, h is r.a), q) for h, q in ((r.a, r.A), (r.b, r.B))]
        P = [(q - at, h, q) for h, q, at in P if q is not None]
        if P:
            _, h, q = min(P, key=lambda x: x[0].length)
            M = world_of(h)
            M.translation = q
            attach(h, h.parent, M)
    elif what == "ramtip":
        o.ddm.lever, o.ddm.lever_own = "tip", ""
    elif what == "ramplace":
        r = v.ram(o)
        part, lever, sec, th, own = r.moves, o.ddm.lever, o.ddm.seconds, o.ddm.tube_r, o.ddm.lever_own
        rig.remove_ram(scene, o)
        for a in rig.guess_ram(scene, part):
            a.ddm.lever, a.ddm.seconds, a.ddm.tube_r, a.ddm.lever_own = lever, sec, th, own
    elif what == "load":
        rig.load_box(scene, o)
    elif what == "loadparent":
        attach(o, v.bed(), world_of(o))
    elif what == "loadsize":
        b = v.load_box()
        L, W, H = (min(max(x, a), z) for x, (a, z) in zip(b[1:4], rules.BED.values()))
        c = b[0] + Vector((b[1] / 2, 0, H / 2))
        attach(o, o.parent, Matrix.Translation(c) @ Matrix.Diagonal((L, W, H, 1)))
        o.empty_display_size = .5
    elif what == "loadturn":
        loc, _, sc = o.matrix_world.decompose()
        attach(o, o.parent, Matrix.Translation(loc) @ Matrix.Diagonal((*sc, 1)))
    elif what == "tail":
        h = v.hinge(v.load_box()[4]).ddm
        o.ddm.tail_open = max(1, min(12, max(abs(h.lo), abs(h.hi)) * .4))
    elif what == "tip60":
        o.ddm.lo, o.ddm.hi = max(-60, o.ddm.lo), min(60, o.ddm.hi)
    elif what == "tipback":
        o.ddm.lo, o.ddm.hi = -o.ddm.hi, -o.ddm.lo
    elif what == "tyres":
        rig.measure_wheels(scene, True)
    elif what in ("textures", "levers"):
        from . import view
        s.step = "COLOURS" if what == "textures" else "KEYS" if s.kind != "attachment" else "MOVE"
        return "Opened step %d" % view.number(scene, s.step)
    elif what == "jackm":
        o = o or v.one("JACK")
        z = o.matrix_world.translation.z
        o.ddm.extra = json.dumps(dict(extra(o), jack_m=round(min(1.5, z + .17), 2)))
        return "The legs hold the plate 17 cm higher than drawn"
    elif what == "jackleg":
        build.leg_to_jack(scene, o)
    elif what == "seat":
        rig.seat_set(scene)
    elif what == "tow":
        lo, hi = rig.box_of(f)
        z = .8 if max([w.ddm.radius for w in v.wheels()] or [.5]) > .45 else .6
        rig.handle(scene, "TOW", "TOW_Point", (lo.x - .05, 0, z), f).ddm.tow = "eye" if z > .7 else "ball"
    elif what == "hitch":
        lo, hi = rig.box_of(f)
        rig.handle(scene, "HITCH", "HITCH_Eye", (hi.x - .06, 0, .8), f).ddm.hitch = "eye"
    elif what == "jack":
        h = v.one("HITCH")
        x = h.matrix_world.translation.x if h else rig.box_of(f)[1].x
        rig.handle(scene, "JACK", "JACK_Leg", (x - 1.0, .4, .9), f)
    elif what == "exit":
        M = world_of(o)
        M.translation.y = max(abs(wheel_centre(w).y) + w.ddm.width for w in v.wheels()) + .9
        M.translation.z = .3
        attach(o, f, M)
    elif what == "extra":
        for q in v.role(o.ddm.role)[1:]:
            bpy.data.objects.remove(q, do_unlink=True)
    else:
        return "Nothing to repair"
    bpy.context.view_layer.update()
    build.draw_rams(scene)
    bpy.context.view_layer.update()
    return "Repaired"
