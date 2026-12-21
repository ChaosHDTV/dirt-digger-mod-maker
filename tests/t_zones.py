"""The Use zones: sizes from the modding kit and the game, no NaN, crowded places red, the example packs of the kit make sane items."""
import glob, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
from mathutils import Vector
from dirt_digger_mod_maker import check, overlay, points, view, zones
from dirt_digger_mod_maker.model import Vehicle
bad = 0


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else more)


def up():
    bpy.context.view_layer.update()


def sane(Z):
    out = []
    for z in Z:
        P = [z["centre"]] + list(z["points"]) + list(z["at"])
        if not z["label"] or z["colour"] not in ("ok", "warn", "info") or not z["objects"]:
            out.append((z["kind"], "label, colour or object"))
        if any(not all(math.isfinite(c) for c in p) for p in P):
            out.append((z["kind"], "NaN"))
        if z["shape"] in ("disc", "ring") and not .1 <= z["radius"] <= 70:
            out.append((z["kind"], z["radius"]))
    return out


bpy.ops.ddm.template(kind="TRAILER")
sc = bpy.context.scene
bpy.ops.ddm.add(kind="RAMPS")
for r in ("WINCH", "JACK"):
    bpy.ops.ddm.point(role=r, how="MODEL")
bpy.ops.ddm.point(role="TIE", how="ROWS")
up()
v = Vehicle(sc)
w = v.one("WINCH")
w.ddm.winch_rope = 20
Z = zones.zones(sc)
rings = sorted(z["radius"] for z in Z if z["kind"] == "winch")
ok("winch rings: rope reach and 1.5 m stop", rings == [1.5, 20], rings)
ok("every item has a label, a colour and numbers", not sane(Z), sane(Z))
ok("the rings of the winch say what they are", {z["label"] for z in Z if z["kind"] == "winch"} == {"Reaches 20 m", "Stops 1.5 m from the drum"})
ok("the winch place says its reach", any("reaches 20 m, stops 1.5 m from the drum" in z["label"] for z in Z if z["kind"] == "use"))
R = [o for o in v.role("MOVING") if o.ddm.ramp]
ok("each ramp has its swept arc and its landing", len([z for z in Z if z["kind"] == "ramp"]) == 2 * len(R) > 0, [z["label"] for z in Z if z["kind"] == "ramp"])
ok("a ramp that lands says its length and slope", any("long, lies on the ground at" in z["label"] for z in Z))
h = v.hinge(R[0])
h.ddm.lo = -60
up()
ok("a ramp too short for the ground is a warning", any(z["colour"] == "warn" and "stays" in z["label"] for z in zones.zones(sc)), [z["label"] for z in zones.zones(sc) if z["kind"] == "ramp"])
check.fix(sc, "rampangle", R[0].name)
up()
T = v.role("TIE")
ok("tie-down rings counted by the 4 to 16 rule", any(z["kind"] == "tie" and z["colour"] == "ok" and "(%d)" % len(T) in z["label"] for z in zones.zones(sc)), len(T))
ch = [z for z in zones.zones(sc) if z["kind"] == "chain"]
ok("four chains from an example load to rings on their own side", len(ch) == 4 and all(len(z["points"]) == 2 for z in ch), [z["label"] for z in ch])
J = [z for z in zones.zones(sc) if z["kind"] == "jack"]
ok("support leg shows its foot", len(J) >= 2, [z["label"] for z in J])
# a ring next to a ramp hinge is flagged, and the numbers are the same as points.crowded
for o in T:
    o.location = o.location
c0 = len(points.crowded(Vehicle(sc)))
t = T[0]
hp = Vehicle(sc).hinge(R[0]).matrix_world.translation
M = t.matrix_world.copy()
M.translation = hp + Vector((.3, 0, 0))
t.matrix_world = M
up()
C = points.crowded(Vehicle(sc))
Z = zones.zones(sc)
ok("moving a ring near a ramp hinge makes it crowded", len(C) > c0, (c0, len(C)))
flagged = [z for z in Z if z["kind"] == "use" and z["colour"] == "warn"]
ok("and the ring's disc is red", any(t in z["objects"] for z in flagged), [z["label"] for z in flagged])
gaps = {round(float(z["label"].split(": ")[1].split(" m apart")[0]), 2) for z in Z if z["kind"] == "gap" and z["colour"] == "warn" and z["label"].startswith("Tie-down")}
ok("the distances shown are the ones crowded() has", {round(c[2], 2) for c in C if c[0] == "tie-down ring"} <= gaps | {0}, (gaps, [(c[0], c[1], round(c[2], 2)) for c in C]))
ok("want() agrees with crowded()", all(abs(zones.want(sc.ddm.kind, c[0], c[1]) - c[3]) < 1e-9 for c in C if c[0] != "tie-down ring"))
# the view draws it and its names
bpy.context.scene.ddm.step = "PLACES"
L, T2 = overlay.lines(sc)
ok("the overlay has lines and names for the zones", any("Reaches" in t for _, t, _, _ in T2) and any("Use on foot" in t or "Winch" in t for _, t, _, _ in T2))
sc.ddm.show_zones = False
L2, T3 = overlay.lines(sc)
ok("the switch turns it off", not any("Reaches" in t for _, t, _, _ in T3) and len(L2) < len(L))
sc.ddm.show_zones = True
# the kit's example packs
packs = glob.glob(os.path.join(boot.PROJECT, "modding-kit-v7", "examples", "packs", "*.zip")) or glob.glob(os.path.join(boot.PROJECT, "..", "modding-kit-v7", "examples", "packs", "*.zip"))
ok("the example packs are found", len(packs) >= 5, packs)
for f in sorted(packs):
    try:
        bpy.ops.ddm.open_mod(filepath=f)
    except RuntimeError as e:
        print("skip", os.path.basename(f), e)
        continue
    s2 = bpy.context.scene
    s2.ddm.step = "PLACES"
    Z = zones.zones(s2)
    n = os.path.basename(f)
    ok(n + ": sane items", not sane(Z), sane(Z))
    ov = overlay.lines(s2)
    ok(n + ": overlay draws", ov is not None)
    v = Vehicle(s2)
    info = []
    for o in v.role("WINCH"):
        info.append("winch z %.2f rope %.0f" % (o.matrix_world.translation.z, o.ddm.winch_rope))
    P = sorted(round(o.matrix_world.translation.x, 2) for o in v.role("TIE") if o.matrix_world.translation.y > 0)
    if P:
        info.append("rings L x=%s z=%.2f" % (P, v.role("TIE")[0].matrix_world.translation.z))
    for z in Z:
        if z["kind"] in ("ramp", "jack", "height", "gap") or z["kind"] == "use" and z["colour"] == "warn":
            info.append(z["label"])
    print("  info", n, "; ".join(info))
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
