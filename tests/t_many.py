"""All four tools on any vehicle: blender -b -P t_many.py -- name name ... ; a name is a finished mod, or TIPPER:LUMP / TIPPER:SPLIT / TIPPER:MIRROR for models built in other ways."""
import os, sys, json, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy, bmesh
import numpy as np
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, cut, lighter, loose, shelf, stretch
from dirt_digger_mod_maker.model import Vehicle
names = sys.argv[sys.argv.index("--") + 1:]
os.environ["DDM_SHELF"] = os.path.join(boot.OUT, "shelf_" + names[0].replace(":", "_"))
bad = []
tag = ""


def ok(what, good, more=""):
    print("  ok   " if good else "  FAIL ", tag, what, "" if good else str(more)[:700])
    if not good:
        bad.append(tag + " " + what)


import re
warns = lambda sc: {re.sub(r"[\d.,]+", "#", p.text) for p in check.run(sc) if p.level == "WARN"}       # what it warns of, whatever the numbers
stops = lambda sc: {p.text for p in check.run(sc) if p.level == "STOP"}


def odd(sc, how):
    """The same vehicle, modelled another way."""
    v = Vehicle(sc)
    for p in v.parts():
        for o in v.details(p):
            if o.type != "MESH" or not len(o.data.polygons):
                continue
            me = o.data
            if how == "LUMP" and o is v.frame:               # all of it one skin, like a scan or a sculpt
                for k in list(o.children):
                    pass
                m = o.modifiers.new("r", "REMESH")
                m.mode, m.voxel_size = "VOXEL", .035
                bpy.context.view_layer.update()
                new = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
                o.modifiers.remove(m)
                o.data = new
            elif how == "SPLIT":                             # every face on its own, like many downloads
                b = bmesh.new()
                b.from_mesh(me)
                bmesh.ops.split_edges(b, edges=b.edges)
                b.to_mesh(me)
                b.free()
            elif how == "MIRROR":                            # a mirrored and stretched object, flat shading
                S = Matrix.Diagonal((-2, .5, 1, 1))
                kids = [(k, k.matrix_world.copy()) for k in o.children]
                me.transform(S.inverted())
                o.matrix_world = o.matrix_world @ S
                bpy.context.view_layer.update()
                for k, W in kids:
                    k.matrix_world = W
                if "custom_normal" in me.attributes:
                    me.attributes.remove(me.attributes["custom_normal"])
                me.polygons.foreach_set("use_smooth", np.zeros(len(me.polygons), bool))
            o.data.update()
    loose.forget()
    bpy.context.view_layer.update()


def load(name):
    kind, _, how = name.partition(":")
    if kind in ("TIPPER", "FLATBED", "TRAILER"):
        bpy.ops.ddm.template(kind=kind)
    else:
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, kind + ".zip"))
    sc = bpy.context.scene
    if how:
        odd(sc, how)
    return sc


def ship(sc, name):
    f = os.path.join(boot.OUT, "many_%s.zip" % name.replace(":", "_").lower())
    try:
        build.export(sc, f)
    except Exception as e:
        return "no export: " + str(e), ""
    a, b = boot.official(f), boot.game_rules(f)
    return "" if a[0] else a[1][-500:], "" if b[0] else b[1][-400:]


def rays(sc):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    v = Vehicle(sc)
    P = np.concatenate([loose.read(o.data)[0] @ np.array(o.matrix_world)[:3, :3].T + np.array(o.matrix_world)[:3, 3] for p in v.parts() for o in v.details(p) if o.type == "MESH" and len(o.data.vertices)])
    return dg, Vector((P.min(0) + P.max(0)) / 2), float(np.linalg.norm(P.max(0) - P.min(0)) / 2)


def sights(sc, mid, r):
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for d in lighter.fibonacci(22):
        d = Vector(d)
        u = d.orthogonal().normalized()
        w = d.cross(u)
        for x in np.linspace(-r, r, 80):
            for y in np.linspace(-r, r, 80):
                h = sc.ray_cast(dg, mid - d * 3 * r + u * x + w * y, d)
                out.append((h[1] - mid + d * 3 * r).dot(d) if h[0] else 99)
    return np.array(out)


def one(name):
    sc = load(name)
    v = Vehicle(sc)
    s0, n0, w0 = stops(sc), lighter.count(sc), warns(sc)
    e0 = ship(sc, name)
    pcs = loose.pieces(v.frame.data)[1]
    print("  ==", tag, n0, "triangles,", pcs, "pieces in the frame, bends" if v.bends() is not None else "pieces in the frame", "| at the start:", sorted(s0), [x[-160:] for x in e0 if x])
    # longer, shorter
    if v.bends() is None:
        for what, d in (("ALL", .6), ("BED", .5)):
            if what == "BED" and not stretch.has_bed(sc):
                continue
            l0 = stretch.length(sc, what)
            t = time.time()
            a = stretch.change(sc, what, d)
            print("      %s +%.2f gave %.3f in %.1f s; %s" % (what, d, a, time.time() - t, stretch.why(sc)))
            ok(what + " longer", abs(a - d) < 1e-3 and abs(stretch.length(sc, what) - l0 - a) < .02, (a, l0, stretch.length(sc, what)))
            ok(what + " longer: nothing new is wrong", stops(sc) <= s0, stops(sc) - s0)
            hits = {x for x in warns(sc) - w0 if " runs into " in x}                # a crane stands elsewhere above a longer frame: true, and it says so
            ok(what + " longer: no new warning", warns(sc) <= w0 | hits, warns(sc) - w0)
            if hits:
                print("      reaches differently now:", hits)
            b = stretch.change(sc, what, -a)
            ok(what + " back again", abs(stretch.length(sc, what) - l0) < .02, (b, l0, stretch.length(sc, what)))
            ok(what + " back: nothing new is wrong", stops(sc) <= s0, stops(sc) - s0)
        c = stretch.change(sc, "ALL", -.3)
        ok("shorter: nothing new is wrong", stops(sc) <= s0, stops(sc) - s0)
        ok("shorter: no new warning", warns(sc) <= w0, warns(sc) - w0)
        print("      ALL -0.30 gave %.3f" % c)
        stretch.change(sc, "ALL", -c)
    else:
        ok("bends: says why it can't", stretch.change(sc, "ALL", .5) == 0 and stretch.why(sc))
    # cut pieces out
    f = Vehicle(sc).frame
    at, n = loose.pieces(f.data)
    lo, hi = loose.bounds(loose.world(f), at, n)
    size = (hi - lo).max(1)
    k = [int(i) for i in np.argsort(-size)[1:40:13]]
    n1 = lighter.count(sc)
    if k:
        r = bpy.ops.ddm.cut(spots=json.dumps([[f.name, i] for i in k]))
        o = bpy.context.object
        ok("pieces cut out", r == {"FINISHED"} and o is not f and o.parent is f and lighter.count(sc) == n1, (r, o, n1, lighter.count(sc)))
        ok("cut: nothing new is wrong", stops(sc) <= s0, stops(sc) - s0)
        bpy.ops.ddm.piece_end(what="BACK")
        ok("and put back", lighter.count(sc) == n1 and abs(loose.pieces(Vehicle(sc).frame.data)[1] - n) <= 2, (lighter.count(sc), n1, n, loose.pieces(Vehicle(sc).frame.data)[1]))
    else:
        print("      nothing to cut: one piece")
    # lighter
    dg, mid, r = rays(sc)
    a = sights(sc, mid, r)
    t = time.time()
    L = lighter.lighten(sc, 60)
    print("      lighter %d -> %d in %.1f s, worst %.1f mm" % (L["before"], L["after"], time.time() - t, lighter.last["worst_mm"]))
    bpy.context.view_layer.update()
    b = sights(sc, mid, r)
    seen = (a < 99) | (b < 99)
    far = float((np.abs(a - b)[seen] > .03).mean())
    ok("lighter: looks the same from all around", far < .008, far)
    print("      sight lines that differ: %.2f %%" % (far * 100))
    ok("lighter: not heavier", L["after"] <= L["before"], L)
    ok("lighter: nothing new is wrong", stops(sc) <= s0, stops(sc) - s0)
    ok("lighter: no new warning", warns(sc) <= w0, warns(sc) - w0)
    lighter.keep(sc)
    e1 = ship(sc, name)
    ok("the kit's checker", not e1[0] or e0[0], e1[0])
    ok("the game's rules", not e1[1] or e0[1], e1[1])
    # onto the shelf and to another vehicle
    v = Vehicle(sc)
    part = v.deck() if v.deck() is not v.frame else next((p for p in v.parts() if p is not v.frame and p.ddm.role != "WHEEL"), None)
    if part is None:
        print("      no part for the shelf")
        return
    for o in sc.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = part
    part.select_set(True)
    was = set(os.listdir(os.environ["DDM_SHELF"])) if os.path.isdir(os.environ["DDM_SHELF"]) else set()
    bpy.ops.ddm.shelf_save(title=tag.replace(":", " "))
    new = [x for x in os.listdir(os.environ["DDM_SHELF"]) if x not in was and x.endswith(".blend")]
    ok("onto the shelf", len(new) == 1, new)
    if new:
        bpy.ops.ddm.template(kind="TRAILER" if v.s.kind == "trailer" else "TIPPER")
        sc = bpy.context.scene
        s1 = stops(sc)
        bpy.ops.ddm.shelf_put(file=new[0])
        full = {x for x in stops(sc) if "parts, the game takes 24" in x}        # a crane with six cylinders can be one too many for a truck that has some itself
        ok("into another vehicle: nothing wrong there", stops(sc) <= s1 | full, stops(sc) - s1)
        if full:
            print("      too many parts together, and it says so")
            return
        e = ship(sc, name + "_put")
        ok("that vehicle passes the kit's checker", not e[0], e[0])


for tag in names:
    try:
        one(tag)
    except Exception:
        traceback.print_exc()
        ok("ran to the end", False, traceback.format_exc()[-600:])
print("RESULT %s: %s" % (" ".join(names), "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad)))
