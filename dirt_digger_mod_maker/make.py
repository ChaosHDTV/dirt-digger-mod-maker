# SPDX-License-Identifier: GPL-3.0-or-later
"""Building from scratch: ready pieces, your own wheel on every axle, cylinders and hinges put in by clicking on the model, and the brackets that go with them."""
import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from mathutils import Matrix, Vector

from . import belt, groups, live, moving, ops, rig, rules, templates, view, reach
from .model import GEOMETRY, Vehicle, axis_of, middle, owner, up, wheel_centre
from .shapes import Builder, attach, world_of

FIT = ("EAR_A", "EAR_B", "HINGE_A", "HINGE_B")               # what the add-on models and keeps in place by itself


# ---------------------------------------------------------------- brackets
def solid_part(v, o):
    """The solid part an object belongs to (a wheel counts for the frame it sits on)."""
    return next((p for p in up(o) if v.physics(p)), None) if o else None


def surface(v, part, p):
    """The nearest spot on a part's own model, or None."""
    best, dg = None, v.depsgraph()
    for o in v.details(part):
        if o.type != "MESH" or o.ddm.made in FIT or not len(o.data.polygons):
            continue
        M = world_of(o)
        ok, q, _, _ = o.closest_point_on_mesh(M.inverted() @ p, depsgraph=dg)
        if ok:
            q = M @ q
            if best is None or (q - p).length < (best - p).length:
                best = q
    return best


def lug(b, p, n, foot, t, sides, colour="Dark steel", pin=0.0, thick=0.0):
    """Plates that reach from the model (foot) to a pin at p. n: along the pin, sides: [(from, to)] along it."""
    u = p - foot
    u -= n * u.dot(n)
    u = u.normalized() if u.length > 1e-4 else (Vector((0, 0, 1)) if abs(n.z) < .9 else Vector((1, 0, 0)))
    d = min(.8, max(1.25 * t, (p - foot).dot(u)))
    w = n.cross(u)
    out = [(-1.5 * t, -d), (1.5 * t, -d)] + [(.95 * t * math.cos(a), .95 * t * math.sin(a)) for a in (math.pi * k / 8 for k in range(9))]
    for a, c in sides:
        b.loft([[p + w * x + u * y + n * e for x, y in out] for e in (a, c)], colour)
    a, c = min(x for x, _ in sides) - .25 * t, max(x for _, x in sides) + .25 * t
    b.loft([[p + w * x + u * y + n * e for x, y in ((-1.8 * t, -d - .25 * t), (1.8 * t, -d - .25 * t), (1.8 * t, -d + .2 * t), (-1.8 * t, -d + .2 * t))] for e in (a, c)], colour)
    if pin:
        b.cyl(p - n * pin, p + n * pin, thick or .36 * t, "Steel", 16)


def holder(b, foot, n, t, e, tail=False):
    """What holds one end of a cylinder, round the zero point. foot: the nearest spot of the model, n: along the pin."""
    T = t * e.mount_size
    if e.mount == "PIN":
        w = .30 * T + .08 * t
        g = (1.24 if tail else .92) * t                      # a tube that runs through hangs between the ears on its band
        lug(b, Vector(), n, foot, T, ((-g - w, -g), (g, g + w)), pin=0 if tail else g + w + .2 * t, thick=.36 * t * e.pin_size)
        for s in (-1, 1) if tail else ():
            b.cyl(n * s * t * .9, n * s * (g + w + .2 * t), .36 * t * e.pin_size, "Steel", 16)
        return
    L = foot.length
    u = foot / L if L > 1e-3 else Vector((0, 0, -1))         # towards the part
    x = (n - u * n.dot(u)).normalized() if abs(n.dot(u)) < .95 else u.orthogonal().normalized()
    y = u.cross(x)
    if e.mount == "BALL":
        R = .92 * t * e.pin_size                             # the ball's radius
        b.cyl(u * R * .98, u * max(L, R * 1.5), .55 * T, "Dark steel", 20, .8 * T)
        b.cyl(u * R * .1, u * R * 1.12, R * 1.16, "Dark steel", 24, R * .75)
        b.cyl(u * max(L - .02, R * 1.4), u * (max(L, R * 1.4) + .1 * T), 1.3 * T, "Dark steel", 24)
    else:
        far = max(L, .3 * t)
        sq = lambda s, d: [u * d + x * (s * T * i) + y * (s * T * j) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        b.loft([sq(1.25, -.1 * t), sq(1.45, far + .1 * t)], "Dark steel")
        b.loft([sq(1.9, far - .12 * t), sq(1.9, far + .1 * t)], "Dark steel")


def wanted(v):
    """{(handle, kind): (part, key, function that models it round the handle's place)}"""
    out = {}
    for a in v.role("RAM_A"):
        if a.ddm.partner is None or a.ddm.mount == a.ddm.partner.ddm.mount == "NONE":
            continue
        r = v.ram(a)
        if not r.ok:
            continue
        n, t = axis_of(r.hinge).normalized(), a.ddm.tube_r
        tail = a.ddm.draw_ram and not a.ddm.own_tube and not a.ddm.own_rod and reach.plan(r)[2] > .002
        for k, p, part, e in (("EAR_A", r.A, r.from_part, a.ddm), ("EAR_B", r.B, r.to_part, a.ddm.partner.ddm)):
            if e.mount == "NONE":
                continue

            def ear(b, p=p, part=part, n=n, t=t, e=e, tail=tail and k == "EAR_A"):
                holder(b, (surface(v, part, p) or p) - p, n, t, e, tail)
            out[a, k] = part, p, n, (t, e.mount, e.mount_size, e.pin_size, tail and k == "EAR_A"), 0, ear
    for h in v.role("HINGE"):
        part = h.ddm.target
        if not h.ddm.model or part is None or h.parent is None:
            continue
        base = v.parent_part(part)
        n, p = axis_of(h).normalized(), world_of(h).translation.copy()
        A, B = [rig.box_of(q) for q in (part, base)]
        lo, hi = max(A[0].dot(n), B[0].dot(n)), min(A[1].dot(n), B[1].dot(n))
        if hi - lo < .05:
            lo, hi = A[0].dot(n), A[1].dot(n)
        t, w = h.ddm.tube_r, hi - lo
        at = [p + n * (lo + w * q - p.dot(n)) for q in ((.18, .82) if w > 10 * t else (.5,))]
        for k, q, sides, pin in (("HINGE_A", base, ((-1.5 * t, -.6 * t), (.6 * t, 1.5 * t)), 1.75 * t), ("HINGE_B", part, ((-.5 * t, .5 * t),), 0)):
            def ears(b, q=q, sides=sides, pin=pin, at=at, n=n, p=p, t=t):
                for s in at:
                    lug(b, s - p, n, (surface(v, q, s) or s) - p, t, sides, pin=pin)
            out[h, k] = q, p, n, t, round(w, 3), ears
    return out


def fit(scene, live=False, away=()):
    """Keeps the brackets in step with their cylinders and hinges. away: cylinders whose model stays where it is for now."""
    v = Vehicle(scene)
    old = [o for o in scene.objects if o.ddm.made in FIT]
    if not old and not any(a.ddm.mount != "NONE" for a in v.role("RAM_A", "RAM_B")) and not any(h.ddm.model for h in v.role("HINGE")):
        return False
    want, have, changed = wanted(v), {}, False
    for o in old:
        k = (o.ddm.partner, o.ddm.made)
        if k in want and k not in have:
            have[k] = o
        elif not live:
            bpy.data.objects.remove(o, do_unlink=True)
            changed = True
    if changed:                                              # the list from before still names what is gone now
        want = wanted(Vehicle(scene))
    for k, (part, p, n, t, w, model) in want.items():
        o = have.get(k)
        if o is None and live or o is not None and k[0] in away:
            continue
        key = " ".join("%.3f" % x for x in (*(world_of(part).inverted() @ p), *n, w)) + str(t) + part.name
        if o is not None and o.data.get("ddm_key") == key and o.parent is part:
            continue
        b = Builder("Bracket")
        model(b)
        if o is None:
            o = bpy.data.objects.new("Bracket_%s" % k[0].name.replace("CYL_", "").replace("PIN_", ""), bpy.data.meshes.new("Bracket"))
            scene.collection.objects.link(o)
            o.ddm.made, o.ddm.partner, o.hide_select = k[1], k[0], True
        b.write(o.data)
        o.data["ddm_key"] = key
        attach(o, part, Matrix.Translation(p))
        changed = True
    return changed


class DDM_OT_own_parts(ops.Vehicled, bpy.types.Operator):
    """Turns the tube, rod and brackets that were modelled for you into ordinary objects. The add-on leaves them alone from then on, so you can change them by hand"""
    bl_idname = "ddm.own_parts"
    bl_label = "Let me change the model myself"
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc, h = context.scene, context.scene.objects.get(self.name)
        if h is None:
            return {"CANCELLED"}
        out = []
        for o in list(sc.objects):
            if o.ddm.partner is not h:
                continue
            if o.ddm.role == "RAMMESH":
                if o.ddm.made == "Tube":
                    h.ddm.own_tube = o
                else:
                    h.ddm.own_rod = o
                o.ddm.role = "RAMOWN"
            elif o.ddm.made not in FIT:
                continue
            o.ddm.made, o.ddm.partner, o.hide_select = "", None, False
            out.append(o)
        h.ddm.model = False
        for e in (h, h.ddm.partner):
            if e and e.ddm.role in ("RAM_A", "RAM_B") and e.ddm.mount != "FIXED":
                e.ddm.mount = "NONE"
        ops.refresh(sc)
        if out:
            ops.only(context, out)
            self.report({"INFO"}, "%d pieces are yours now. Press Tab on one to change its shape" % len(out))
        return {"FINISHED"}


class DDM_OT_ram_use(ops.Vehicled, bpy.types.Operator):
    """Takes the selected object as this cylinder's tube or rod. Model it where it belongs, it then moves with the cylinder"""
    bl_idname = "ddm.ram_use"
    bl_label = "Use my own model"
    name: StringProperty(options={"HIDDEN"})
    rod: BoolProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        a, v = sc.objects.get(self.name), Vehicle(sc)
        o = next((o for o in context.selected_objects if o.type == "MESH" and o.ddm.role in ("NONE", "RAMOWN")), None)
        if a is None or o is None:
            self.report({"WARNING"}, "Select your own tube or rod first, then come back to this cylinder's box")
            return {"CANCELLED"}
        end = a.ddm.partner if self.rod else a
        old = a.ddm.own_rod if self.rod else a.ddm.own_tube
        if old and old is not o:
            old.ddm.role = "NONE"
        if self.rod:
            a.ddm.own_rod = o
        else:
            a.ddm.own_tube = o
        o.ddm.role = "RAMOWN"
        attach(o, solid_part(v, end.parent) or v.frame, world_of(o))
        ops.refresh(sc)
        return {"FINISHED"}


def remodel(a):
    """Swaps a cylinder's own tube and rod for drawn ones that are as thick."""
    import numpy as np
    d, size = a.ddm, []
    for o in (d.own_tube, d.own_rod):
        P = rig.points_of([o]) if o is not None else ()
        if len(P):                                       # measured round its own middle line, away from the eye and the collar
            c = P.mean(0)
            x = np.linalg.svd(P - c, full_matrices=False)[2][0]
            s = (P - c) @ x
            q = np.linalg.norm(P - c - s[:, None] * x, axis=1)
            size.append(float(np.median(q[q > q.max() * .4])))
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            size.append(0)
    if size[0]:
        d.tube_r = size[0]
    d.rod_r = min(size[1] or d.tube_r * .7, d.tube_r * .92)
    d.own_tube = d.own_rod = None
    d.draw_ram = True
    for h in (a, d.partner):
        if h.ddm.mount == "NONE":
            h.ddm.mount = "PIN"


class DDM_OT_ram_model(ops.Vehicled, bpy.types.Operator):
    """Takes the old tube and rod away and models new ones between the two points, as thick as the old ones. All sizes and mounts can then be changed"""
    bl_idname = "ddm.ram_model"
    bl_label = "Model this cylinder new"
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        context.view_layer.update()
        a = sc.objects.get(self.name)
        r = Vehicle(sc).ram(a) if a else None
        if r is None or not r.ok:
            self.report({"WARNING"}, "This cylinder doesn't push anything yet")
            return {"CANCELLED"}
        remodel(a)
        ops.refresh(sc)
        return {"FINISHED"}


class DDM_OT_ram_fit(ops.Vehicled, bpy.types.Operator):
    """Fits tubes, rods and brackets to where the points are now"""
    bl_idname = "ddm.ram_fit"
    bl_label = "Fit the model to the points now"

    def execute(self, context):
        from . import build
        sc = context.scene
        moving.rest(sc)
        context.view_layer.update()
        live.quiet(True)
        try:
            build.draw_rams(sc, force=True)
        finally:
            live.quiet(False)
        ops.refresh(sc)
        return {"FINISHED"}


# ---------------------------------------------------------------- my own wheel
def across(o):
    """Turns a wheel whose axle doesn't point sideways, like Blender's new cylinder, which stands on its end."""
    lo, hi = rig.box_of(o)
    d = hi - lo
    k = min(range(3), key=lambda i: d[i])
    if k == 1 or d[k] > .8 * sorted(d)[1]:
        return False
    c = (lo + hi) / 2
    R = Matrix.Rotation(math.pi / 2, 4, "Z" if k == 0 else "X")
    attach(o, o.parent, Matrix.Translation(c) @ R @ Matrix.Translation(-c) @ world_of(o))
    return True


def copy_wheel(scene, o, at):
    """A copy with the same mesh at another place. On the other side it is turned round, so the rim looks outward."""
    c = world_of(o) @ Vector(o.ddm.center)
    R = Matrix.Rotation(math.pi if at.y * c.y < 0 else 0, 4, "Z")
    new = {}
    for q in [o] + [x for x in o.children_recursive if x.ddm.role == "NONE"]:
        n = q.copy()
        scene.collection.objects.link(n)
        attach(n, new.get(q.parent, q.parent), Matrix.Translation(at) @ R @ Matrix.Translation(-c) @ world_of(q))
        new[q] = n
    return new[o]


def rig_wheel(scene, o, side, axles, gap, pair, ground, steer, drive):
    """One modelled wheel becomes whole axles. Returns the wheels."""
    scene.ddm.active = True
    turned = across(o)
    rig.wheel(scene, o)
    c, r = world_of(o) @ Vector(o.ddm.center), o.ddm.radius
    s = 1 if c.y >= 0 else -1
    to = Vector((c.x, s * side, r if ground else c.z))
    attach(o, o.parent, Matrix.Translation(to - c) @ world_of(o))
    o.ddm.steer, o.ddm.drive = steer, drive
    out = [o]
    for k in range(axles):
        for q in ((s, -s) if pair else (s,)):
            if k or q != s:
                out.append(copy_wheel(scene, o, Vector((to.x - k * gap, q * side, to.z))))
    return out, turned


class DDM_OT_rig_wheel(ops.Base, bpy.types.Operator):
    """Makes working wheels of the wheel you modelled: measured, set in place, copied to the other side and to more axles"""
    bl_idname = "ddm.rig_wheel"
    bl_label = "Rig my wheel"
    side: FloatProperty(name="Distance from the middle", description="From the middle of the vehicle to the middle of the wheel", default=1.0, min=.1, max=3, unit="LENGTH")
    pair: BoolProperty(name="Same wheel on the other side", default=True)
    axles: IntProperty(name="Axles in a row", default=1, min=1, max=6)
    gap: FloatProperty(name="Distance between them", default=1.35, min=.2, max=12, unit="LENGTH")
    ground: BoolProperty(name="Stand it on the ground", default=True)
    steer: BoolProperty(name="Steers", default=False)
    drive: EnumProperty(name="Driven", items=[("NO", "Rolls", ""), ("4WD", "In 4WD", ""), ("YES", "Driven", "")], default="YES")

    def invoke(self, context, event):
        o = next((o for o in [context.object] + list(context.selected_objects) if o and o.type in GEOMETRY and o.select_get()), None)
        if o is None:
            self.report({"WARNING"}, "Click the wheel you modelled first")
            return {"CANCELLED"}
        moving.rest(context.scene)
        lo, hi = rig.box_of(o)
        d = sorted(hi - lo)
        y = abs((lo.y + hi.y) / 2)
        n = len(Vehicle(context.scene).wheels())
        self.side = y if y > .2 else 1.0
        self.gap = max(.3, round(d[2] * 1.27, 2))
        trailer = context.scene.ddm.kind == "trailer"
        self.steer, self.drive = not n and not trailer, "NO" if trailer else "YES" if n else "4WD"
        return context.window_manager.invoke_props_dialog(self, width=340, confirm_text="Rig it")

    def draw(self, context):
        c = self.layout.column()
        c.use_property_split = True
        for k in ("pair", "side", "axles"):
            c.prop(self, k)
        if self.axles > 1:
            c.prop(self, "gap")
        c.prop(self, "ground")
        if context.scene.ddm.kind == "wheeled":
            c.prop(self, "steer")
            c.prop(self, "drive")

    def execute(self, context):
        sc = context.scene
        if not rules.rolls(sc.ddm.kind):
            self.report({"WARNING"}, "Only trucks, tractors and trailers have wheels")
            return {"CANCELLED"}
        objs = [o for o in context.selected_objects if o.type in GEOMETRY]
        if not objs:
            self.report({"WARNING"}, "Click the wheel you modelled first")
            return {"CANCELLED"}
        moving.rest(sc)
        root = context.object if context.object in objs else max(objs, key=lambda o: len(o.data.vertices) if o.type == "MESH" else 0)
        rig.join_under(rig.top_of(objs, sc), root)
        out, turned = rig_wheel(sc, root, self.side, self.axles, self.gap, self.pair, self.ground, self.steer, self.drive)
        ops.refresh(sc)
        ops.only(context, out)
        self.report({"INFO"}, "%d wheels, %.2f m high and %.2f m wide%s" % (len(out), out[0].ddm.radius * 2, out[0].ddm.width, ". It was turned so it can roll forward" if turned else ""))
        return {"FINISHED"}


# ---------------------------------------------------------------- ready pieces
def ladder(scene, c, length, width, top, height):
    """A truck frame: two beams with flanges and cross members."""
    b = Builder("Frame", *c)
    z0, z1, h = top - height, top, width / 2
    for s in (-1, 1):
        a, e = sorted((s * (h - .012), s * h))
        b.box(-length / 2, length / 2, a, e, z0, z1, "Dark grey", 0)
        a, e = sorted((s * (h - .08), s * h))
        for z in (z0, z1 - .012):
            b.box(-length / 2, length / 2, a, e, z, z + .012, "Dark grey", 0)
    n = max(2, round(length / 1.1))
    for k in range(n + 1):
        x = -length / 2 + .06 + k * (length - .12) / n
        b.box(x - .05, x + .05, -h + .01, h - .01, z0 + .02, z1 - .03, "Dark grey")
    o = b.object(scene)
    rig.mark(scene, [o], "FRAME", o)
    o.ddm.mass = round(160 * length + 2500 if scene.ddm.kind == "wheeled" else 140 * length, -1)
    return o


def rear_top(v):
    """Top of the frame in its rear half, where a bed goes."""
    P = v.points(v.frame)
    if not len(P):
        return 1.0
    m = (P[:, 0].min() + P[:, 0].max()) / 2
    return float(P[P[:, 0] < m][:, 2].max())


def add(scene, kind, p):
    """Adds a ready piece. Returns the new objects to select."""
    s = scene.ddm
    c = (p.paint, rules.COLOUR[p.paint]), (p.second, rules.COLOUR[p.second])
    v, was = Vehicle(scene), set(scene.objects)
    f = v.frame
    if kind == "FRAME":
        ladder(scene, c, p.length, p.width, p.height, .26)
    elif kind == "WHEELS":
        me = templates.wheel_mesh(scene, "Wheel", c, p.radius, p.tyre, p.radius * .57, p.twin, p.lugs)
        for k in range(p.axles):
            x = p.at - k * p.gap
            for q in (1, -1):
                w = templates.put_wheel(scene, f, "Wheel", me, (x, q * p.side, p.radius), p.radius, p.tyre, p.steer, p.drive)
                w.ddm.auto_tyre = True
            if p.beam:
                b = Builder("Axle", *c)
                templates.axle(b, 0, 0, p.side - p.tyre * .3, .06, p.drive != "NO")
                b.object(scene, (0, 0, 0), None)
                o = next(o for o in scene.objects if o not in was and o.name.startswith("Axle") and o.parent is None)
                attach(o, f, Matrix.Translation((x, 0, p.radius)))
                o.ddm.axle_in, o.ddm.axle_of = "YES", w
    elif kind in ("BED", "TUB", "DECK"):
        if scene.ddm.kind == "tracked":                      # on the upper body that turns, if there is one
            f = belt.turntable(Vehicle(scene)) or f
        x1 = p.at + p.length / 2
        x0, z = x1 - p.length, p.height
        if kind != "DECK":
            templates.tipper_bed(scene, c, f, x0, x1, z, p.wall, Vector((x0 + .42, 0, z - .23)), kind == "BED")
        else:
            b = Builder("Deck", *c)
            templates.deck(b, x0, x1, z, z - .26)
            b.object(scene, ((x0 + x1) / 2, 0, z), f).ddm.fixed = "DECK"
        if p.rings:
            from . import points
            bpy.context.view_layer.update()
            points.ring_rows(scene, max(2, p.rings))
            bpy.context.view_layer.update()
            for h in points.have(scene, "TIE"):
                points.build(scene, h)
    elif kind == "RAMPS":
        from . import points
        lo, hi = rig.box_of(f)
        h = points.deck_at(v, f, lo.x + .3, .3)[1]
        L = max(.6, p.length)
        for s in (0,) if p.one_wide else (1, -1):
            b = Builder("Ramp", *c)                          # stands upright, its driving side looks forward
            w = p.width / 2
            for q in (-1, 1):
                a, e = sorted((q * w, q * (w - .06)))
                b.box(-.10, 0, a, e, 0, L, "Paint", .006)
            n = max(3, round(L / .22))
            for k in range(n):
                z = .05 + k * (L - .10) / (n - 1)
                b.box(-.07, -.01, -w + .06, w - .06, z - .025, z + .025, "Dark steel", .004)
            b.cyl((-.03, -w - .04, 0), (-.03, w + .04, 0), .028, "Steel", 16)
            at = Vector((lo.x - .02, s * p.side, h))
            b.object(scene, (0, 0, 0), None)
            o = next(o for o in scene.objects if o not in was and o.name.startswith("Ramp") and o.parent is None and o.ddm.role == "NONE")
            attach(o, f, Matrix.Translation(at))
            bpy.context.view_layer.update()
            rig.mark(scene, [o], "MOVING", o)
            o.ddm.ramp, o.ddm.ramp_speed, o.ddm.mass = True, 20 if p.one_wide else 24, round(55 * L * (2 * w + .3), -1)
            rig.hinge(scene, o, at + Vector((-.03, 0, 0)), -115, 0, name="PIN_Ramp%s" % {0: "", 1: "L", -1: "R"}[s])
            bpy.context.view_layer.update()
            from . import check
            d = check.ramp_down(Vehicle(scene), o)
            if d:
                Vehicle(scene).hinge(o).ddm.lo = d
    elif kind == "CAB":
        if scene.ddm.kind == "tracked":
            f = belt.turntable(Vehicle(scene)) or f
        templates.cab(scene, c, f, 0.0)
        for o in [o for o in scene.objects if o not in was and (o.parent is f or o.parent is None)]:
            attach(o, f, Matrix.Translation((p.at, 0, p.height - 1.2)) @ world_of(o))
        bpy.context.view_layer.update()
        if not Vehicle(scene).one("SEAT"):
            rig.seat_set(scene)
    elif kind in ("BOX", "TUBE"):
        b = Builder("Box" if kind == "BOX" else "Tube", *c)
        if kind == "BOX":
            b.box(-p.length / 2, p.length / 2, -p.width / 2, p.width / 2, 0, p.wall, "Paint", .01)
        else:
            b.cyl((0, -p.width / 2, 0), (0, p.width / 2, 0), p.radius, "Paint", 32)
        at = scene.cursor.location if scene.cursor.location.length > .01 else Vector((p.at, 0, p.height))
        b.object(scene, (0, 0, 0), None)
        o = next(o for o in scene.objects if o not in was)
        attach(o, f, Matrix.Translation(at))
    ring = {o.ddm.partner for o in scene.objects if o.ddm.role == "TIE"}
    return [o for o in scene.objects if o not in was and o not in ring and o.ddm.role not in ("RAMMESH", "HINGE", "RAM_A", "RAM_B", "LOAD", "SEAT", "CAM", "EXIT", "TIE", "HELPER") and o.ddm.fixed != "GATE"]


KINDS = {"FRAME": "Ladder frame", "WHEELS": "Wheels with axle", "BED": "Tipping bed", "TUB": "Fixed bed", "DECK": "Flat deck", "CAB": "Cab", "RAMPS": "Loading ramps", "BOX": "Plain box", "TUBE": "Plain tube"}


class DDM_OT_add(ops.Base, bpy.types.Operator):
    """Adds a ready piece, already rigged. You can change its shape like any model"""
    bl_idname = "ddm.add"
    bl_label = "Add a ready piece"
    kind: StringProperty(default="FRAME", options={"HIDDEN"})
    paint: EnumProperty(name="Paint", items=ops.COLOURS, default="Petrol")
    second: EnumProperty(name="Second colour", items=ops.COLOURS, default="Silver")
    length: FloatProperty(name="Length", default=7, min=.05, max=20, unit="LENGTH")
    width: FloatProperty(name="Width", default=.86, min=.02, max=4, unit="LENGTH")
    height: FloatProperty(name="Height above the ground", default=1.0, min=.05, max=5, unit="LENGTH")
    wall: FloatProperty(name="Height", default=1.0, min=.02, max=3, unit="LENGTH")
    at: FloatProperty(name="Place along the vehicle", default=0, min=-15, max=15, unit="LENGTH")
    radius: FloatProperty(name="Radius", default=.53, min=.02, max=2.5, unit="LENGTH")
    tyre: FloatProperty(name="Tyre width", default=.31, min=.05, max=1.5, unit="LENGTH")
    side: FloatProperty(name="Distance from the middle", default=1.02, min=.2, max=3, unit="LENGTH")
    twin: BoolProperty(name="Twin tyres", default=False)
    lugs: IntProperty(name="Farm lugs", default=0, min=0, max=40)
    axles: IntProperty(name="Axles in a row", default=1, min=1, max=6)
    gap: FloatProperty(name="Distance between them", default=1.35, min=.3, max=12, unit="LENGTH")
    beam: BoolProperty(name="With an axle beam", default=True)
    rings: IntProperty(name="Tie-down rings per side", description="Puts them along both edges. 0: none", default=0, min=0, max=8)
    one_wide: BoolProperty(name="One wide ramp", default=False)
    steer: BoolProperty(name="Steers", default=False)
    drive: EnumProperty(name="Driven", items=[("NO", "Rolls", ""), ("4WD", "In 4WD", ""), ("YES", "Driven", "")], default="YES")
    SHOW = {"FRAME": ("length", "width", "height"), "WHEELS": ("radius", "tyre", "twin", "lugs", "side", "axles", "gap", "at", "beam", "steer", "drive"), "BED": ("length", "wall", "height", "at", "rings"), "TUB": ("length", "wall", "height", "at", "rings"),
            "DECK": ("length", "height", "at", "rings"), "CAB": ("at", "height"), "RAMPS": ("one_wide", "length", "width", "side"), "BOX": ("length", "width", "wall"), "TUBE": ("radius", "width")}

    def wrong(self, v):
        kind = v.s.kind
        if self.kind not in rules.pieces(kind):
            return "That piece doesn't go on %s" % {"tracked": "a tracked machine", "attachment": "a tool", "trailer": "a trailer"}.get(kind, "this machine")
        if self.kind != "FRAME" and v.frame is None and kind != "attachment":
            return "Add a frame first, or mark your own body as the frame"
        if self.kind == "FRAME" and v.frame is not None:
            return "This vehicle has a frame already"
        if self.kind in ("BED", "TUB") and v.bed() is not v.frame:
            return "This vehicle has a bed already. Click it to switch between fixed and tipping"
        return ""

    def guess(self, sc):
        v = Vehicle(sc)
        if v.frame is None:
            return
        lo, hi = rig.box_of(v.frame)
        top, ws, trailer = rear_top(v), v.wheels(), sc.ddm.kind == "trailer"
        if self.kind == "WHEELS":
            if ws:
                a = min(ws, key=lambda w: wheel_centre(w).x)
                self.radius, self.tyre, self.side = a.ddm.radius, a.ddm.width, abs(wheel_centre(a).y)
                self.at = max(lo.x + .9, wheel_centre(a).x - 1.35) if len(v.axles()) > 1 or trailer else lo.x + 1.2
            else:
                self.at = hi.x - 1.1 if not trailer else lo.x + (hi.x - lo.x) * .45
            self.gap = round(self.radius * 2.55, 2)
            self.steer, self.drive = not ws and not trailer, "NO" if trailer else "YES" if ws else "4WD"
        elif self.kind in ("BED", "TUB", "DECK"):
            on = belt.turntable(v) if sc.ddm.kind == "tracked" else None
            if on is not None:
                lo, hi = rig.box_of(on)
                top = v.hinge(on).matrix_world.translation.z + .25
            room = hi.x - lo.x - (2.2 if not trailer else .4)
            self.length, self.height = max(1.5, round(room, 1)), round(top + {"BED": .352, "TUB": .20, "DECK": .27}[self.kind], 3)
            self.at = lo.x + self.length / 2
            self.rings = 0 if self.kind == "BED" else min(8, max(2, int((self.length - .6) / 1.2) + 1))     # a good metre apart
        elif self.kind == "RAMPS":
            from . import points
            y, z = points.deck_at(v, v.frame, lo.x + .3, .3)
            self.length, self.width = round(min(3.2, max(.8, z * 2.3)), 1), .45
            self.side = max(.3, round(y - .25, 2))
        elif self.kind == "CAB":
            self.at, self.height = hi.x - 1.25, round(top + .18, 2)
        else:
            self.length, self.width, self.wall, self.radius = 1.0, .6, .5, .15
            self.height, self.at = top, (lo.x + hi.x) / 2

    def invoke(self, context, event):
        moving.rest(context.scene)
        bad = self.wrong(Vehicle(context.scene))
        if bad:
            self.report({"WARNING"}, bad)
            return {"CANCELLED"}
        if self.kind == "FRAME":
            self.length, self.width, self.height = 7 if context.scene.ddm.kind == "wheeled" else 6, .86, 1.02
        self.guess(context.scene)
        return context.window_manager.invoke_props_dialog(self, width=340, title=KINDS[self.kind], confirm_text="Add it")

    def draw(self, context):
        c = self.layout.column()
        c.use_property_split = True
        for k in self.SHOW[self.kind]:
            if k == "side" and self.kind == "RAMPS" and self.one_wide or k == "gap" and self.axles < 2 or k in ("steer", "drive") and context.scene.ddm.kind == "trailer":
                continue
            c.prop(self, k)
        c.prop(self, "paint")
        c.prop(self, "second")

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        bad = self.wrong(Vehicle(sc))
        if bad:
            self.report({"WARNING"}, bad)
            return {"CANCELLED"}
        if self.kind == "RAMPS" and self.one_wide and self.width < 1:
            self.width = max(1.0, self.side * 2 + .3)
        sc.ddm.active = True
        live.quiet(True)
        try:
            out = add(sc, self.kind, self)
        finally:
            live.quiet(False)
        if self.kind == "RAMPS":
            context.view_layer.update()
            groups.auto(sc)                                  # a new left and right ramp work as one
        ops.refresh(sc)
        ops.only(context, out)
        return {"FINISHED"}


class DDM_OT_scratch(ops.Base, bpy.types.Operator):
    """An empty scene of its own with a frame to build on. Your other scenes stay as they are"""
    bl_idname = "ddm.scratch"
    bl_label = "Build from scratch"
    kind: EnumProperty(name="This is a", items=[("wheeled", "Truck or tractor", "Has an engine and a driver"), ("trailer", "Trailer", "Is pulled by another vehicle")])
    name: StringProperty(name="Name", default="My Vehicle")
    frame: BoolProperty(name="With a ladder frame", description="Off: the scene stays empty and you model the body yourself", default=True)
    length: FloatProperty(name="Frame length", default=7, min=1, max=20, unit="LENGTH")
    height: FloatProperty(name="Top above the ground", default=1.02, min=.2, max=4, unit="LENGTH")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=340, confirm_text="Start")

    def draw(self, context):
        c = self.layout.column()
        c.prop(self, "kind", expand=True)
        c.use_property_split = True
        c.prop(self, "name")
        c.prop(self, "frame")
        if self.frame:
            c.prop(self, "length")
            c.prop(self, "height")

    def execute(self, context):
        sc = bpy.data.scenes.new(self.name)
        sc.unit_settings.system = "METRIC"
        if context.window:
            context.window.scene = sc
        s = sc.ddm
        s.active, s.kind, s.auto_drive, s.name = True, self.kind, True, self.name
        s.shelf = "truck" if self.kind == "wheeled" else "trailer"
        if self.frame:
            c = ("Petrol", rules.COLOUR["Petrol"]), ("Silver", rules.COLOUR["Silver"])
            live.quiet(True)
            ladder(sc, c, self.length, .86, self.height, .26)
            live.quiet(False)
        ops.refresh(sc)
        ops.look_at(context)
        s.tab = "BUILD"
        view.tidy(context)
        return {"FINISHED"}


# ---------------------------------------------------------------- clicking on the model
WAYS = {
    "RAM": ("Click where the cylinder's lower end sits", "Now click where its rod end sits, on the other part"),
    "PAIR": ("Click where the cylinder's lower end sits (the other side follows)", "Now click where its rod end sits, on the other part"),
    "HINGE": ("Click the spot the part turns on",), "REAR": ("Click the rear edge, where the dirt runs out",), "FRONT": ("Click the inside of the front wall",),
    "FLOOR": ("Click the floor the dirt lies on",), "TOP": ("Click the top edge of the side wall",),
}
hint = ""                                                    # shown big in the view while something is picked


def put_ram(scene, one, two, pair):
    """A cylinder between two clicked spots (place, direction out of the surface, object). Returns (cylinders, what went wrong)."""
    v = Vehicle(scene)
    P = [solid_part(v, h[2]) for h in (one, two)]
    if None in P:
        return [], "Click on parts of the vehicle"
    if P[0] is P[1]:
        return [], "Both ends are on \"%s\". Click once on the part that moves and once on the part it hangs on" % P[0].name
    if v.hinge(P[1]) and P[0] in list(up(P[1])):
        a, b = 0, 1
    elif v.hinge(P[0]) and P[1] in list(up(P[0])):
        a, b = 1, 0
    else:
        return [], "\"%s\" has no hinge on \"%s\". Mark it as a moving part first" % (P[1].name, P[0].name)
    part, base, h = P[b], P[a], v.hinge(P[b])
    t = .09 if part.ddm.role == "BED" else .045
    A, B = [Vector(q[0]) + Vector(q[1]) * t * 1.7 for q in ((one, two)[a], (one, two)[b])]
    if h.ddm.axis == "y":
        y = (A.y + B.y) / 2
        if pair and abs(y) < .15:
            y = .35
        elif not pair and abs(y) < .12:
            y = 0
        A.y = B.y = y
    out = []
    n = {"BED": "Hoist"}.get(part.ddm.role, part.name.replace(".", "_"))
    for s, e in (((1, "_L"), (-1, "_R")) if pair else ((1, ""),)):
        nm, k = n + e, 2
        while "CYL_%s_A" % nm in scene.objects:
            nm, k = "%s%s%d" % (n, e, k), k + 1
        q = Vector((1, s, 1))
        r = rig.ram(scene, nm, A * q, B * q, base, part, "tip" if part.ddm.role == "BED" else "boom", 8 if part.ddm.role == "BED" else 3, t)
        r.ddm.mount = r.ddm.partner.ddm.mount = "PIN"
        out.append(r)
    return out, ""


def put_hinge(scene, part, p):
    h = Vehicle(scene).hinge(part)
    M, (lo, hi) = world_of(h), rig.box_of(part)
    i = "xyz".index(h.ddm.axis)
    p = Vector(p)
    p[i] = (lo[i] + hi[i]) / 2
    M.translation = p
    attach(h, h.parent, M)
    return h


def put_dump(scene, what, p):
    """Moves one edge of the box the dirt lies in."""
    v = Vehicle(scene)
    c, l, w, h, _ = v.load_box()
    x0, x1, z0, z1 = c.x, c.x + l, c.z, c.z + h
    if what == "REAR":
        x0 = min(p.x, x1 - .2)
    elif what == "FRONT":
        x1 = max(p.x, x0 + .2)
    elif what == "FLOOR":
        z0 = min(p.z, z1 - .1)
    else:
        z1 = max(p.z, z0 + .1)
    b = v.one("LOAD")
    k = b.empty_display_size * 2
    attach(b, b.parent, Matrix.Translation(((x0 + x1) / 2, c.y, (z0 + z1) / 2)) @ Matrix.Diagonal(((x1 - x0) / k, w / k, (z1 - z0) / k, 1)))
    return b


def ray(context, event, past=("SHAPE", "RAMMESH")):
    """(place, direction, object) under the mouse, past the see-through blocks."""
    from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
    for a in context.screen.areas:
        r = next((r for r in a.regions if r.type == "WINDOW" and a.type == "VIEW_3D" and r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height), None)
        if r is None:
            continue
        q = event.mouse_x - r.x, event.mouse_y - r.y
        rv = a.spaces.active.region_3d
        p, d = region_2d_to_origin_3d(r, rv, q), region_2d_to_vector_3d(r, rv, q)
        for _ in range(60):
            ok, at, n, _, o, _ = context.scene.ray_cast(context.evaluated_depsgraph_get(), p, d)
            if not ok:
                return None
            if o.original.ddm.role not in past and o.original.ddm.made not in FIT:
                return at.copy(), (n if n.dot(d) < 0 else -n).copy(), o.original
            p = at + d * .002
    return None


class DDM_OT_pick(ops.Vehicled, bpy.types.Operator):
    """Click the spots right on the model. Esc stops, the view can still be turned"""
    bl_idname = "ddm.pick"
    bl_label = "Click it on the model"
    what: StringProperty(options={"HIDDEN"})

    def invoke(self, context, event):
        global hint
        sc = context.scene
        moving.rest(sc)
        v = Vehicle(sc)
        self.part = None
        if self.what == "HINGE":
            p = ops.part_of(context)
            if p is None or v.hinge(p) is None:
                self.report({"WARNING"}, "Click the part that turns first, for example the bed")
                return {"CANCELLED"}
            self.part = p.name
        elif self.what in ("RAM", "PAIR"):
            if not any(v.hinge(p) for p in v.role("BED", "MOVING", "GATE")):
                self.report({"WARNING"}, "Nothing has a hinge yet. Mark a part as the bed or a moving part first")
                return {"CANCELLED"}
        elif v.one("LOAD") is None:
            bpy.ops.ddm.place(what="LOAD")
        self.hits, self.scene = [], sc
        hint = WAYS[self.what][0]
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        view.redraw()
        return {"RUNNING_MODAL"}

    def stop(self, context):
        global hint
        hint = ""
        context.window.cursor_modal_restore()
        view.redraw()

    def cancel(self, context):
        self.stop(context)

    def hit(self, context, event):
        return ray(context, event)

    def modal(self, context, event):
        global hint
        if event.type in ("ESC", "RIGHTMOUSE") and event.value == "PRESS" or context.scene is not self.scene:
            self.stop(context)
            return {"CANCELLED"}
        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return {"PASS_THROUGH"} if event.type in ("MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "MOUSEMOVE", "INBETWEEN_MOUSEMOVE", "TIMER", "TRACKPADPAN", "TRACKPADZOOM") or event.type.startswith("NUMPAD") else {"RUNNING_MODAL"}
        from . import cut
        h = None if cut.on_menu(context, event) else self.hit(context, event)
        if h is None:
            hint = "That was beside the model. " + WAYS[self.what][len(self.hits)]
            view.redraw()
            return {"RUNNING_MODAL"}
        self.hits.append(h)
        if len(self.hits) < len(WAYS[self.what]):
            hint = WAYS[self.what][len(self.hits)]
            view.redraw()
            return {"RUNNING_MODAL"}
        sc = context.scene
        if self.what in ("RAM", "PAIR"):
            out, bad = put_ram(sc, *self.hits, self.what == "PAIR")
            if bad:
                self.hits.pop()
                hint = bad
                view.redraw()
                return {"RUNNING_MODAL"}
            out = [a.ddm.partner for a in out] + out
        elif self.what == "HINGE":
            out = [put_hinge(sc, sc.objects[self.part], h[0])]
        else:
            out = [put_dump(sc, self.what, h[0])]
        self.stop(context)
        ops.refresh(sc)
        ops.only(context, out)
        return {"FINISHED"}


class DDM_OT_dump_fit(ops.Vehicled, bpy.types.Operator):
    """Measures the bed and lays the dirt box into it again"""
    bl_idname = "ddm.dump_fit"
    bl_label = "Fit it to the bed"

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        v = Vehicle(sc)
        old = v.one("LOAD")
        part = owner(old) if old else v.bed()
        if part is v.frame:
            part = v.deck()
        if part is None:
            self.report({"WARNING"}, "Add or mark a bed first")
            return {"CANCELLED"}
        keep = (old.ddm.tail_open, old.ddm.tail_lip) if old else None
        if old:
            bpy.data.objects.remove(old, do_unlink=True)
        b = rig.load_box(sc, part)
        if keep:
            b.ddm.tail_open, b.ddm.tail_lip = keep
        ops.refresh(sc)
        ops.only(context, [b])
        return {"FINISHED"}


classes = (DDM_OT_own_parts, DDM_OT_ram_use, DDM_OT_ram_model, DDM_OT_ram_fit, DDM_OT_rig_wheel, DDM_OT_add, DDM_OT_scratch, DDM_OT_pick, DDM_OT_dump_fit)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
