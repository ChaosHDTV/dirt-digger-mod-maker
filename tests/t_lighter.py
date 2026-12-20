import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy
import numpy as np
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, rig, lighter, loose
from dirt_digger_mod_maker.model import Vehicle, roundest, tyre, apply
from dirt_digger_mod_maker.shapes import world_of
import bmesh, zipfile

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def ship(sc, name):
    f = os.path.join(boot.OUT, name + ".zip")
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(name + ": export", r == {"FINISHED"} and os.path.isfile(f), r)
    good, words = boot.official(f)
    ok(name + ": official checker passes", good, words[-500:])
    good, words = boot.game_rules(f)
    ok(name + ": rules learned in the game", good, words[-400:])


def stops(sc):
    return sorted(p.text for p in check.run(sc) if p.level == "STOP")


def sizes(sc):
    """(bounding box of every part, tyre of every wheel)"""
    v = Vehicle(sc)
    bb, ty = {}, {}
    for p in v.parts():
        pts = [apply(world_of(q), loose.read(q.data)[0]) for q in v.details(p) if q.type == "MESH" and len(q.data.vertices)]
        if pts:
            a = np.concatenate(pts)
            bb[p.name] = (a.min(0), a.max(0))
    for w in v.wheels():
        b = roundest(v.details(w))
        pts = np.concatenate([apply(world_of(q), loose.read(q.data)[0]) for q in v.details(w) if q.type == "MESH"])
        c, r, wd = tyre(pts, b)
        ty[w.name] = (r, wd)
    return bb, ty


def mats(sc):
    v = Vehicle(sc)
    return {q.name: {s.material.name for s in q.material_slots if s.material} for p in v.parts() for q in v.details(p) if q.type == "MESH"}


def shape(sc):
    v = Vehicle(sc)
    return {q.name: (q.data.name, len(q.data.vertices), len(q.data.polygons), len(q.data.loops)) for p in v.parts() for q in v.details(p) if q.type == "MESH"}


def leftovers():
    return [o.name for o in bpy.data.objects if o.name.startswith("ddm_tmp")] + [m.name for m in bpy.data.meshes if m.users == 0]


def flat_shading(sc):
    """On big flat new faces that lie flat on the old surface: the share of the area whose corner normals are within 5 degrees of the old surface's normal at the face's middle."""
    from mathutils.bvhtree import BVHTree
    good = tot = 0.0
    for o in sc.objects:
        if not (o.type == "MESH" and o.ddm.heavy and "custom_normal" in o.ddm.heavy.attributes):
            continue
        new, old = o.data, o.ddm.heavy
        def arr(coll, key, k, dt="f4"):
            a = np.empty(len(coll) * k, dt)
            coll.foreach_get(key, a)
            return a.reshape(-1, k) if k > 1 else a
        Po, Pn = loose.read(old)[0].astype("f8"), loose.read(new)[0].astype("f8")
        old.calc_loop_triangles()
        To = arr(old.loop_triangles, "vertices", 3, "i4")
        TL = arr(old.loop_triangles, "loops", 3, "i4")
        CNo = arr(old.corner_normals, "vector", 3).astype("f8")
        tree = BVHTree.FromPolygons(Po.tolist(), To.tolist(), all_triangles=True)
        key = lambda P: (np.round(P * 1e5).astype("i8") * np.array([73856093, 19349663, 83492791])).sum(1)
        changed_v = ~np.isin(key(Pn), key(Po))
        npoly = len(new.polygons)
        lt, ls = arr(new.polygons, "loop_total", 1, "i4"), arr(new.polygons, "loop_start", 1, "i4")
        L = arr(new.loops, "vertex_index", 1, "i4")
        PN = arr(new.polygons, "normal", 3).astype("f8")
        PC = arr(new.polygons, "center", 3).astype("f8")
        PA = arr(new.polygons, "area", 1).astype("f8")
        CNn = arr(new.corner_normals, "vector", 3).astype("f8")
        cand = [p for p in np.flatnonzero(PA > 4e-4) if changed_v[L[ls[p]:ls[p] + lt[p]]].any()]
        def onorm(x):
            h = tree.find_nearest(Vector(x.tolist()))
            if h[0] is None:
                return None, None
            A, B, C = Po[To[h[2]]]
            q = np.array(h[0]); v0, v1, v2 = B - A, C - A, q - A
            d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
            den = d00 * d11 - d01 * d01
            if abs(den) < 1e-18:
                return None, None
            w1, w2 = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
            w = np.clip([1 - w1 - w2, w1, w2], 0, None); w /= w.sum()
            n = (w[:, None] * CNo[TL[h[2]]]).sum(0)
            return n / np.linalg.norm(n), np.array(h[1])
        for p in cand[:5000]:
            n0, fo = onorm(PC[p])
            if n0 is None or fo @ PN[p] < np.cos(np.radians(2)):
                continue
            ls_ = list(range(ls[p], ls[p] + lt[p]))
            ns = [onorm(Pn[L[l]])[0] for l in ls_]
            if any(x is None or np.degrees(np.arccos(np.clip(x @ n0, -1, 1))) > 5 for x in ns):
                continue                                     # the old surface is not flat there
            for l in ls_:
                tot += PA[p] / lt[p]
                good += PA[p] / lt[p] * (np.degrees(np.arccos(np.clip(CNn[l] @ n0, -1, 1))) < 5)
    return (good / tot if tot else 1.0), tot


def sights(sc, before):
    """What sight lines from all around hit: how far away. Thousands of them, from 26 sides, through the shape that was there before."""
    from mathutils import Vector
    lighter.show(sc, before)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            for c in (-1, 0, 1):
                if a or b or c:
                    d = Vector((-a, -b, -c)).normalized()
                    u = d.orthogonal().normalized()
                    w = d.cross(u)
                    for x in np.arange(-5, 5, .11):
                        for y in np.arange(-5, 5, .11):
                            h = sc.ray_cast(dg, Vector((-.5, 0, 1.5)) - d * 20 + u * x + w * y, d)
                            out.append((h[1] - Vector((-.5, 0, 1.5)) + d * 20).dot(d) if h[0] else 99)
    return np.array(out)


def run_on(sc, label, keep, export=False):
    print("---", label, "keep", keep)
    s = sc.ddm
    base_stops = stops(sc)
    n0 = lighter.count(sc)
    bb0, ty0 = sizes(sc)
    m0, sh0 = mats(sc), shape(sc)
    data0 = {o: o.data for o in sc.objects if o.type == "MESH"}
    names0 = {m.name for m in bpy.data.meshes}
    t = time.perf_counter()
    r = lighter.lighten(sc, keep)
    dt = time.perf_counter() - t
    print("  %s: %d -> %d in %.1f s (hidden %.1f s, simpler %.1f s) hidden=%d simpler=%d" % (label, r["before"], r["after"], dt, lighter.last["hidden"], lighter.last["simpler"], r["hidden"], r["simpler"]))
    ok(label + ": before is the count", r["before"] == n0, (r["before"], n0))
    aim = min(n0 * keep / 100, 285000)
    ok(label + ": after counted again equals", lighter.count(sc) == r["after"], (lighter.count(sc), r["after"]))
    ok(label + ": after <= aim + 3%, or the shape limit stopped it", r["after"] <= aim * 1.03 or r["limited"], (r["after"], aim, r["limited"]))
    print("  limited by the shape:", r["limited"])
    share, area = flat_shading(sc)
    print("  flat faces with the right normal: %.1f %% of %.2f m2" % (share * 100, area))
    ok(label + ": flat faces keep a flat normal (97 %+ of the area)", share >= .97, share)
    print("  worst simpler piece, old point to new surface (its own count): %.1f mm; build %.1f s" % (lighter.last["worst_mm"], lighter.last["build"]))
    worst = lighter.last["worst_mm"] / 1000
    ok(label + ": surface within 8 mm", worst <= .0081, worst)
    print("  aim %d after %d (%.1f%% of aim)" % (aim, r["after"], 100.0 * r["after"] / aim))
    bb1, ty1 = sizes(sc)
    d = max(max(np.abs(bb0[k][0] - bb1[k][0]).max(), np.abs(bb0[k][1] - bb1[k][1]).max()) for k in bb0)
    ok(label + ": size of every part within 1 cm", d <= .01, d)
    dw = max([max(abs(ty0[k][0] - ty1[k][0]), abs(ty0[k][1] - ty1[k][1])) for k in ty0] or [0])
    ok(label + ": tyres within 5 mm", dw <= .005, dw)
    print("  size change %.4f m, tyre change %.4f m" % (d, dw))
    ok(label + ": no new STOP", set(stops(sc)) <= set(base_stops), set(stops(sc)) - set(base_stops))
    old, new = sights(sc, True), sights(sc, False)
    seen = (old < 99) | (new < 99)
    far = float((np.abs(old - new)[seen] > .03).mean())
    print("  sight lines that end somewhere else: %.2f %% of %d" % (far * 100, seen.sum()))
    ok(label + ": from all around it looks the same, nothing is missing", far < .006, far)
    m1 = mats(sc)
    lost = {k: m0[k] - m1.get(k, set()) for k in m0 if m0[k] - m1.get(k, set())}
    ok(label + ": no new materials", all(m1[k] <= m0[k] for k in m1), "")
    print("  objects that lost a material (all of its pieces were hidden):", len(lost))
    ok(label + ": no leftovers", not leftovers(), leftovers())
    n1 = {k: v for k, v in shape(sc).items()}
    # compare, back and forth
    lighter.show(sc, True)
    ok(label + ": show(before) gives the exact old count", lighter.count(sc) == n0, (lighter.count(sc), n0))
    ok(label + ": before state shape", all(shape(sc)[k][1:] == sh0[k][1:] for k in sh0), "")
    lighter.show(sc, False)
    ok(label + ": and back gives the new count", lighter.count(sc) == r["after"], lighter.count(sc))
    # twice
    r2 = lighter.lighten(sc, keep)
    ok(label + ": two runs give the same", (r2["before"], r2["after"], r2["hidden"], r2["simpler"]) == (r["before"], r["after"], r["hidden"], r["simpler"]), (r2, r))
    ok(label + ": same meshes", {k: v[1:] for k, v in shape(sc).items()} == {k: v[1:] for k, v in n1.items()})
    if export:
        ship(sc, label + "_light")
    lighter.undo(sc)
    ok(label + ": undo gives the same mesh datablocks", all(o.data is data0[o] for o in data0 if o.name in sc.objects), "")
    ok(label + ": undo gives the same names", {m.name for m in bpy.data.meshes} == names0, {m.name for m in bpy.data.meshes} ^ names0)
    ok(label + ": undo count", lighter.count(sc) == n0)
    ok(label + ": nothing left in heavy", not any(o.ddm.heavy for o in sc.objects))
    ok(label + ": no leftovers after undo", not leftovers(), leftovers())
    # keep
    lighter.lighten(sc, keep)
    lighter.keep(sc)
    ok(label + ": keep forgets the old", not any(o.ddm.heavy for o in sc.objects) and lighter.count(sc) == r["after"])
    ok(label + ": keep leaves no orphan", not leftovers(), leftovers())
    return r


def boxes(sc):
    """A closed box with a small one inside, the same behind glass, and one under the truck, all joined into the frame."""
    v = Vehicle(sc)
    f = v.frame
    M = f.matrix_world.inverted()
    glass = build.make_material("Cab glass", (.045, .065, .075))
    opaque = build.make_material("Petrol", (.012, .115, .135))
    me = f.data
    for m in (glass, opaque):
        if m.name not in [x.name for x in me.materials if x]:
            me.materials.append(m)
    gi, oi = [x.name for x in me.materials].index("Cab glass"), [x.name for x in me.materials].index("Petrol")
    b = bmesh.new()
    b.from_mesh(me)

    def box(c, s, mi):
        g = bmesh.ops.create_cube(b, size=1, matrix=M @ Matrix.Translation(c) @ Matrix.Diagonal((s, s, s, 1)))
        for fc in b.faces:
            if all(vt in g["verts"] for vt in fc.verts):
                fc.material_index = mi
    box((0, 3.5, 1.5), 1.0, oi)         # closed big box
    box((0, 3.5, 1.5), .2, oi)          # small inside
    box((2, 3.5, 1.5), 1.0, gi)         # big glass box
    box((2, 3.5, 1.5), .2, oi)          # small box behind glass
    box((-1, 0, .12), .15, oi)          # under
    b.to_mesh(me)
    b.free()
    return [(0, 3.5, 1.5), (2, 3.5, 1.5), (-1, 0, .12)]


def near(sc, c, r):
    v = Vehicle(sc)
    f = v.frame
    P = apply(world_of(f), loose.read(f.data)[0])
    return int((np.abs(P - np.array(c)).max(1) < r).sum())


def t_lighter():
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    c = boxes(sc)
    bpy.context.view_layer.update()
    loose.forget()
    sc.ddm.light_keep = 100
    n_before = [near(sc, x, .12) for x in c]
    r = lighter.lighten(sc, 100)
    n_after = [near(sc, x, .12) for x in c]
    print("  boxes before", n_before, "after", n_after, r["hidden"], "hidden")
    ok("small box inside closed box is removed", n_after[0] < n_before[0] and near(sc, c[0], .3) == 8 * 0 + near(sc, c[0], .3) and n_after[0] == n_before[0] - 8, (n_before, n_after))
    ok("small box behind glass stays", n_after[1] == n_before[1], (n_before, n_after))
    ok("box under the truck stays", n_after[2] == n_before[2], (n_before, n_after))
    lighter.undo(sc)
    r = run_on(sc, "tipper", 60, export=True)
    print("  messages:", lighter.last)

    for name in ("euro_8x8_offroad.zip", "goliath_10x10.zip"):
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, name))
        sc = bpy.context.scene
        run_on(sc, name.split(".")[0], 60, export=(name.startswith("euro")))
        # the operator
        bpy.ops.ddm.lighter()
        ok(name + ": operator works", any(o.ddm.heavy for o in sc.objects))
        bpy.ops.ddm.light_show(before=True)
        ok(name + ": show before operator", sc.ddm.light_before)
        bpy.ops.ddm.light_undo()
        ok(name + ": undo operator", not any(o.ddm.heavy for o in sc.objects))

    print("RESULT:", "ALL OK" if not bad else "%d FAILED: %s" % (len(bad), bad))
    sys.exit(1 if bad else 0)


try:
    t_lighter()
except SystemExit:
    raise
except Exception:
    import traceback
    traceback.print_exc()
    print("RESULT: CRASH")
    sys.exit(1)
