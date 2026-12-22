"""Every kind of machine the kit has (wheeled, tracked, trailer, attachment) goes in and comes out whole: open the pack, export it, and the sheet says the same and the kit's own checker passes it.
blender -b --factory-startup --python-exit-code 1 -P tests/t_kinds.py [-- part of a pack's name ...]      DDM_PACKS: more zips or folders, split by ;"""
import glob
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401

only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
bad, n_ok = [], 0


def ok(what, good, more=""):
    global n_ok
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if good:
        n_ok += 1
    else:
        bad.append(what)


def sheet_of(path):
    with zipfile.ZipFile(path) as z:
        n = next(x for x in z.namelist() if re.search(r"(^|/)machines/[^/]+\.json$", x))
        return json.loads(z.read(n))


# numbers the add-on works out from the model again: a little off is fine, gone is not
LOOSE = {"wheelbase": .05, "track": .05, "front_share": .06, "com": .02, "closed": .01, "stroke": .01, "jack_m": .03}
# left out means the same as this
SAME = {"start_deg": 0, "reverse": False, "steer": False, "count": 1, "limits_deg": [-180, 180], "drawn": False, "swing": "free", "locked": False, "control": "hold", "axis": "y", "duals": False, "tail_lip": .05}
FREE = {"mesh"}


def lost(a, b, at="", tol=1e-3):
    """What of a is missing or different in b."""
    out = []
    if isinstance(a, dict):
        if not isinstance(b, dict):
            return ["%s: %s -> %s" % (at, str(a)[:60], str(b)[:60])]
        for k, x in a.items():
            if k in FREE and not at:
                continue
            if k not in b:
                if k in SAME and x == SAME[k] or x in ({}, []):
                    continue
                out.append("%s.%s gone (%s)" % (at, k, str(x)[:60]))
            else:
                out += lost(x, b[k], at + "." + k, LOOSE.get(k, tol))
    elif isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            return ["%s: %s -> %s" % (at, str(a)[:60], str(b)[:60])]
        if a and all(isinstance(x, dict) and "node" in x for x in a + b):
            a, b = sorted(a, key=lambda x: x["node"]), sorted(b, key=lambda x: x["node"])
        elif a and all(isinstance(x, str) for x in a + b):
            a, b = sorted(a), sorted(b)
        for i, (x, y) in enumerate(zip(a, b)):
            out += lost(x, y, "%s[%d]" % (at, i), tol)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if abs(a - b) > max(tol, abs(a) * max(tol, .002)):
            out.append("%s: %s -> %s" % (at, a, b))
    elif a != b:
        out.append("%s: %s -> %s" % (at, a, b))
    return out


packs = sorted(glob.glob(os.path.join(boot.KIT, "examples", "packs", "*.zip")))
for p in filter(None, os.environ.get("DDM_PACKS", "").split(";")):
    packs += sorted(glob.glob(os.path.join(p, "*.zip"))) if os.path.isdir(p) else [p]
def machine_in(p):
    with zipfile.ZipFile(p) as z:
        return any(re.search(r"(^|/)machines/[^/]+\.json$", x) for x in z.namelist())


packs = [p for p in packs if machine_in(p)]                      # paint and construction mods hold no machine
if only:
    packs = [p for p in packs if any(w in os.path.basename(p) for w in only)]
ok("there are packs to try (%d)" % len(packs), packs)
for path in packs:
    name = os.path.basename(path)[:-4]
    a = sheet_of(path)
    what = "%s (%s)" % (name, a["kind"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        boot.A.register()
    except Exception:
        pass
    try:
        r = bpy.ops.ddm.open_mod(filepath=path)
    except RuntimeError as e:
        ok(what + ": opens", False, str(e).strip().splitlines()[-1])
        continue
    ok(what + ": opens", "FINISHED" in r, r)
    from dirt_digger_mod_maker import build, check
    sc = bpy.context.scene
    if not sc.ddm.active:
        sc = next((q for q in bpy.data.scenes if q.ddm.active), sc)
    stops = [q.text for q in check.run(sc) if q.level == "STOP"]
    ok(what + ": nothing red in the check", not stops, stops)
    out = os.path.join(boot.OUT, "kinds_" + name + ".zip")
    try:
        build.export(sc, out, png=False)
    except Exception as e:
        ok(what + ": exports", False, "%s: %s" % (type(e).__name__, e))
        continue
    b = sheet_of(out)
    d = lost(a, b)
    ok(what + ": the sheet comes back whole", not d, "%d lost: %s" % (len(d), d[:14]))
    good, words = boot.official(out)
    ok(what + ": the kit's checker passes it", good, words[-700:])
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD (%d)" % n_ok if not bad else "%d FAILED of %d" % (len(bad), n_ok + len(bad)))
sys.exit(1 if bad else 0)
