"""A machine opened from its .blend must stand the way its finished zip does: the front in front, every place where it belongs.
DDM_PAIRS: file.blend>file.zip, split by ;   (without it, a loader made here without its sheet)
blender -b --factory-startup --python-exit-code 1 -P tests/t_facing.py"""
import os
import sys
from types import SimpleNamespace as N

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401
from mathutils import Matrix, Vector                           # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:400]))
    if not good:
        bad.append(what)


def places(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        boot.A.register()
    except Exception:
        pass
    (bpy.ops.ddm.open_blend if path.endswith(".blend") else bpy.ops.ddm.open_mod)(filepath=path)
    sc = next((q for q in bpy.data.scenes if q.ddm.active), bpy.context.scene)
    out = {}
    for o in sc.objects:
        if o.ddm.role not in ("NONE", "SHAPE", "FRAME", "WHEEL", "RAMMESH", "RAMOWN") and o.type == "EMPTY":
            out[o.name.split(".")[0]] = o.matrix_world.translation.copy()
    return out


from dirt_digger_mod_maker import blendopen, keys              # noqa: E402


def empties(**at):
    return [N(name=n, type="EMPTY", matrix_world=Matrix.Translation(Vector(p))) for n, p in at.items()]


loader = dict(WHL_1L=(0, -1.4, .6), WHL_1R=(1.8, -1.4, .6), WHL_2L=(0, 1.4, .6), WHL_2R=(1.8, 1.4, .6), SEAT=(.9, .6, 1.8))
sheet = {"kind": "wheeled", "wheels": [{"node": "WHL_%d%s" % (i, s), "axle": a} for i, a in ((1, "front"), (2, "rear")) for s in "LR"]}
ok("a loader with its sheet: the front axle is in front, not the seat", blendopen.find_front(empties(**loader), sheet)[0] == "-y", blendopen.find_front(empties(**loader), sheet))
ok("without a sheet: the tool is in front", blendopen.find_front(empties(COUPLER_Plate=(.9, -3, .8), **loader), None)[0] == "-y")
for n, w in (("Door", "Door"), ("Coupler", "Coupler"), ("RampL", "Ramp"), ("Ramp Left", "Ramp"), ("ArmR", "Arm")):
    got = keys.plain({"x": {"parts": [N(name=n)]}}, "x")
    ok("lever words: %s -> %s" % (n, w), got == w, got)
for pair in filter(None, os.environ.get("DDM_PAIRS", "").split(";")):
    a, b = pair.split(">")
    A, B = places(a), places(b)
    both = sorted(n for n in set(A) & set(B) if not n.startswith(("LAMP", "Weight")))      # lamps and the weight's middle may be set again when a mod is finished
    off = [(n, tuple(round(x, 2) for x in A[n]), tuple(round(x, 2) for x in B[n])) for n in both if (A[n] - B[n]).length > .06]
    ok("%s stands as in its zip (%d places)" % (os.path.basename(a), len(both)), len(both) > 1 and not off, off[:4])
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED" % len(bad))
sys.exit(1 if bad else 0)
