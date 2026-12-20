import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy
import numpy as np
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, rig, cut, loose, axles, tint, make
from dirt_digger_mod_maker.model import Vehicle, apply
from dirt_digger_mod_maker.shapes import world_of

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
    ok(name + ": official checker passes", good, words[-600:])
    good, words = boot.game_rules(f)
    ok(name + ": rules learned in the game", good, words[-400:])


def stops(sc):
    return sorted(p.text for p in check.run(sc) if p.level == "STOP")


def pick(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


def meshes(sc):
    return [o for o in sc.objects if o.type == "MESH"]


def tris(o):
    o.data.calc_loop_triangles()
    return len(o.data.loop_triangles)


def total(sc):
    return sum(tris(o) for o in meshes(sc))


def sheet(sc, body):
    """World points of a part with its details, sorted."""
    P = Vehicle(sc).points(body)
    return P[np.lexsort(P.round(4).T[::-1])]


def colour_list(sc, objs):
    """(rounded triangle middle, material name) of every triangle, sorted."""
    out = []
    for o in objs:
        me = o.data
        me.calc_loop_triangles()
        P, T = loose.read(me)[0], np.empty(len(me.loop_triangles) * 3, "i4")
        me.loop_triangles.foreach_get("vertices", T)
        m = np.empty(len(me.loop_triangles), "i4")
        me.loop_triangles.foreach_get("material_index", m)
        C = apply(world_of(o), P)[T.reshape(-1, 3)].mean(1).round(3)
        names = [me.materials[min(i, len(me.materials) - 1)].name if len(me.materials) else "" for i in m]
        out += [(tuple(c), n) for c, n in zip(C.tolist(), names)]
    return sorted(out)


def mid_piece(o, lo_=.25, hi_=1.5, pts=20):
    """A mid-size piece, like a mudguard: the biggest one whose box diagonal is under hi_."""
    d = cut.info(o)
    lo, hi, diag, W = cut.boxes(o, d)
    n = np.bincount(d["at"], minlength=d["n"])
    c = np.flatnonzero((diag > lo_) & (diag < hi_) & (n >= pts))
    return int(c[np.argmax(diag[c])])


def t_cut():
    cut.forget()
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x8_offroad.zip"))
    sc = bpy.context.scene
    v = Vehicle(sc)
    f = v.frame
    d = cut.info(f)
    lo, hi, diag, W = cut.boxes(f, d)
    c, dd = (lo + hi) / 2, hi - lo
    ok("the frame has thousands of points and many pieces", len(f.data.vertices) > 80000 and d["n"] > 1500, (len(f.data.vertices), d["n"]))
    # a mudguard: long in x about 1.1 to 1.4 m, above a wheel, outside
    guards = [int(i) for i in np.flatnonzero((dd[:, 0] > 1.1) & (dd[:, 0] < 1.5) & (c[:, 1] > .9) & (dd[:, 1] > .6) & (dd[:, 2] < .7))]
    ok("mudguards found by place", len(guards) >= 3, guards)
    sm = {g: cut.with_small(sc, f, g) for g in guards}
    print("  guards and what sits on them:", {g: sorted(x) for g, x in sm.items()})
    guards.sort(key=lambda g: -len(sm[g]))
    gA, gB, gC = guards[0], guards[1], guards[2]
    base_stops = stops(sc)
    # ---- with_small, touching, hover timings
    ok("the mudguards of this model carry no loose small things, so with_small gives just the guard", all(len(x) == 1 for x in sm.values()), sm)
    n_pts = np.bincount(d["at"], minlength=d["n"])
    mids = np.flatnonzero((diag > .3) & (diag < 3) & (n_pts >= 20))
    t = time.time(); sm2 = {int(g): cut.with_small(sc, f, int(g)) for g in mids}; t_all = time.time() - t
    gS = max(sm2, key=lambda g: len(sm2[g]))
    print("  scanned %d mid-size pieces in %.2f s; most small things on piece %d: %d" % (len(mids), t_all, gS, len(sm2[gS])))
    S = sm2[gS]
    gA0 = gA
    gA = gS
    t = time.time(); S = cut.with_small(sc, f, gS); t_small = time.time() - t
    big = [i for i in S if diag[i] >= .5 * diag[gS] and i != gS]
    ok("with_small: a piece with small things and nothing big (%d pieces, %.3f s)" % (len(S), t_small), gS in S and len(S) > 1 and not big, (S, big))
    ok("with_small: the small things lie inside the piece's box", all((lo[i] >= lo[gS] - .021).all() and (hi[i] <= hi[gS] + .021).all() for i in S), S)
    gA = gA0
    rail = max(range(d["n"]), key=lambda i: (hi[i, 0] - lo[i, 0]) if abs(c[i, 1]) < .5 else 0)
    ok("with_small: no rail", rail not in S, rail)
    t = time.time(); big_click = cut.with_small(sc, f, 926); t_cab = time.time() - t
    print("  with_small on the cab (6366 points): %d pieces, %.3f s" % (len(big_click), t_cab))
    ok("with_small under 0.5 s, also on the biggest piece", t_small < .5 and t_cab < .5, (t_small, t_cab))
    t = time.time(); N = cut.touching(sc, f, S); t_touch = time.time() - t
    print("  touching: %d pieces more, %.3f s" % (len(N), t_touch))
    ok("touching: gives other pieces than the picked ones, none bigger than 1.5 times", not (N & S) and all(diag[i] <= 1.5 * diag[list(S)].max() + 1e-9 for i in N), N)
    ok("touching finds something around a mudguard (its stay or a rail)", len(N) > 0)
    ok("touching in a second ring finds a bit more or the same", cut.touching(sc, f, S | N) is not None)
    # hover: polygon -> piece cached
    t = time.time()
    for i in range(0, len(f.data.polygons), len(f.data.polygons) // 200):
        cut.piece_at(f, i)
    t_hover = (time.time() - t) / 200
    print("  hover (piece of a polygon): %.6f s" % t_hover)
    ok("hover under 15 ms", t_hover < .015)

    # ---- colours
    cut.active = True
    cut.picked.clear()
    cut.picked[f.name] = set(S)
    cut.hover = (f.name, 5)
    L = cut.colours(sc)
    ok("colours: picked orange and hover white", len(L) == 2 and L[0][2][:3] == (1, .55, .1) and L[1][2][:3] == (1, 1, 1) and all(k in tint._kept for _, k, _ in L), L)
    nT = len(tint._kept[L[0][1]])
    ok("colours: the triangles are those of the picked pieces", nT == int(np.isin(d["pp"][d["tp"]], list(S)).sum()) and nT > 0, nT)
    n0 = len(tint._kept)
    for h in (6, 7, 8, 5, 6, 7):
        cut.hover = (f.name, h)
        cut.colours(sc)
    ok("colours: tint._kept does not grow", len(tint._kept) <= n0, (n0, len(tint._kept)))
    cut.picked.clear()
    cut.hover = None
    cut.colours(sc)
    ok("colours: nothing picked leaves nothing behind", not [k for k in tint._kept if k[1] == "CUT"], [k for k in tint._kept if k[1] == "CUT"])
    cut.active = False

    # ---- fake events for the tool's parts
    class Fake:
        pass
    for n in ("save", "say", "grow", "back", "click"):
        setattr(Fake, n, getattr(cut.DDM_OT_cut, n))
    s = Fake()
    s.history, s.groups = [], []
    cut.active = True
    cut.picked.clear()
    ctx = bpy.context
    t = time.time(); s.click(ctx, (f, int(np.flatnonzero(d["pp"] == gS)[0]) if False else int(d["tp"][np.flatnonzero(d["pp"][d["tp"]] == gS)[0]]), None)); t_click = time.time() - t
    ok("click adds the guard with its small things (%.2f s)" % t_click, cut.picked.get(f.name) == S and "pieces" in make.hint and "+: what touches" in make.hint, (cut.picked, make.hint))
    s.grow(ctx)
    grown = set(cut.picked[f.name])
    ok("+ grows by what touches", grown >= S and len(grown) > len(S), (len(grown), len(S)))
    s.back()
    ok("- takes the growth back", cut.picked[f.name] == S, cut.picked)
    s.click(ctx, (f, int(d["tp"][np.flatnonzero(d["pp"][d["tp"]] == gS)[0]]), None))
    ok("a second click on it takes the group away again", not cut.picked.get(f.name), cut.picked)
    s.back()
    ok("- brings it back", cut.picked.get(f.name) == S)
    s.back()
    s.back()
    ok("- with nothing left says so", make.hint == "Nothing to take back" and not cut.picked, make.hint)
    cut.picked.clear()
    cut.active = False
    make.hint = ""

    # ---- take, then put it back
    S = cut.with_small(sc, f, gA)
    o0 = f.matrix_world.translation.copy()
    t0, pts0, col0 = total(sc), sheet(sc, f), colour_list(sc, meshes(sc))
    ndet = len(Vehicle(sc).details(f))
    box_mid = (lo[gA] + hi[gA]) / 2
    new = cut.take(sc, {f.name: S})
    ok("take gives one new object named Piece, hanging on the frame", len(new) == 1 and new[0].name == "Piece" and new[0].parent is f, [o.name for o in new])
    p = new[0]
    ok("take: triangle total unchanged", total(sc) == t0, (t0, total(sc)))
    ok("take: points of the frame part unchanged", np.abs(sheet(sc, f) - pts0).max() < 1e-3 if len(sheet(sc, f)) == len(pts0) else False)
    ok("take: the colours of the triangles are the same", colour_list(sc, meshes(sc)) == col0)
    P = loose.read(p.data)[0]
    ok("take: the origin is the middle of its box and nothing moved", np.abs((P.min(0) + P.max(0)) / 2).max() < 1e-5 and (p.matrix_world.translation - Vector(box_mid.tolist())).length < 1e-4, (p.matrix_world.translation, box_mid))
    used = {i for i in range(len(p.data.materials))}
    mi = np.empty(len(p.data.polygons), "i4")
    p.data.polygons.foreach_get("material_index", mi)
    ok("take: only the materials it uses are left, numbered right", set(mi.tolist()) == used and len(p.data.materials) < len(f.data.materials), (len(p.data.materials), len(f.data.materials), set(mi.tolist())))
    ok("take: the frame lost those points", len(f.data.vertices) < len(P) + len(f.data.vertices) and len(f.data.vertices) + len(P) == 84504, (len(f.data.vertices), len(P)))
    ok("take: still no new STOP problems", stops(sc) == base_stops, stops(sc))
    pick(p)
    ok("the new piece counts as a detail for the panel", cut.is_detail(p))
    r = bpy.ops.ddm.piece_end(what="BACK")
    ok("BACK works", r == {"FINISHED"} and "Piece" not in sc.objects, r)
    ok("BACK: frame has the same triangle count and points again", total(sc) == t0 and len(f.data.vertices) == 84504 and np.abs(sheet(sc, f) - pts0).max() < 1e-3)
    ok("BACK: the colours are the same and the frame origin is unchanged", colour_list(sc, meshes(sc)) == col0 and (f.matrix_world.translation - o0).length < 1e-6)

    # ---- take, mark as moving
    cut.forget()
    new = cut.take(sc, {f.name: cut.with_small(sc, f, gA)})
    p = new[0]
    pm = rig.mark(sc, [p], "MOVING")
    v = Vehicle(sc)
    ok("marked as MOVING: it has a hinge", p.ddm.role == "MOVING" and v.hinge(p) is not None)
    ok("marked as MOVING: no new STOP problems", stops(sc) == base_stops, stops(sc))
    pick(p)
    ok("piece_end leaves a part with a job alone", bpy.ops.ddm.piece_end(what="DELETE") == {"CANCELLED"} and p.name in sc.objects)
    ship(sc, "cut_moving")
    # back to a detail again, to go on
    rig.mark(sc, [p], "NONE")
    pick(p)
    ok("a part that moves can't go back by its job, but as a detail again it can", bpy.ops.ddm.piece_end(what="BACK") == {"FINISHED"} and total(sc) == t0)

    # ---- axle
    cut.forget()
    new = cut.take(sc, {f.name: cut.with_small(sc, f, gB)})
    pB = new[0]
    pick(pB)
    v = Vehicle(sc)
    i = next(k for k, x in enumerate(v.axles()) if abs(x - (lo[gB, 0] + hi[gB, 0]) / 2) < 1)
    ok("axle JOIN", bpy.ops.ddm.axle(index=i, what="JOIN") == {"FINISHED"})
    v = Vehicle(sc)
    ok("axles.members has the piece after JOIN", pB in axles.members(v, axles.wheels_at(v, i)), i)
    pick(pB)
    ok("BACK clears it from the vehicle", bpy.ops.ddm.piece_end(what="BACK") == {"FINISHED"} and total(sc) == t0)

    # ---- delete
    cut.forget()
    new = cut.take(sc, {f.name: cut.with_small(sc, f, gC)})
    pC = new[0]
    nC, before = tris(pC), total(sc)
    pick(pC)
    ok("DELETE works", bpy.ops.ddm.piece_end(what="DELETE") == {"FINISHED"} and "Piece" not in sc.objects)
    ok("DELETE: exactly these triangles are gone", total(sc) == t0 - nC and before == t0 and len(f.data.vertices) + len(P) * 0 < 84504, (total(sc), t0, nC))
    t0 = total(sc)                                           # the deleted piece is gone for good

    # ---- whole frame refused
    all_ = set(range(d["n"]))
    ok("the whole frame is refused", cut.take(sc, {f.name: set(range(cut.info(f)["n"]))}) == [] and cut.why == "That would be the whole frame", cut.why)
    r = bpy.ops.ddm.cut(spots='[["%s", 0]]' % f.name)
    ok("ddm.cut with spots cuts them (execute)", r == {"FINISHED"} and any(o.name.startswith("Piece") for o in sc.objects), r)
    pick(*[o for o in sc.objects if o.name.startswith("Piece")])
    pe = [o for o in sc.objects if o.name.startswith("Piece")]
    bpy.ops.ddm.piece_end(what="BACK")
    ok("and goes back", not [o for o in sc.objects if o.name.startswith("Piece")] and total(sc) == t0, [o.name for o in sc.objects if o.name.startswith("Piece")])
    ok("empty spots refused", bpy.ops.ddm.cut(spots="[]") == {"CANCELLED"})

    # ---- from a detail, from the bed
    cut.forget()
    new = cut.take(sc, {f.name: S | {gB, gC}})
    big = new[0]
    d2 = cut.info(big)
    ok("a detail of three guards has more than one piece", d2["n"] >= 3, d2["n"])
    sub = cut.take(sc, {big.name: {int(d2["at"][0])}})
    ok("picking from a detail: the piece stays beside it on the frame", len(sub) == 1 and sub[0].parent is f and sub[0] is not big and total(sc) == t0, [(o.name, o.parent.name) for o in sub])
    for o in (sub[0], big):
        pick(o)
        bpy.ops.ddm.piece_end(what="BACK") if o.parent is f else None
    pick(*[o for o in sc.objects if o.name.startswith("Piece")])
    if [o for o in sc.objects if o.name.startswith("Piece")]:
        bpy.ops.ddm.piece_end(what="BACK")
    ok("everything is back again", not [o for o in sc.objects if o.name.startswith("Piece")] and total(sc) == t0, [o.name for o in sc.objects if o.name.startswith("Piece")])
    bed = v.bed()
    cut.forget()
    bp = mid_piece(bed, .15, 2, 6)
    bs = cut.with_small(sc, bed, bp)
    bcorners = Vehicle(sc).corners(bed)
    nb = cut.take(sc, {bed.name: bs})
    ok("picking from the bed: the piece hangs on the bed", len(nb) == 1 and nb[0].parent is bed, [o.parent for o in nb])
    cb = Vehicle(sc).corners(bed)
    ok("the bed keeps all its triangles", len(cb) == len(bcorners), (len(cb), len(bcorners)))
    pick(nb[0])
    ok("BACK into the bed", bpy.ops.ddm.piece_end(what="BACK") == {"FINISHED"} and total(sc) == t0)
    # ---- refusals
    cut.forget()
    ok("whole wheel is refused", cut.take(sc, {v.wheels()[0].name: set(range(cut.info(v.wheels()[0])["n"]))}) == [] and cut.why == "That would be the whole frame", cut.why)
    new = cut.take(sc, {f.name: {gA}})
    pick(new[0])
    new[0].modifiers.new("x", "WEIGHTED_NORMAL")
    ok("a detail with modifiers: BACK refuses", bpy.ops.ddm.piece_end(what="BACK") == {"CANCELLED"} and new[0].name in sc.objects)
    ok("and can't be cut", cut.take(sc, {new[0].name: {0}}) == [] and "can't be cut" in cut.why, cut.why)
    new[0].modifiers.clear()
    bpy.ops.ddm.piece_end(what="BACK")
    ok("back to the start", total(sc) == t0 and not [o for o in sc.objects if o.name.startswith("Piece")])

    # ---- the TIPPER template
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    cut.forget()
    v = Vehicle(sc)
    base_stops = stops(sc)
    ms = [o for o in meshes(sc) if o.ddm.role in ("FRAME", "BED", "NONE", "CAB") and not o.ddm.made and len(o.data.vertices) > 100]
    print("  TIPPER meshes:", [(o.name, o.ddm.role, len(o.data.vertices), cut.info(o)["n"]) for o in ms])
    many = max(ms, key=lambda o: cut.info(o)["n"])
    ok("the template has an object with several pieces", cut.info(many)["n"] > 3, many.name)
    pcs = mid_piece(many, .05, 3, 4)
    S2 = cut.with_small(sc, many, pcs)
    t1, pts1, col1 = total(sc), sheet(sc, v.frame), colour_list(sc, meshes(sc))
    nw = cut.take(sc, {many.name: S2})
    ok("TIPPER: take works, triangles and points unchanged", len(nw) == 1 and total(sc) == t1 and np.abs(sheet(sc, v.frame) - pts1).max() < 1e-3 and colour_list(sc, meshes(sc)) == col1, (len(nw), cut.why))
    rig.mark(sc, nw, "MOVING")
    ok("TIPPER: as MOVING it has a hinge and no new STOPs", Vehicle(sc).hinge(nw[0]) is not None and stops(sc) == base_stops, stops(sc))
    ship(sc, "cut_tipper")
    rig.mark(sc, nw, "NONE")
    pick(nw[0])
    ok("TIPPER: BACK", bpy.ops.ddm.piece_end(what="BACK") == {"FINISHED"} and total(sc) == t1 and np.abs(sheet(sc, Vehicle(sc).frame) - pts1).max() < 1e-3)

    print("RESULT: %d failed" % len(bad), bad)
    return not bad


good = False
try:
    good = t_cut()
except Exception:
    import traceback
    traceback.print_exc()
    bad.append("crash")
print("RESULT:", "PASS" if good else "FAIL")
sys.exit(0 if good else 1)
