"""The ready-made starters of the newer kinds:  blender -b --factory-startup --python-exit-code 1 -P tests/t_starters9.py [-- KIND ...]
Each: nothing red or yellow, the kit's checker passes, opening it again keeps everything. The semi pair fits, the buckets fit their machines."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math, zipfile                                          # noqa: E402,E401
import boot, bpy                                              # noqa: E402,E401
from dirt_digger_mod_maker import check, importer, keys, ops, templates  # noqa: E402

bad = []
NEW = ["EXCAVATOR", "DUMPER", "CTL", "BUCKET", "BUCKETX", "SEMI", "FLATSEMI", "TIPSEMI"]
KIND = {"EXCAVATOR": "tracked", "DUMPER": "tracked", "CTL": "tracked", "BUCKET": "attachment", "BUCKETX": "attachment", "SEMI": "wheeled", "FLATSEMI": "trailer", "TIPSEMI": "trailer"}


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if not good:
        bad.append(what)


def diff(a, b, w=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(set(a) | set(b), key=str) for d in diff(a.get(k, "--"), b.get(k, "--"), w + "/" + str(k))]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, w + "/%d" % i)]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= max(2e-3, 2e-3 * abs(a)):
        return []
    return [] if a == b else ["%s: %s -> %s" % (w, str(a)[:60], str(b)[:60])]


def export(name):
    f = os.path.join(boot.OUT, name + ".zip")
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(name + ": export", r == {"FINISHED"} and os.path.isfile(f), r)
    return f


def read(f):
    q = importer.read_zip(f)[1][0]
    for k in ("wheels", "lamps"):
        if q.get(k):
            q[k] = sorted(q[k], key=lambda w: w["node"])
    return q


def points(sc):
    """Every point of every mesh that is no wheel, in the world."""
    bpy.context.view_layer.update()
    for o in sc.objects:
        if o.type == "MESH" and o.ddm.role != "WHEEL":
            for v in o.data.vertices:
                yield o.name, o.matrix_world @ v.co


def empty(sc, start):
    return next(o for o in sc.objects if o.type == "EMPTY" and o.name.startswith(start)).matrix_world.translation


scenes, sheets = {}, {}
want = (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []) or NEW
for key in NEW:
    ok(key + ": on the list of starters", key.rstrip("X") in [k for k, *_ in templates.ITEMS] or key == "BUCKETX")
    if key not in want:
        continue
    r = bpy.ops.ddm.template(kind="BUCKET", tool_for="EXCAVATOR") if key == "BUCKETX" else bpy.ops.ddm.template(kind=key)
    sc = bpy.context.scene
    ok(key + ": made", r == {"FINISHED"} and sc.ddm.kind == KIND[key], (r, sc.ddm.kind))
    found = [(p.level, p.text) for p in check.run(sc) if p.level != "TIP"]
    ok(key + ": nothing red or yellow", not found, found)
    f = export("s9_" + key.lower())
    good, words = boot.official(f)
    if key == "DUMPER":                                      # the kit 9 checker is older than beds on tracks (game 0.5.11)
        words = "\n".join(w for w in words.splitlines() if '"bed" is for a wheeled machine or a trailer' not in w)
    ok(key + ": the kit's checker passes, no warnings", good and "WARN" not in words.upper(), words)
    scenes[key], sheets[key] = sc, read(f)
    mod = sc.ddm.mod_id
    again = bpy.data.scenes.new(key + " again")
    bpy.context.window.scene = again
    importer.open_any(again, f)
    found = [p.text for p in check.run(again) if p.level == "STOP"]
    ok(key + ": opened again, nothing red", not found, found)
    g = export("s9_%s_again" % key.lower())
    d = diff(sheets[key], read(g))
    ok(key + ": opening it again keeps the whole sheet", not d and again.ddm.mod_id == mod, d[:8])
    bpy.context.window.scene = sc
    lowest = min(p.z for _, p in points(sc))
    ok(key + ": nothing under the ground", key.startswith("BUCKET") or lowest > (-.2 if KIND[key] == "trailer" else -.01), lowest)     # the drawn landing legs reach a hand below the ground: the game winds them

# ---- what each one has
q = sheets.get("EXCAVATOR")
if q:
    ok("excavator: tracks, coupler on two pins, excavator controls", q.get("tracks") and len(q["coupler"]["pins"]) == 2 and q["controls"] == "excavator", q.get("coupler"))
    f, s = keys.for_scene(scenes["EXCAVATOR"])
    got = {n: (e["plus"], e["minus"]) for n, e in s.items()}
    ok("excavator: the excavator's keys", got == {"swing": ("A", "D"), "stick": ("W", "S"), "boom": ("K", "I"), "bucket": ("L", "J"), "blade": ("R", "G")}, got)
    c_ = q["cylinders"]
    bores = sorted(round(c["bore"], 2) for c in (c_.values() if isinstance(c_, dict) else c_))
    ok("excavator: cylinders thick enough to dig", bores == [.08, .09, .1, .11], bores)
q = sheets.get("CTL")
if q:
    ok("track loader: tracks, quick plate, its own controls", q.get("tracks") and q["coupler"].get("plate") and q["controls"] == "ctl", (q.get("coupler"), q.get("controls")))
for key, machine in (("BUCKET", "CTL"), ("BUCKETX", "EXCAVATOR")):
    q, m = sheets.get(key), sheets.get(machine)
    if not q:
        continue
    ok(key + ": it goes on the ready machine", q["fits"] == templates.rules.make_id(templates.NAMES[machine]), q["fits"])
    t = q["tool"]
    ok(key + ": a bucket with a volume", t["kind"] == "bucket" and (.05 if key == "BUCKETX" else .2) < t["struck_capacity_m3"] < .9 and len(t["cavity_xz"]) >= 4, t)
    if m:
        ok(key + ": the same kind of coupler as the machine", sorted(q["coupler"]) == sorted(m["coupler"]), (q["coupler"], m["coupler"]))
        if "pins" in q["coupler"]:
            gaps = [(empty(sc_, a) - empty(sc_, b)).length for sc_, (a, b) in ((scenes[key], q["coupler"]["pins"]), (scenes[machine], m["coupler"]["pins"]))]
            ok(key + ": the pins are as far apart as the machine's", abs(gaps[0] - gaps[1]) < .005, gaps)

tractor = scenes.get("SEMI")
if tractor:
    five = empty(tractor, "FIFTH_")
    ok("semi tractor: fifth wheel at a lorry's height", sheets["SEMI"].get("fifth_wheel") and 1.15 <= five.z <= 1.35, five.z)
    tail = min(p.x for _, p in points(tractor))
    ok("semi tractor: at most 1.6 m behind the fifth wheel", five.x - tail <= 1.6, five.x - tail)
    high = [(n, round(p.x - five.x, 2), round(p.z, 2)) for n, p in points(tractor) if p.z > five.z + .02 and p.x - five.x < 1.7]
    ok("semi tractor: nothing above the plate where the trailer swings", not high, high[:5])
for key in ("FLATSEMI", "TIPSEMI"):
    sc = scenes.get(key)
    if not sc:
        continue
    q, pin = sheets[key], empty(sc, "HITCH_")
    ok(key + ": kingpin and landing legs", q["hitch"]["type"] == "kingpin" and q["hitch"].get("jack"), q["hitch"])
    if tractor:
        ok(key + ": the kingpin is level with the fifth wheel", abs(pin.z - empty(tractor, "FIFTH_").z) < .02, pin.z)
    # standing on its legs the plate is a few cm above the tractor's plate
    held = q["hitch"]["jack_m"] - empty(sc, "JACK_").z
    ok(key + ": legs hold the plate a few cm high", .08 <= held <= .2, held)
    low = [(n, round(pin.x - p.x, 2), round(p.z, 2)) for n, p in points(sc) if p.z < pin.z - .02 and pin.x - p.x < 1.6 and abs(pin.x - p.x) > .08]     # the pin itself hangs down
    ok(key + ": room underneath for the tractor", not low, low[:5])
if scenes.get("TIPSEMI"):
    ok("tipper semi: tips from the towing seat", keys.for_scene(scenes["TIPSEMI"])[1]["tip"]["plus"] == "PageUp")

print("%d failed" % len(bad), bad)
sys.exit(1 if bad else 0)
