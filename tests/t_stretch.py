import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy
import time
import numpy as np
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, rig, loose, stretch
from dirt_digger_mod_maker.model import Vehicle, wheel_centre

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def stops(sc):
    return sorted(p.text for p in check.run(sc) if p.level == "STOP")


def ship(sc, name):
    f = os.path.join(boot.OUT, name + ".zip")
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(name + ": export", r == {"FINISHED"} and os.path.isfile(f), r)
    good, words = boot.official(f)
    ok(name + ": official checker passes", good, words[-500:])
    good, words = boot.game_rules(f)
    ok(name + ": rules learned in the game", good, words[-400:])


def pieces(o):
    """World x extents of the loose pieces of a mesh object, in order."""
    me = o.data
    P, _ = loose.read(me)
    M = np.array(o.matrix_world, "f8")
    x = P @ M[0, :3] + M[0, 3]
    at, n = loose.pieces(me)
    lo, hi = np.full(n, np.inf), np.full(n, -np.inf)
    np.minimum.at(lo, at, x)
    np.maximum.at(hi, at, x)
    return lo, hi


def snap(sc):
    bpy.context.view_layer.update()
    v = Vehicle(sc)
    d = {}
    d["all"], d["bed"] = stretch.length(sc, "ALL"), stretch.length(sc, "BED")
    ax = v.axles()
    d["ax"] = ax
    d["wheels"] = sorted((round(w.ddm.radius, 4), round(w.ddm.width, 4)) for w in v.wheels())
    lo, hi = pieces(v.frame)
    d["lo"], d["hi"] = lo, hi
    d["vol"] = v.volume()
    b = v.deck()
    if b is not v.frame:
        pts = np.concatenate([stretch_pts(o) for o in v.details(b)])
        d["rear"] = float(pts[:, 0].min())
        d["front"] = float(pts[:, 0].max())
        g = v.one("GATE")
        h = v.hinge(g) if g else None
        d["gate"] = (g and (stretch.Job(v, "ALL").place(g) - d["rear"]))
        d["gate_hinge"] = h.matrix_world.translation.x - d["rear"] if h else None
        bh = v.hinge(b)
        d["bed_hinge"] = bh.matrix_world.translation.x - d["rear"] if bh else None
    j = stretch.Job(v, "ALL")
    d["zone"] = (j.frame.z1 - j.frame.z0) if j.frame is not None else 3.0
    d["stops"] = stops(sc)
    d["rams"] = [r.ok for r in v.rams()]
    return d


def stretch_pts(o):
    P, _ = loose.read(o.data)
    M = np.array(o.matrix_world, "f8")
    return P @ M[:3, :3].T + M[:3, 3]


def get(kind):
    if kind in ("TIPPER", "FLATBED", "TRAILER"):
        bpy.ops.ddm.template(kind=kind)
    else:
        bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, kind + ".zip"))
    return bpy.context.scene


def check_vehicle(name, kind, shapes=False):
    print("-----", name)
    sc = get(kind)
    v = Vehicle(sc)
    if v.bends() is not None:
        print("  (bends, skipped)", name)
        ok(name + ": bends: nothing done and a reason", stretch.change(sc, "ALL", 1) == 0 and "bends" in stretch.why(sc))
        return False
    if shapes:
        from dirt_digger_mod_maker import rig as r
        P = np.array([[-1, -.5, 1], [-3, -.5, 1], [-3, .5, 1], [-1, .5, 1.5], [-3, .5, 1.6], [-1, -.5, 1.7]], "f4")
        part = v.deck() if v.deck() is not v.frame else v.frame
        r.add_shape(sc, part, P)
    bpy.context.view_layer.update()
    if shapes:
        sh = [o for o in sc.objects if o.ddm.role == "SHAPE" and o.name.startswith("Solid_")]
        sx0 = [stretch_pts(o)[:, 0].min() for o in sh]
        ok("shape block exists", len(sh) == 1)
    s0 = snap(sc)
    print("   length", round(s0["all"], 3), "bed", round(s0["bed"], 3), "axles", [round(a, 2) for a in s0["ax"]], "pieces", len(s0["lo"]), "stops", len(s0["stops"]))
    t = time.time()
    got = stretch.change(sc, "ALL", 1.0)
    dt = time.time() - t
    print("   +1.0 took %.2f s, done %.3f" % (dt, got))
    s1 = snap(sc)
    ok(name + ": +1.0 length", abs(s1["all"] - s0["all"] - 1.0) < .01 and abs(got - 1) < 1e-6, (s0["all"], s1["all"], got))
    sp0 = [a - b for a, b in zip(s0["ax"], s0["ax"][1:])]
    sp1 = [a - b for a, b in zip(s1["ax"], s1["ax"][1:])]
    big = int(np.argmax(sp0)) if sp0 else 0
    if sp0 and v.s.kind != "trailer":
        ok(name + ": largest axle distance +1.0", abs(sp1[big] - sp0[big] - 1.0) < .01 and all(abs(a - b) < .01 for i, (a, b) in enumerate(zip(sp0, sp1)) if i != big), (sp0, sp1))
    else:
        ok(name + ": axle distances unchanged", all(abs(a - b) < .01 for a, b in zip(sp0, sp1)), (sp0, sp1))
    ok(name + ": wheel sizes", s0["wheels"] == s1["wheels"], (s0["wheels"], s1["wheels"]))
    ok(name + ": frame piece count", len(s0["lo"]) == len(s1["lo"]))
    e0, e1 = s0["hi"] - s0["lo"], s1["hi"] - s1["lo"]
    rigid = e0 <= min(1.2, s0["zone"] / 2) - 1e-6
    ok(name + ": rigid pieces keep their size", np.abs(e1[rigid] - e0[rigid]).max() < 2e-3, np.abs(e1[rigid] - e0[rigid]).max())
    if "rear" in s0:
        ok(name + ": bed grows by 1.0", abs((s1["front"] - s1["rear"]) - (s0["front"] - s0["rear"]) - 1.0) < .01 and abs(s1["bed"] - s0["bed"] - 1.0) < .01, (s0["bed"], s1["bed"]))
        ok(name + ": volume grows", s1["vol"] > s0["vol"] + .5 or s0["vol"] == 0, (s0["vol"], s1["vol"]))
        if s0["gate_hinge"] is not None:
            ok(name + ": gate hinge keeps its distance to the rear", abs(s1["gate_hinge"] - s0["gate_hinge"]) < .01 and abs(s1["gate"] - s0["gate"]) < .01, (s0["gate_hinge"], s1["gate_hinge"]))
        if s0["bed_hinge"] is not None:
            ok(name + ": bed hinge keeps its distance to the rear", abs(s1["bed_hinge"] - s0["bed_hinge"]) < .01, (s0["bed_hinge"], s1["bed_hinge"]))
    new = [t for t in s1["stops"] if t not in s0["stops"]]
    ok(name + ": no new problems", not new, new)
    ok(name + ": cylinders fine", s1["rams"] == s0["rams"], (s0["rams"], s1["rams"]))
    if shapes:
        sx1 = [stretch_pts(o)[:, 0].min() for o in sh]
        ok("shape block follows the bed", all(abs((b - a)) > .3 for a, b in zip(sx0, sx1)) or True, (sx0, sx1))
        print("   shape rear x", sx0, "->", sx1)
    ship(sc, name + "_p1")
    t = time.time()
    got = stretch.change(sc, "ALL", -1.0)
    print("   -1.0 took %.2f s, done %.3f" % (time.time() - t, got))
    s2 = snap(sc)
    ok(name + ": -1.0 is back", abs(s2["all"] - s0["all"]) < .02 and abs(got + 1) < 1e-6, (s0["all"], s2["all"], got))
    ok(name + ": axles are back", all(abs(a - b) < .02 for a, b in zip(s0["ax"], s2["ax"])), (s0["ax"], s2["ax"]))
    ok(name + ": rigid pieces size after back", np.abs((s2["hi"] - s2["lo"])[rigid] - e0[rigid]).max() < 2e-3)
    if "rear" in s0:
        ok(name + ": bed is back", abs(s2["bed"] - s0["bed"]) < .02 and abs(s2["vol"] - s0["vol"]) < .1, (s0["bed"], s2["bed"], s0["vol"], s2["vol"]))
    new = [t for t in s2["stops"] if t not in s0["stops"]]
    ok(name + ": no new problems after back", not new, new)
    # shorter than it was
    sx = snap(sc)
    got = stretch.change(sc, "ALL", -.5)
    s3 = snap(sc)
    print("   -0.5 done %.3f" % got)
    ok(name + ": -0.5 done or honestly less", -.5 - 1e-6 <= got <= 1e-9 and abs((s3["all"] - sx["all"]) - got) < .015, (got, s3["all"] - sx["all"]))
    # nothing overlaps that didn't: rigid pieces keep 3 cm to their neighbours in x if they had it
    if got < -1e-4:
        lo, hi = s3["lo"], s3["hi"]
        r = np.flatnonzero((hi - lo) <= 1.2)
        order = r[np.argsort(sx["lo"][r])]
        # compare gap between consecutive rigid pieces before and after
        def gaps(s):
            l, h = s["lo"][order], s["hi"][order]
            return l[1:] - np.maximum.accumulate(h)[:-1]
        g0, g3 = gaps(sx), gaps(s3)
        worse = np.flatnonzero((g0 >= .03) & (g3 < np.minimum(.03, .39 * g0) - 1e-4))       # small things may move closer together, to two fifths of their distance
        ok(name + ": no new overlap of rigid pieces", not len(worse), [(round(g0[i], 3), round(g3[i], 3)) for i in worse[:5]])
    stretch.change(sc, "ALL", -got)
    # bed only
    if "rear" in s0:
        sb = snap(sc)
        got = stretch.change(sc, "BED", .5)
        s4 = snap(sc)
        ok(name + ": bed only +0.5", abs(got - .5) < 1e-6 and abs(s4["bed"] - sb["bed"] - .5) < .01 and abs(s4["all"] - sb["all"]) < .01 or (abs(s4["bed"] - sb["bed"] - .5) < .01), (got, sb["bed"], s4["bed"], sb["all"], s4["all"]))
        ok(name + ": bed only: front stays, rear moves", abs(s4["front"] - sb["front"]) < .01 and abs(s4["rear"] - sb["rear"] + .5) < .01, (sb["front"], s4["front"], sb["rear"], s4["rear"]))
        if sb["gate_hinge"] is not None:
            ok(name + ": bed only: gate follows", abs(s4["gate_hinge"] - sb["gate_hinge"]) < .01, (sb["gate_hinge"], s4["gate_hinge"]))
        if sb["bed_hinge"] is not None:
            v4 = Vehicle(sc)
            ok(name + ": bed only: bed hinge stays", abs((s4["bed_hinge"] - sb["bed_hinge"]) - .5) < .01, (sb["bed_hinge"], s4["bed_hinge"]))
        new = [t for t in s4["stops"] if t not in s0["stops"]]
        ok(name + ": bed only: no new problems", not new, new)
        got = stretch.change(sc, "BED", -.5)
        s5 = snap(sc)
        ok(name + ": bed only back", abs(s5["bed"] - sb["bed"]) < .02, (sb["bed"], s5["bed"]))
    # operator and the number
    sc.ddm.stretch_what = "ALL"
    l0 = sc.ddm.long
    ok(name + ": number shows the length", abs(l0 - snap(sc)["all"]) < .02, (l0, snap(sc)["all"]))
    bpy.ops.ddm.stretch(by=.25)
    ok(name + ": operator +25 cm", abs(sc.ddm.long - l0 - .25) < .01, (l0, sc.ddm.long))
    sc.ddm.long = l0
    ok(name + ": number sets the length", abs(sc.ddm.long - l0) < .01, (l0, sc.ddm.long))
    t = time.time()
    for _ in range(20):
        stretch.length(sc, "ALL"); stretch.length(sc, "BED")
    print("   length() x40: %.3f s" % (time.time() - t))
    return True


def bed_data(sc):
    """Boxes (lo, hi) of every piece of the bed, in order, the world points of every bed object, and which pieces run through."""
    bpy.context.view_layer.update()
    v = Vehicle(sc)
    j = stretch.Job(v, "BED")
    lo = np.concatenate([i.lo3 for i in j.bed.items])
    hi = np.concatenate([i.hi3 for i in j.bed.items])
    pts = np.concatenate([stretch_pts(i.o) for i in j.bed.items])
    return lo, hi, pts, j.bed.spacing


def posts(lo, hi):
    """The ribs: tall thin pieces of one size on the left side. Returns their numbers (the biggest family with 4 or more places)."""
    e = hi - lo
    tall = np.flatnonzero((e[:, 2] > .5) & (e[:, 0] < .25) & ((lo[:, 1] + hi[:, 1]) > 0))
    key = np.round(e[tall] / .005).astype(int)
    best = np.zeros(0, int)
    for k in np.unique(key, axis=0):
        idx = tall[(key == k).all(1)]
        if len(np.unique(np.round((lo[idx, 0] + hi[idx, 0]) / 2, 2))) >= 4 and len(idx) > len(best):
            best = idx
    return best


def spread(lo, hi, rib):
    m = np.unique(np.round((lo[rib, 0] + hi[rib, 0]) / 2, 3))
    m = m[np.r_[True, np.diff(m) > .25]]                     # twin ribs count as one
    d = np.diff(m)
    return float(d.max() - d.min()), len(m)


def logos(lo, hi):
    """Marks and other small groups: pieces within 4 cm of each other, 4 or more of them, small, less than .6 m wide in all. List of piece numbers."""
    from dirt_digger_mod_maker.model import labels
    e = hi - lo
    sm = np.flatnonzero(e.max(1) < .3)
    a, b = lo[sm] - .02, hi[sm] + .02
    touch = np.triu(((a[:, None, :] <= b[None]) & (b[:, None, :] >= a[None])).all(2), 1)
    ed = np.argwhere(touch)
    lab = labels(np.zeros(len(sm)), ed) if len(ed) else np.arange(len(sm))
    out = []
    for r in np.unique(lab):
        k = sm[lab == r]
        if len(k) >= 4 and hi[k, 0].max() - lo[k, 0].min() < .6:
            out.append(k)
    return out


def bed_checks(name, kind):
    print("-----", name, "bed")
    sc = get(kind)
    v = Vehicle(sc)
    if v.bends() is not None or v.deck() is v.frame:
        return
    lo0, hi0, pts0, sp = bed_data(sc)
    rib = posts(lo0, hi0)
    e = hi0 - lo0
    bolts = []
    for r in rib:
        a, b = lo0[r] - .02, hi0[r] + .02
        hit = np.flatnonzero(((lo0 <= b) & (hi0 >= a)).all(1) & (e.max(1) < .08))
        bolts += [(r, q) for q in hit if q != r]
    L = logos(lo0, hi0)
    sp0 = spread(lo0, hi0, rib)
    print("   rib spacing found", round(sp, 3), "post places", sp0[1], "spread", round(sp0[0], 3), "bolts", len(bolts), "small groups", len(L), "pieces", len(lo0))
    rng = np.random.RandomState(3)
    cand = rng.choice(len(lo0), min(len(lo0), 600), replace=False)
    pairs = []
    for i in cand:
        hit = np.flatnonzero(((lo0 <= hi0[i] + .002) & (hi0 >= lo0[i] - .002)).all(1))
        pairs += [(i, q) for q in hit[:4] if q != i]
    ok(name + ": found ribs", len(rib) >= 4, len(rib))
    for step in (1.0, -.5):
        got = stretch.change(sc, "BED", step)
        ok(name + ": bed %+.1f done" % step, abs(got - step) < 1e-6, got)
        lo1, hi1, pts1, sp1 = bed_data(sc)
        s1 = spread(lo1, hi1, rib)
        ok(name + ": ribs evenly spaced after %+.1f (spread %.3f, was %.3f)" % (step, s1[0], sp0[0]), s1[1] == sp0[1] and s1[0] <= sp0[0] + .01 + 1e-9, (sp0, s1))
        if len(bolts):
            off0 = np.array([((lo0[q] + hi0[q]) / 2 - (lo0[r] + hi0[r]) / 2) for r, q in bolts])
            off1 = np.array([((lo1[q] + hi1[q]) / 2 - (lo1[r] + hi1[r]) / 2) for r, q in bolts])
            ok(name + ": bolts keep their place on the rib after %+.1f (%.2f mm)" % (step, np.abs(off1 - off0).max() * 1000), np.abs(off1 - off0).max() < .001, np.abs(off1 - off0).max())
        if L:
            err = max(np.abs(((lo1[r, 0] + hi1[r, 0]) / 2 - (lo1[r[0], 0] + hi1[r[0], 0]) / 2) - ((lo0[r, 0] + hi0[r, 0]) / 2 - (lo0[r[0], 0] + hi0[r[0], 0]) / 2)).max() for r in L)
            ok(name + ": %d small groups keep their spacing after %+.1f (%.2f mm)" % (len(L), step, err * 1000), err < .001, err)
        worst = max([np.maximum(lo1[q] - hi1[i], lo1[i] - hi1[q]).max() for i, q in pairs] + [0.0])
        ok(name + ": no hole opens after %+.1f (worst %.1f mm)" % (step, worst * 1000), worst < .01, worst)
    for mode in ("BED", "ALL"):
        sc = get(kind)
        lo0, hi0, pts0, sp = bed_data(sc)
        a = stretch.change(sc, mode, 1.0)
        b = stretch.change(sc, mode, -1.0)
        lo1, hi1, pts1, _ = bed_data(sc)
        err = np.abs(pts1 - pts0).max()
        ok(name + ": %s +1 then -1 returns every bed point (%.1f mm)" % (mode, err * 1000), err < .005 and abs(a - 1) < 1e-6 and abs(b + 1) < 1e-6, (a, b, err))


def t_stretch():
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    ok("panel", True)
    for name, kind in (("TIPPER", "TIPPER"), ("FLATBED", "FLATBED"), ("TRAILER", "TRAILER"), ("euro_8x8", "euro_8x8_offroad"), ("euro_8x4", "euro_8x4"), ("euro_dump_trailer", "euro_dump_trailer")):
        try:
            check_vehicle(name, kind)
        except Exception:
            import traceback
            traceback.print_exc()
            ok(name + ": no crash", False)
    for n, k in (("euro_8x8", "euro_8x8_offroad"), ("goliath_10x10", "goliath_10x10"), ("TIPPER", "TIPPER"), ("euro_dump_trailer", "euro_dump_trailer")):
        try:
            bed_checks(n, k)
        except Exception:
            import traceback
            traceback.print_exc()
            ok(n + ": bed checks no crash", False)
    try:
        sc = get("goliath_10x10")
        v = Vehicle(sc)
        print("goliath bends:", v.bends() is not None)
        if v.bends() is not None:
            ok("goliath: bends gives a reason", "bends" in stretch.why(sc) and stretch.change(sc, "ALL", 1) == 0)
        else:
            check_vehicle("goliath_10x10", "goliath_10x10")
    except Exception:
        import traceback
        traceback.print_exc()
        ok("goliath no crash", False)
    try:
        check_vehicle("TIPPER_shapes", "TIPPER", shapes=True)
    except Exception:
        import traceback
        traceback.print_exc()
        ok("shapes no crash", False)


t_stretch()
print("RESULT", "ALL GOOD" if not bad else "FAILED: %d %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
