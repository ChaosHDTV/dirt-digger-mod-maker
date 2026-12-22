"""Groups of ramps, gates and cylinders, and the other side:  blender -b --factory-startup --python-exit-code 1 -P tests/t_groups.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                              # noqa: E402,E401
from mathutils import Matrix, Vector                          # noqa: E402
from dirt_digger_mod_maker import blockedit, build, check, groups, moving, rig   # noqa: E402
from dirt_digger_mod_maker.model import Vehicle               # noqa: E402

bad = []
MODS = ("test_l18_flatbed.zip", "test_l40_lowloader.zip", "test_equipment_trailer.zip", "test_a6_hauler.zip")


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if not good:
        bad.append(what)


def opened(name):
    p = os.path.join(boot.HOME, name)
    bpy.ops.ddm.open_mod(filepath=p if os.path.isfile(p) else os.path.join(boot.MODS, name))
    return bpy.context.scene


def made(kind, **k):
    bpy.ops.ddm.template(kind=kind, **k)
    return bpy.context.scene


def packed(sc):
    """What goes into the mod: the sheet and every part's collision corners."""
    bpy.context.view_layer.update()
    p = build.compile_scene(sc, meshes=True, squeeze=False)
    return p.sheet, {n: sorted(tuple(round(float(x), 4) for x in q) for P, _ in S for q in P) for n, S in p.blocks.items()}


def same(a, b, tol=2e-4):
    return len(a) == len(b) and all(max(abs(x - y) for x, y in zip(p, q)) < tol for p, q in zip(a, b))


def ob(sc, name):
    """An object by the name it has in the mod: Blender adds .001 when another scene has it."""
    return next(o for o in sc.objects if o.name.split(".")[0] == name)


def select(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.hide_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


def names(sc, what="part"):
    return sorted([sorted(o.name.split(".")[0] for o in m) for _, m in groups.listed(sc, what)])


# ---------------------------------------------------------------- opened mods: pairs are grouped, nothing changes
for n in MODS:
    sc = opened(n)
    ramps = [o for o in sc.objects if o.name.startswith(("RampL", "RampR")) and o.type == "MESH" and o.ddm.role == "MOVING"]
    if ramps:
        ok(n + ": the ramps are one group", ["RampL", "RampR"] in names(sc), names(sc))
    else:
        c = names(sc, "cyl")
        ok(n + ": the cylinder pairs are groups", ["CYL_Hoist_L_A", "CYL_Hoist_R_A"] in c and len(c) == 2, c)
    a = packed(sc)
    for gid in [g.gid for g in sc.ddm.groups]:
        groups.ungroup(sc, groups.members(sc, gid))
    ok(n + ": without the groups the export is the same", not len(sc.ddm.groups) and packed(sc) == a)
    groups.auto(sc)
    ok(n + ": grouped again, the export is still the same", len(sc.ddm.groups) and packed(sc) == a)

# ---------------------------------------------------------------- sharing
sc = opened("test_l18_flatbed.zip")
H = groups.hinges(sc)
L, R = ob(sc, "RampL"), ob(sc, "RampR")
g, m = groups.of(sc, L)
ok("group has a name and a colour", g is not None and g.name == "Ramps" and g.colour in "12345678", g and g.name)
H[L].ddm.lo = -21
ok("limits reach the other ramp", abs(H[R].ddm.lo + 21) < 1e-4, H[R].ddm.lo)
H[R].ddm.hi = 2
ok("and back, from either side", abs(H[L].ddm.hi - 2) < 1e-4)
H[L].ddm.start = -1
L.ddm.ramp_speed = 31
R.ddm.ramp_nm = 4321
ok("start angle, speed and strength too", abs(H[R].ddm.start + 1) < 1e-4 and R.ddm.ramp_speed == 31 and L.ddm.ramp_nm == 4321)
legs = ob(sc, "RearLegs")
ok("others are not touched", abs(H[legs].ddm.lo) < 1e-4 and legs.ddm.ramp_speed != 31)
q = packed(sc)[0]
p = {k: v for k, v in q["pins"].items() if v["child"].startswith("Ramp") and v["child"] != "RampLever"}
ok("both ramps in the sheet with the same numbers", len(p) == 2 and len({str((v["limits_deg"], v["start_deg"], v["motor"]["deg_per_s"], v["motor"]["torque_nm"])) for v in p.values()}) == 1, p)
L.ddm.pose = 60
a = moving.angles(Vehicle(sc))
ok("one slider moves both", abs(a[L] - a[R]) < .01 and abs(a[L]) > 5 and abs(R.ddm.pose - 60) < .5, (a[L], a[R], R.ddm.pose))
ok("but not the legs", abs(a[legs]) < .01)
moving.rest(sc)
R.ddm.own_values = True
H[L].ddm.lo = -19
L.ddm.ramp_speed = 22
ok("own values: that one stays", abs(H[R].ddm.lo + 21) < 1e-4 and R.ddm.ramp_speed == 31)
L.ddm.pose = 50
ok("and its slider is its own", R.ddm.pose == 0)
moving.rest(sc)
R.ddm.own_values = False
L.ddm.ramp_speed = 23
ok("sharing again", R.ddm.ramp_speed == 23)

# ungroup and group again with differences
select(L)
ok("ungroup", bpy.ops.ddm.ungroup() == {"FINISHED"} and not names(sc), names(sc))
H[L].ddm.lo, H[R].ddm.lo = -17, -23
select(R, L)
ok("group the selected: the last clicked one leads", bpy.ops.ddm.group() == {"FINISHED"} and names(sc) == [["RampL", "RampR"]] and abs(H[R].ddm.lo + 17) < 1e-4, (names(sc), H[R].ddm.lo))
select(ob(sc, "RearLegs"))
try:
    r = bpy.ops.ddm.group()
except RuntimeError:
    r = {"CANCELLED"}
ok("a single part makes no group", r == {"CANCELLED"} and names(sc) == [["RampL", "RampR"]])

# the panel's row selects everything
select()
bpy.ops.ddm.group_pick(gid=groups.of(sc, L)[0].gid)
ok("the group row selects its members", L.select_get() and R.select_get() and not legs.select_get())

# a deleted member shrinks the group
bpy.data.objects.remove(R, do_unlink=True)
ok("deleting a member ends a pair", not groups.listed(sc, "part"))
groups.prune(sc)
ok("and it is forgotten", not len(sc.ddm.groups) and not L.ddm.gid)

# ---------------------------------------------------------------- saved and opened again
sc = opened("test_equipment_trailer.zip")
g, was = sc.ddm.groups[0], sc.name
g.name, g.colour = "My ramps", "5"
path = os.path.join(boot.OUT, "t_groups.blend")
bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
bpy.ops.wm.open_mainfile(filepath=path)
sc = bpy.data.scenes.get(was)
ok("groups are kept in the .blend", sc is not None and len(groups.listed(sc, "part")) == 1 and sc.ddm.groups[0].name == "My ramps" and sc.ddm.groups[0].colour == "5")

# ---------------------------------------------------------------- cylinders
sc = opened("test_a6_hauler.zip")
H = groups.hinges(sc)
A = sc.objects["CYL_Hoist_L_A"] if "CYL_Hoist_L_A" in sc.objects else next(o for o in Vehicle(sc).role("RAM_A") if o.name.startswith("CYL_Hoist_L"))
B = next(o for o in Vehicle(sc).role("RAM_A") if o.name.startswith("CYL_Hoist_R"))
S = next(o for o in Vehicle(sc).role("RAM_A") if o.name.startswith("CYL_Steer_L"))
A.ddm.lever = "boom"
A.ddm.bore, A.ddm.rod, A.ddm.seconds, A.ddm.flip = .19, .11, 6, True
A.ddm.mount, A.ddm.mount_size = "BALL", 1.4
A.ddm.partner.ddm.mount = "BALL"
ok("lever, bore, rod, speed, keys and mount reach the other cylinder", (B.ddm.lever, B.ddm.flip, B.ddm.mount) == ("boom", True, "BALL") and abs(B.ddm.bore - .19) < 1e-5 and abs(B.ddm.rod - .11) < 1e-5 and abs(B.ddm.seconds - 6) < 1e-5 and abs(B.ddm.mount_size - 1.4) < 1e-5, (B.ddm.lever, B.ddm.bore))
ok("its rod end too", B.ddm.partner.ddm.mount == "BALL")
ok("the steering pair is left alone", S.ddm.lever == "steer" and abs(S.ddm.bore - .19) > 1e-4)
A.ddm.lever_own = "mast"
ok("a lever name of your own too", B.ddm.lever_own == "mast")
q = packed(sc)[0]["cylinders"]
h = [v for k, v in q.items() if "Hoist" in k]
ok("both the same in the sheet", len(h) == 2 and h[0]["lever"] == h[1]["lever"] == "mast" and h[0]["bore"] == h[1]["bore"] == .19, h)

# ---------------------------------------------------------------- a tracked machine: the boom's two cylinders
sc = made("EXCAVATOR")
v = Vehicle(sc)
one = next(o for o in v.role("RAM_A") if o.name.startswith("CYL_Boom"))
part = v.ram(one).moves
rig.remove_ram(sc, one)
two = rig.guess_ram(sc, part, True)
bpy.context.view_layer.update()
groups.auto(sc)
m = groups.of(sc, two[0])[1]
ok("tracked: two boom cylinders are grouped", len(m) == 2 and set(m) == set(two), names(sc, "cyl"))
two[0].ddm.seconds = 7.5
ok("tracked: shared", abs(two[1].ddm.seconds - 7.5) < 1e-5, two[1].ddm.seconds)
q = packed(sc)[0]["cylinders"]
ok("tracked: the sheet keeps them as a pair on one pin", len([c for k, c in q.items() if "boom" in k.lower() and c.get("pair") == "parallel"]) == 2, q)

# ---------------------------------------------------------------- make the other side: a door on a hinge that stands upright
sc = made("TIPPER")
s = sc.ddm
v = Vehicle(sc)
me = bpy.data.meshes.new("DoorL")
me.from_pydata([(x, y, z) for x in (-.4, .4) for y in (-.04, .04) for z in (-.3, .3)], [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
me.update()
door = bpy.data.objects.new("DoorL", me)
sc.collection.objects.link(door)
door.location = (1.0, 1.35, 1.6)
select(door)
bpy.ops.ddm.mark(role="MOVING")
H = groups.hinges(sc)
h = H[door]
h.ddm.axis, h.ddm.lo, h.ddm.hi = "z", 0, 80
moving.rest(sc)
M = h.matrix_world.copy()
M.translation = Vector((.6, 1.36, 1.6))
h.matrix_world = M
bpy.context.view_layer.update()
rams = rig.guess_ram(sc, door)
for a in rams:
    a.ddm.mount = a.ddm.partner.ddm.mount = "PIN"
blockedit.new_block(sc, door, blockedit.model_points(sc, door))
bpy.context.view_layer.update()
ok("off the middle and alone: the other side can be made", groups.can_mirror(sc, door))
ok("make the other side", bpy.ops.ddm.other_side(name=door.name) == {"FINISHED"})
R = groups.partner(sc, door)
ok("the new one is called for its side and lies mirrored", R is not None and R.name == "DoorR" and abs(R.matrix_world.translation.y + door.matrix_world.translation.y) < 1e-4, R and (R.name, tuple(R.matrix_world.translation)))
H = groups.hinges(sc)
ok("its hinge: mirrored place, turning the mirrored way", R in H and abs(H[R].matrix_world.translation.y + H[door].matrix_world.translation.y) < 1e-4 and (H[R].ddm.lo, H[R].ddm.hi) == (-80, 0), R in H and (H[R].ddm.lo, H[R].ddm.hi))
ok("they are one group", groups.of(sc, door)[1] and R in groups.of(sc, door)[1])
ok("their cylinders too", any(len(m) == 2 for _, m in groups.listed(sc, "cyl") if rams[0] in m), names(sc, "cyl"))
ok("the collision block came along, mirrored", blockedit.shapes(Vehicle(sc), R) and blockedit.alike(sc, door, R))
ok("mirrored faces face the same way as the original's", [p.normal.dot(p.center) > 0 for p in R.data.polygons] == [p.normal.dot(p.center) > 0 for p in door.data.polygons], [round(p.normal.dot(p.center), 2) for p in R.data.polygons])
door.ddm.pose = 100
a = moving.angles(Vehicle(sc))
ok("the slider opens both outwards, mirrored", abs(a[door] + a[R]) < .5 and abs(a[door]) > 20, (a[door], a[R]))
moving.rest(sc)
H[door].ddm.hi = 70
ok("a limit is shared in the mirrored sense", abs(H[R].ddm.lo + 70) < 1e-4, (H[R].ddm.lo, H[R].ddm.hi))
sheet, blocks = packed(sc)
P = {v["child"]: v for v in sheet["pins"].values()}
ok("in the sheet", P.get("DoorL", {}).get("limits_deg") == [0, 70] and P.get("DoorR", {}).get("limits_deg") == [-70, 0], P)
ok("the collision in the export is mirrored", same(blocks["DoorL"], sorted((x, -y, z) for x, y, z in blocks["DoorR"]), 2e-3), (blocks["DoorL"][:3], blocks["DoorR"][:3]))
ok("a second time there is nothing to do", not groups.can_mirror(sc, door))
bpy.context.view_layer.update()
ok("nothing red about the two", not [p.text for p in check.run(sc) if p.level == "STOP" and "Door" in p.text], [p.text for p in check.run(sc) if p.level == "STOP"])

print("\nRESULT:", "all passed" if not bad else "%d failed: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
