"""The four tools one after the other on one truck: a piece out, shorter, lighter, onto the shelf and onto another truck."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy
os.environ["DDM_SHELF"] = os.path.join(boot.OUT, "shelf_together")
import shutil
import numpy as np
from dirt_digger_mod_maker import build, check, cut, lighter, loose, shelf, stretch
from dirt_digger_mod_maker.model import Vehicle
bad = []


def ok(what, good, more=""):
    print("  ok   " if good else "  FAIL ", what, "" if good else more)
    if not good:
        bad.append(what)


stops = lambda sc: sorted(p.text for p in (check.run(sc), sc.ddm.problems)[1] if p.level == "STOP")


def t_together():
    shutil.rmtree(os.environ["DDM_SHELF"], ignore_errors=True)
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x8_offroad.zip"))
    sc = bpy.context.scene
    v = Vehicle(sc)
    f = v.frame
    ax = v.axles()
    a = stretch.change(sc, "ALL", -.5)
    ok("with the tank in the way it gets only a little shorter", -.2 < a < 0, a)
    size = lambda: [round(float(x), 3) for x in np.sort((lambda q: (q[1] - q[0])[(np.abs((q[0] + q[1])[:, 1] / 2) > .5) & ((q[1] - q[0])[:, 1:].max(1) > .3)][:, 0])(loose.bounds(loose.world(f), *loose.pieces(f.data))))]
    s0 = size()
    stretch.change(sc, "ALL", .5)
    s1 = size()
    stretch.change(sc, "ALL", -.5)
    ok("tanks, boxes and mudguards keep their length when it gets longer", s0 == s1, [q for q in zip(s0, s1) if q[0] != q[1]][:8])
    at, n = loose.pieces(f.data)
    lo, hi = loose.bounds(loose.world(f), at, n)
    r = max(w.ddm.radius for w in v.wheels())
    k = np.flatnonzero((hi[:, 0] < ax[1] - .55 * r) & (lo[:, 0] > ax[2] + .55 * r) & (np.abs((lo + hi)[:, 1] / 2) > .5) & (hi[:, 2] < 1.45))
    t0 = lighter.count(sc)
    import json
    bpy.ops.ddm.cut(spots=json.dumps([[f.name, int(i)] for i in k]))
    tank = bpy.context.object
    ok("tanks and boxes are a part of their own", tank is not f and tank.parent is f and lighter.count(sc) == t0, (tank.name, len(k)))
    bpy.ops.ddm.shelf_save(title="Tanks")
    bpy.ops.ddm.piece_end(what="DELETE")
    b = stretch.change(sc, "ALL", -.5)
    print("       shorter by", round(-a, 3), "with them,", round(-b, 3), "without")
    ok("without them it gets shorter", b < -.2, b)
    ok("nothing new is wrong", not stops(sc), stops(sc))
    r = lighter.lighten(sc, 70)
    ok("then lighter", r["after"] < .75 * r["before"], r)
    stretch.change(sc, "ALL", .5)
    ok("longer again: what changed has no old model any more", f.ddm.heavy is None)
    n0 = lighter.count(sc)
    lighter.show(sc, True)
    lighter.show(sc, False)
    ok("comparing still gives back what was there", lighter.count(sc) == n0, (n0, lighter.count(sc)))
    lighter.keep(sc)
    ok("still nothing wrong", not stops(sc), stops(sc))
    p = os.path.join(boot.OUT, "together.zip")
    sc.ddm.auto_id = False
    sc.ddm.mod_id = "together"
    build.export(sc, p)
    good, words = boot.official(p)
    ok("the kit takes it", good, words[-600:])
    good, words = boot.game_rules(p)
    ok("so do the game's rules", good, words[-600:])
    bpy.ops.ddm.template(kind="TRAILER")
    sc = bpy.context.scene
    bpy.ops.ddm.shelf_put(file="Tanks.blend")
    ok("the tanks hang on another vehicle", bpy.context.object.parent is Vehicle(sc).frame and not stops(sc), stops(sc))


t_together()
print("RESULT in Blender %s: %s" % (bpy.app.version_string, "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad)))
