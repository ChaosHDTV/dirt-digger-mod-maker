"""Changing collision blocks, also with things moved:  blender -b --factory-startup --python-exit-code 1 -P tests/t_collision.py"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy, bmesh                                       # noqa: E402,E401
import numpy as np                                            # noqa: E402
from mathutils import Matrix, Vector                          # noqa: E402
from dirt_digger_mod_maker import blockedit, build, groups, moving, overlay, panel, view   # noqa: E402
from dirt_digger_mod_maker.model import Vehicle, owner        # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if not good:
        bad.append(what)


def opened(name):
    p = os.path.join(boot.HOME, name)
    bpy.ops.ddm.open_mod(filepath=p if os.path.isfile(p) else os.path.join(boot.MODS, name))
    return bpy.context.scene


def ob(sc, name):
    return next(o for o in sc.objects if o.name.split(".")[0] == name)


def blocks(sc, part):
    return blockedit.shapes(Vehicle(sc), part)


def places(sc, part):
    """Every block's corners as seen from its part, which is what gets saved."""
    bpy.context.view_layer.update()
    return [blockedit.local(o, part) for o in blocks(sc, part)]


def same(A, B, tol=1e-5):
    """Two lists of corner clouds say the same blocks."""
    def near(a, b):
        d = np.linalg.norm(a[:, None] - b[None], axis=2)
        return d.min(1).max() < tol and d.min(0).max() < tol
    return len(A) == len(B) and all(any(near(a, b) for b in B) for a in A) and all(any(near(a, b) for a in A) for b in B)


def mirrored(A):
    return [a * (1, -1, 1) for a in A]


def exported(sc, name):
    """A part's collision corners as they go into the mod."""
    bpy.context.view_layer.update()
    p = build.compile_scene(sc, meshes=True, squeeze=False)
    return [np.asarray(P, "f8") for P, _ in p.blocks[next(n for n in p.blocks if n.split(".")[0] == name)]]


def click(sc, part, i=0):
    bpy.ops.ddm.solid_part(name=part.name)
    bpy.ops.ddm.solid_pick(name=blocks(sc, part)[i].name)
    return blocks(sc, part)[i]


def flags(sc):
    bpy.context.view_layer.update()
    return {o.name: (o.hide_select, o.hide_get()) for o in sc.objects if o.name in bpy.context.view_layer.objects}


def convex(o):
    """A closed hull: no corner stands out beyond any face."""
    o.data.update()
    P = blockedit.raw(o.data)
    n = np.array([p.normal for p in o.data.polygons])
    at = np.array([P[p.vertices[0]] for p in o.data.polygons])
    d = (n * at).sum(1)
    out = n @ P.mean(0) - d
    n[out > 0] *= -1
    d[out > 0] *= -1
    big = np.array([p.area > 1e-5 for p in o.data.polygons])
    return len(P) >= 4 and (P @ n[big].T - d[big]).max() < 2e-3


def lower(sc, *ramps):
    for r in ramps:
        r.ddm.pose = 100
    bpy.context.view_layer.update()


def angle(sc, p):
    return moving.angles(Vehicle(sc))[p]


# ---------------------------------------------------------------- A3: edited lowered = edited at rest
def work(sc, L, posed):
    """A run of edits on the left ramp; posed: with the ramps down the whole time."""
    sc.ddm.step = "SOLID"
    if posed:
        lower(sc, L)
    a = angle(sc, L)
    held = []

    def still(what):
        bpy.context.view_layer.update()
        if abs(angle(sc, L) - a) > 1e-3:
            held.append(what)
    o = click(sc, L)
    bpy.ops.ddm.solid_wedge(end="TIP", side="TOP", amount=4)
    still("wedge")
    bpy.ops.ddm.solid_grow(amount=1.5)
    still("grow")
    o.location.x += .07                                       # by hand: move, turn, size
    o.scale.z *= 1.3
    o.rotation_mode = "XYZ"
    o.rotation_euler.y += .05
    bpy.context.view_layer.update()
    blockedit.follow(sc)
    still("moving by hand")
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(o.data)
    bm.verts.ensure_lookup_table()
    bm.verts[0].co.z += .02
    bmesh.update_edit_mesh(o.data)
    blockedit.follow(sc)
    bpy.ops.object.mode_set(mode="OBJECT")
    blockedit.follow(sc)
    still("Edit Mode")
    bpy.ops.ddm.solid_new()
    still("new block")
    bpy.ops.ddm.solid_copy()
    still("copy")
    bpy.ops.ddm.solid_remove()
    still("delete")
    return held


R0 = opened("test_l18_flatbed.zip")
held = work(R0, ob(R0, "RampL"), False)
rest, rest_r = places(R0, ob(R0, "RampL")), places(R0, ob(R0, "RampR"))
rest_x = exported(R0, "RampL")
sc = opened("test_l18_flatbed.zip")
L, R = ob(sc, "RampL"), ob(sc, "RampR")
held = work(sc, L, True)
ok("the ramp stays down through every collision button and edit", not held and abs(angle(sc, L)) > 10, (held, angle(sc, L)))
a, b = places(sc, L), places(sc, R)
ok("edited with the ramp down = edited at rest, to 0.01 mm", same(a, rest) and len(a) == len(rest), [np.abs(x.mean(0) - y.mean(0)).max() for x, y in zip(a, rest)])
ok("the other ramp too", same(b, rest_r))
ok("the other ramp is the mirror image", same(mirrored(a), b), (len(a), len(b)))
x = exported(sc, "RampL")
ok("and so is what goes into the mod", same(x, rest_x))
ok("the export's left and right are mirror images", same(mirrored(x), exported(sc, "RampR"), 1e-4))

# a move in the world while down lands in the part's own space
sc = opened("test_l18_flatbed.zip")
L = ob(sc, "RampL")
sc.ddm.step = "SOLID"
before = places(sc, L)[0]
lower(sc, L)
o = click(sc, L)
o.matrix_world = Matrix.Translation((0, 0, .1)) @ o.matrix_world
bpy.context.view_layer.update()
after = places(sc, L)[0]
want = np.array(L.matrix_world.to_3x3().inverted() @ Vector((0, 0, .1)))
ok("moved 10 cm up on the lowered ramp: 10 cm square to the ramp", np.abs((after - before) - want).max() < 1e-4 and abs(want[0]) > .01, ((after - before)[0], want))
bpy.ops.ddm.solid_auto()
ok("new automatic blocks with the ramp down sit on the part", abs(angle(sc, L)) > 10 and np.abs(places(sc, L)[0].max(0) - blockedit.model_points(sc, L).max(0)).max() < .01 and np.abs(places(sc, L)[0].min(0) - blockedit.model_points(sc, L).min(0)).max() < .01, (places(sc, L)[0].max(0), blockedit.model_points(sc, L).max(0)))

# ---------------------------------------------------------------- A1: the automatic blocks become own ones
sc = opened("test_l18_flatbed.zip")
L, legs = ob(sc, "RampL"), ob(sc, "RearLegs")
for o in blocks(sc, legs):
    blockedit.remove(o)
legs.ddm.collision = "AUTO"
x = exported(sc, "RearLegs")
bpy.ops.ddm.solid_part(name=legs.name)
ok("clicking a part picks it", blockedit.chosen(bpy.context) == legs)
ok("\"Change these blocks\"", bpy.ops.ddm.solid_auto() == {"FINISHED"} and legs.ddm.collision == "MANUAL" and len(blocks(sc, legs)) == len(x), (len(blocks(sc, legs)), len(x)))
ok("turns them into own blocks, the export unchanged", same(exported(sc, "RearLegs"), x, 1e-3))
bpy.ops.ddm.solid_new()
o = click(sc, legs, -1)
ok("clicking a block in the list selects just it", [q for q in bpy.context.selected_objects] == [o] and bpy.context.object == o)
n = len(blocks(sc, legs))
ok("asking again makes them anew", bpy.ops.ddm.solid_auto() == {"FINISHED"} and len(blocks(sc, legs)) == n - 1)

# ---------------------------------------------------------------- A4: the shape tools
sc = opened("test_l18_flatbed.zip")
L, R = ob(sc, "RampL"), ob(sc, "RampR")
sc.ddm.step = "SOLID"
o = click(sc, L)
P = places(sc, L)[0]
back = P[:, 0].min()                                         # the ramps are at the back of the trailer, so their tips point to -x
tip = P[:, 0] < back + .1
deck_end = P[:, 0] > P[:, 0].max() - .1
top0, deck0 = P[tip][:, 2].max(), P[deck_end][:, 2].max()
bpy.ops.ddm.solid_wedge(end="TIP", side="TOP", amount=2)
Q = places(sc, L)[0]
top1, deck1 = Q[Q[:, 0] < back + .1][:, 2].max(), Q[Q[:, 0] > Q[:, 0].max() - .1][:, 2].max()
ok("wedge: the tip comes down by the amount, the deck end stays, always convex", abs((top0 - top1) - .02) < .005 and abs(deck0 - deck1) < .005 and convex(o), (top0 - top1, deck0 - deck1))
size = np.ptp(places(sc, L)[0], axis=0)
bpy.ops.ddm.solid_grow(amount=3)
ok("grow 3 cm: 6 cm more in every direction", np.abs(np.ptp(places(sc, L)[0], axis=0) - size - .06).max() < .015 and convex(o), np.ptp(places(sc, L)[0], axis=0) - size)
bpy.ops.ddm.solid_grow(amount=-3)
ok("shrink takes it back", np.abs(np.ptp(places(sc, L)[0], axis=0) - size).max() < .015 and convex(o))
whole = places(sc, L)
bpy.ops.ddm.solid_split()
two = blocks(sc, L)
ok("split: two convex halves", len(two) == 2 and all(convex(q) for q in two) and len(bpy.context.selected_objects) == 2)
both = np.concatenate(places(sc, L))
ok("that reach as far as the one did", np.abs(both.min(0) - whole[0].min(0)).max() < 1e-4 and np.abs(both.max(0) - whole[0].max(0)).max() < 1e-4)
ok("and on the other ramp too", len(blocks(sc, R)) == 2 and same(mirrored(places(sc, L)), places(sc, R)))
r = bpy.ops.ddm.solid_join()
ok("join: one convex block again", r == {"FINISHED"} and len(blocks(sc, L)) == 1 and convex(blocks(sc, L)[0]) and len(blocks(sc, R)) == 1, (r, len(blocks(sc, L)), len(blocks(sc, R)), [convex(q) for q in blocks(sc, L)]))
o = blocks(sc, L)[0]
o.rotation_mode = "XYZ"
o.rotation_euler.y += .3
bpy.context.view_layer.update()
bpy.ops.ddm.solid_turn()
M = blockedit.model_points(sc, L)
ok("turn: it lies the model's way again", abs(blockedit.slope(places(sc, L)[0]) - blockedit.slope(M)) % (np.pi / 2) < .02 or abs(abs(blockedit.slope(places(sc, L)[0]) - blockedit.slope(M)) % (np.pi / 2) - np.pi / 2) < .02, (blockedit.slope(places(sc, L)[0]), blockedit.slope(M)))
bpy.ops.ddm.solid_fit()
P = places(sc, L)[0]
ok("fit: round the part's model again", np.abs(P.min(0) - M.min(0)).max() < .035 and np.abs(P.max(0) - M.max(0)).max() < .035, (P.min(0) - M.min(0), P.max(0) - M.max(0)))
for _ in range(40):
    if len(blocks(sc, L)) >= 32:
        break
    bpy.ops.ddm.solid_pick(name=blocks(sc, L)[0].name)
    bpy.ops.ddm.solid_copy()
try:
    r = bpy.ops.ddm.solid_copy()
except RuntimeError:
    r = {"CANCELLED"}
ok("never more than 32 blocks on a part", len(blocks(sc, L)) == 32 and r == {"CANCELLED"}, (len(blocks(sc, L)), r))

# a block from faces picked in Edit Mode, with the ramp down
sc = opened("test_l18_flatbed.zip")
L = ob(sc, "RampL")
lower(sc, L)
n, old = len(blocks(sc, L)), {o.name for o in blocks(sc, L)}
for q in bpy.context.view_layer.objects:
    q.select_set(False)
L.hide_set(False)
L.select_set(True)
bpy.context.view_layer.objects.active = L
bpy.ops.object.mode_set(mode="EDIT")
bm = bmesh.from_edit_mesh(L.data)
for f in bm.faces:
    f.select_set(True)
bmesh.update_edit_mesh(L.data)
bpy.ops.ddm.solid_faces()
bpy.ops.object.mode_set(mode="OBJECT")
M = blockedit.model_points(sc, L)
P = places(sc, L)[next(i for i, o in enumerate(blocks(sc, L)) if o.name not in old)]
ok("block round the selected faces, ramp down: sits on the part", len(blocks(sc, L)) == n + 1 and np.abs(P.min(0) - M.min(0)).max() < .035 and np.abs(P.max(0) - M.max(0)).max() < .035, (P.min(0) - M.min(0), P.max(0) - M.max(0)))

# ---------------------------------------------------------------- the Mirror button on a block
sc = opened("test_l18_flatbed.zip")
L, R = ob(sc, "RampL"), ob(sc, "RampR")
sc.ddm.step = "SOLID"
g = groups.of(sc, L)[0]
g.mirror = False
o = click(sc, L)
o.location.x += .2
bpy.context.view_layer.update()
blockedit.follow(sc)
ok("switch off: the other ramp is left alone", not same(mirrored(places(sc, L)), places(sc, R), 1e-3))
nL, nR = len(blocks(sc, L)), len(blocks(sc, R))
bpy.ops.ddm.mirror()
ok("mirroring a block lands on the other ramp, not on the same one", len(blocks(sc, L)) == nL and len(blocks(sc, R)) == nR + 1 and any(same([mirrored(places(sc, L))[0]], [q], 1e-4) for q in places(sc, R)), (len(blocks(sc, L)), len(blocks(sc, R))))
click(sc, L)
bpy.ops.ddm.solid_over()
ok("\"Copy this side over\" makes them alike and keeps them so", g.mirror and same(mirrored(places(sc, L)), places(sc, R)))
g.mirror = False
click(sc, L).location.z += .05
bpy.context.view_layer.update()
g.mirror = True
ok("turning the switch on copies the side being worked on", same(mirrored(places(sc, L)), places(sc, R)))

# ---------------------------------------------------------------- A2: the edit mode
sc = opened("test_l18_flatbed.zip")
L, R = ob(sc, "RampL"), ob(sc, "RampR")
sc.ddm.step = "SOLID"
ob(sc, "RearLegs").hide_select = True                         # something locked by the maker stays locked
view.apply(sc)
was = flags(sc)
bpy.ops.ddm.solid_part(name=L.name)
bpy.ops.ddm.solid_edit()
now = flags(sc)
mine = {o.name for o in blocks(sc, L)}
ok("edit mode: its blocks can be selected and are shown", sc.ddm.solid_edit == L and all(now[n] == (False, False) for n in mine), [now[n] for n in mine])
ok("nothing else can be selected", all(v[0] for n, v in now.items() if n not in mine), [n for n, v in now.items() if n not in mine and not v[0]])
ok("other parts' blocks are out of the way", all(now[o.name][1] for o in blocks(sc, R)))
l = panel.fill(bpy.context, "STEP")
bpy.ops.ddm.solid_part(name=R.name)
ok("another part picked: the edit mode goes over to it", sc.ddm.solid_edit == R and flags(sc)[blocks(sc, R)[0].name] == (False, False) and flags(sc)[blocks(sc, L)[0].name][0])
bpy.ops.ddm.solid_edit(done_=True)
ok("Done puts every flag back", sc.ddm.solid_edit is None and flags(sc) == was, [(n, was.get(n), v) for n, v in flags(sc).items() if was.get(n) != v])
bpy.ops.ddm.solid_edit()
sc.ddm.step = "MOVE"
ok("leaving the step ends it", sc.ddm.solid_edit is None and not any(o.ddm.solid_locked for o in sc.objects))
sc.ddm.step = "SOLID"
bpy.ops.ddm.solid_part(name=L.name)
bpy.ops.ddm.solid_edit()
name = sc.name
path = os.path.join(boot.OUT, "t_collision.blend")
bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
ok("saving keeps the edit mode going on screen", sc.ddm.solid_edit == L and any(o.ddm.solid_locked for o in sc.objects))
bpy.ops.wm.open_mainfile(filepath=path)
sc = bpy.data.scenes[name]
ok("but the saved file holds no locks", sc.ddm.solid_edit is None and not any(o.ddm.solid_locked for o in sc.objects) and [o.name for o in sc.objects if o.hide_select] == [n for n, v in was.items() if v[0]], [o.name for o in sc.objects if o.hide_select][:5])

# undo and redo
sc = opened("test_l18_flatbed.zip")
name = sc.name
L = ob(sc, "RampL")
sc.ddm.step = "SOLID"
lower(sc, L)
start = places(sc, L)
ln = L.name
click(sc, L)
try:
    bpy.ops.ed.undo_push(message="before")
    bpy.ops.ddm.solid_grow(amount=5)
    bpy.ops.ed.undo_push(message="grown")
    grown = places(sc, L)
    bpy.ops.ed.undo()
    sc = bpy.data.scenes[name]
    L = sc.objects[ln]
    ok("undo gives the old block back", same(places(sc, L), start))
    bpy.ops.ed.redo()
    sc = bpy.data.scenes[name]
    L = sc.objects[ln]
    ok("redo the new one", same(places(sc, L), grown) and not same(grown, start))
    moving.rest(sc)
    ok("and the vehicle still goes back to how it was modelled", same(places(sc, L), grown) and abs(angle(sc, L)) < 1e-3, angle(sc, L))
except RuntimeError as e:
    print("  --    undo can't be tried without a window:", str(e)[:200])

# ---------------------------------------------------------------- A5: how the ramp meets the deck
sc = opened("test_l40_lowloader.zip")
L = ob(sc, "RampL")
sc.ddm.step = "SOLID"
sc.ddm.pose_block = False                                    # down all the way, whatever is under them
ok("ramps up: says to lower them", any("Lower" in w and good is None for w, good, _ in blockedit.fit(sc)), blockedit.fit(sc))
lower(sc, L)
f = lambda: next((w, good) for w, good, _ in blockedit.fit(sc) if w.startswith('"%s"' % L.name))
ok("down: they fit", f()[1] is True, f())
o = click(sc, L)


def shift(d):
    M = moving.rest_world(L).to_3x3()
    o.matrix_world = Matrix.Translation(L.matrix_world.to_3x3() @ M.inverted() @ Vector(d)) @ o.matrix_world
    bpy.context.view_layer.update()


W = o.matrix_world.copy()
o.matrix_world = Matrix.Translation((0, 0, .06)) @ W
bpy.context.view_layer.update()
w, good = f()
ok("a block 6 cm high: a step, in plain words", good is False and "cm step up" in w and 4 <= int(w.split(" cm step")[0].split()[-1]) <= 8, w)
o.matrix_world = Matrix.Translation((-.08, 0, 0)) @ W
bpy.context.view_layer.update()
w, good = f()
ok("8 cm away from the deck: a gap or an overlap", good is False and ("gap" in w or "overlap" in w), w)
o.matrix_world = Matrix.Translation((.08, 0, -.05)) @ W          # pushed into the deck, just under its top: no wheel ever feels that
bpy.context.view_layer.update()
w, good = f()
ok("overlap is told, and a deck edge that stands out is a step", "overlap" in w and good is ("step" not in w), w)
o.matrix_world = W
bpy.context.view_layer.update()
ok("put back: they fit again", f()[1] is True, f())
ok("the joint is given for the picture", len(next(p for w, g, p in blockedit.fit(sc) if p)) == 2)

# speed: a block moved with the fit shown
blockedit.follow(sc)
rounds = []
for _ in range(3):                                           # a shared machine: the best of three rounds counts
    times = []
    for i in range(40):
        o.location.x += .001 if i % 2 else -.001
        t = time.perf_counter()
        bpy.context.view_layer.update()
        blockedit.follow(sc)
        blockedit.fit(sc)
        blockedit.fit(sc)                                    # once for the panel, once for the picture
        times.append(time.perf_counter() - t)
    rounds.append((sorted(times)[len(times) // 2] * 1000, max(times) * 1000))
ms = min(rounds)[0]
print("  speed: %s ms per update on the L40 (median of each round)" % ", ".join("%.1f" % r[0] for r in rounds))
ok("under 10 ms per update", ms < 10, rounds)

# ---------------------------------------------------------------- real machines: the loader's lift arm, the excavator's boom
for pack, part in (("packs/test_l15_loader.zip", "Arm"), ("packs/test_t15_excavator.zip", "Boom"), ("packs/test_w14n_excavator.zip", "Boom")):
    path = os.path.join(boot.PROJECT, *pack.split("/"))
    name = os.path.basename(path)[:-4]
    if not os.path.isfile(path):
        print("  --    not here:", pack)
        continue
    got = []
    for posed in (False, True):
        bpy.ops.wm.read_homefile(use_empty=True)
        sc = opened(path)
        p = ob(sc, part)
        sc.ddm.step, sc.ddm.pose_block = "SOLID", False
        bpy.context.view_layer.update()
        if posed:
            p.ddm.pose = 60
            bpy.context.view_layer.update()
        a = angle(sc, p)
        click(sc, p)
        bpy.ops.ddm.solid_wedge(end="TIP", side="TOP", amount=4)
        bpy.ops.ddm.solid_grow(amount=1.5)
        o = bpy.context.object
        o.location.x += .07
        bpy.context.view_layer.update()
        bpy.ops.ddm.solid_split()
        bpy.ops.ddm.solid_join()
        bpy.ops.ddm.solid_new()
        bpy.ops.ddm.solid_copy()
        bpy.ops.ddm.solid_remove()
        bpy.context.view_layer.update()
        held = abs(angle(sc, p) - a)
        got.append((places(sc, p), a, held, exported(sc, part)))
    (rest, _, _, x0), (down, a, held, x1) = got
    ok(name + ": the " + part + " stays moved while its blocks are edited", abs(a) > 5 and held < 1e-3, (a, held))
    ok(name + ": edited moved = edited at rest", same(down, rest) and same(x1, x0), (len(down), len(rest)))

print("\nRESULT:", "all passed" if not bad else "%d failed: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
