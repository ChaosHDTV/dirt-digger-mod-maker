# SPDX-License-Identifier: GPL-3.0-or-later
"""Drives the finished vehicle in a test scene of its own. Your scene isn't touched: only copies move."""
import math
import os
import time

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from . import build, importer, land, live, rig, scenery, sim, templates, track, view

NAME = "Dirt Digger Playtest"
PLACES = {**track.STATIONS, **land.PLACES}
NOTE = "Approximation: the game's own physics differs. Always try the mod in the game too."
current = None
wishes = []                                                  # what the buttons in the side panel ask for


def link(sc, o):
    sc.collection.objects.link(o)
    return o


def seen(o, on):
    """Shows or hides a thing. Only when it changes: Blender works everything out again each time."""
    if o.hide_viewport == on:
        o.hide_viewport = not on


class Stage:
    """The test scene with its copies, and the simulation that moves them."""
    held = 0.0

    def __init__(self, scene, more=(), hooked=False):
        """more: what else stands on the track. A name of a ready vehicle, the path of a mod zip, or another scene."""
        self.home, self.hooked = scene, hooked
        self.say, self.say_t, self.hits = "", 0.0, {}
        self.target, self.wanted = None, {}                  # who gets the dirt; {vehicle: m3 it is being filled to}
        more = [m for m in ([more] if isinstance(more, str) else more or ()) if m != "NONE"]
        home = self.scene_pack(scene)
        crew, why = [home], []                               # [(pack, dirt)] in the order they are hooked up
        last = home[0] if home[0].sheet["kind"] == "trailer" or home[0].sheet.get("tow") else None
        for m in more:
            try:
                q = self.scene_pack(m) if isinstance(m, bpy.types.Scene) else (self.zip(m), 1.9) if m.lower().endswith(".zip") else (self.template(m, None, last), 1.9)
            except (importer.ModError, ValueError, KeyError, ArithmeticError) as e:
                why.append("\"%s\" stays out: %s" % (m.name if isinstance(m, bpy.types.Scene) else os.path.basename(m), str(e).rstrip(".")))
                continue
            crew.append(q)
            if q[0].sheet["kind"] == "trailer" and q[0].sheet.get("tow"):
                last = q[0]
        trail = [q for q in crew if q[0].sheet["kind"] == "trailer"]
        trucks = [q for q in crew if q[0].sheet["kind"] != "trailer"]
        if not trucks:
            t = trail[0][0].sheet.get("hitch") or {}
            trucks = [(self.template("FLATBED", "ball" if t.get("type") == "ball" else "pintle", trail[0][0]), 1.9)]
            self.hooked = True
        self.scene = sc = bpy.data.scenes.new(NAME)
        sc.ddm.playtest = True
        sc.unit_settings.system = "METRIC"
        self.world = sim.World()
        cars = [sim.Car(p, self.world, dirt=d) for p, d in trucks + trail]
        self.sim = sim.Sim(self.world, cars[0], cars[1:])
        self.objects = []
        for c in self.sim.cars():
            c.show = {n: link(sc, build.to_object("Test " + n, sh)) for n, sh in c.pack.shapes.items()}
            c.rest = {n: M.copy() for n, M in c.pack.matrix.items()}
            c.mesh = {w.mesh: w for w in c.wheels if w.mesh}
            c.heap = link(sc, bpy.data.objects.new("Test load", bpy.data.meshes.new("Test load"))) if c.bed else None
            if c.heap:
                heap_mesh(c.heap.data, c.bed)
            c.heap_v = -1
        self.ground()
        self.piles = {}
        why += self.line_up_all()
        tip = lever_map(self.car).get(self.car.bed.lever, {}).get("plus") if self.car.bed and self.car.bed.tipped else None
        self.tell(". ".join(why) if why else "Ready. W drives, B loads dirt" + (", %s tips" % shown(tip) if tip else ""), 10 if why else 6)
        self.draw()

    @property
    def car(self):
        return self.sim.car

    @property
    def trailer(self):
        return self.sim.trailer

    # ---- what stands on the track
    def scene_pack(self, scene):
        """A vehicle that is open in Blender, built exactly as it would be exported."""
        was = bpy.context.window.scene if bpy.context.window else None
        try:
            if was is not None and was is not scene:
                bpy.context.window.scene = scene
            build.draw_rams(scene)
            bpy.context.view_layer.update()
            return build.compile_scene(scene), scene.ddm.dirt
        finally:
            if was is not None and bpy.context.window.scene is not was:
                bpy.context.window.scene = was

    def template(self, kind, tow, like):
        sc = bpy.data.scenes.new("ddm helper")
        was = bpy.context.window.scene if bpy.context.window else None
        try:
            if bpy.context.window:
                bpy.context.window.scene = sc
            templates.make(sc, kind, "Signal orange", "Dark grey", 1, 1 if kind == "FLATBED" else 2, 5.2 if kind == "TRAILER" else 5.0, .9)
            t = next((o for o in sc.objects if o.ddm.role in ("TOW", "HITCH")), None)
            if tow:
                t.ddm.tow = tow
                h = like.places[like.sheet["hitch"]["node"]][1].translation.z
                t.matrix_basis.translation.z = h
            elif like is not None and like.sheet.get("tow") and t.ddm.role == "HITCH":                      # the test trailer fits the vehicle's tow point
                t.ddm.hitch = "ball" if like.sheet["tow"]["type"] == "ball" else "eye"
                t.matrix_basis.translation.z = like.places[like.sheet["tow"]["node"]][1].translation.z
            if t is not None and t.ddm.role == "HITCH":      # a second one can go behind it
                f = next(o for o in sc.objects if o.ddm.role == "FRAME")
                lo = min((o.matrix_world @ Vector(c)).x for o in sc.objects if o.type == "MESH" for c in o.bound_box)
                rig.handle(sc, "TOW", "TOW_Tail", (lo - .25, 0, t.matrix_world.translation.z), f).ddm.tow = "ball" if t.ddm.hitch == "ball" else "eye"
            bpy.context.view_layer.update()
            return build.compile_scene(sc)
        finally:
            if was:
                bpy.context.window.scene = was
            drop_scene(sc)

    def zip(self, path):
        sc = bpy.data.scenes.new("ddm helper")
        was = bpy.context.window.scene if bpy.context.window else None
        try:
            if bpy.context.window:
                bpy.context.window.scene = sc
            importer.open_mod(sc, bpy.path.abspath(path))
            return build.compile_scene(sc)
        finally:
            if was:
                bpy.context.window.scene = was
            drop_scene(sc)

    def ground(self):
        scenery.build(self.scene, link)
        self.jet = link(self.scene, bpy.data.objects.new("Test jet", scenery.model("Site jet", jet)))
        self.jet.hide_viewport = True
        self.trips, self.was_in, self.flows = 0, 0.0, False

    # ---- controls
    def tell(self, t, sec=3.5):
        self.say, self.say_t = t, sec

    def rest_all(self, cars):
        for q in cars:
            q.q, q.v, q.w = Quaternion(), Vector(), Vector()
            q.asleep, q.still = False, 0.0
            for w in q.wheels:
                w.spin = w.xlast = w.bx = w.by = w.delta = w.dirt = 0.0
            q.steer, q.backing, q.gear, q.shift, q.throttle, q.pedal = 0.0, False, 1, 0.0, 0.0, 0.0
            if q.engine:
                q.rpm, q.brake = q.engine["idle"], 1.0

    def line_up_all(self):
        """Everything stands in the yard: the driven one in the middle with its trailers, the rest beside it."""
        s, c = self.sim, self.car
        x, y = PLACES["ONE"][:2]
        hung = s.train()[1:]
        loose = [q for q in s.cars() if q is not c and q not in hung]
        self.rest_all(s.cars())
        for q in s.cars():
            q.puller = None
            q.parked = q.kind == "trailer"
            q.leg_down = q.leg is not None
            q.hand = q is not c
        c.o = Vector((x, y, self.world.bare(x, y)))
        why = []
        if not hasattr(self, "placed") and self.hooked:
            hung, loose = [q for q in loose if not q.engine], [q for q in loose if q.engine]
        self.placed = True
        for t in hung:
            w = s.put(s.train()[-1], t)
            if t.puller is None:
                why.append(("\"%s\" isn't hooked on. " % t.name) + w)
                loose.append(t)
        front = max(p.x for _, p in c.points)
        if not s.hitched:                                    # the first free trailer waits right behind, to back up to
            t = next((q for q in loose if not q.engine), None)
            if t is not None:
                loose.remove(t)
                t.o = Vector((x + min(p.x for _, p in c.points) - max(p.x for _, p in t.points) - 4, y, 0))
        side, off = 1, [0.0, 0.0]                            # lanes left and right, as wide as what stands in them
        wide = lambda q: max(abs(p.y) for _, p in q.points) * 2
        off = [max(wide(q) for q in s.train()) / 2] * 2
        for q in loose:
            i = 0 if side > 0 else 1
            w = wide(q)
            off[i] += 2 + w
            q.o = Vector((x + front - max(p.x for _, p in q.points), y + side * (off[i] - w / 2), 0))
            side = -side
        return why

    def place(self, key):
        """The driven vehicle and its trailers go to another part of the track. Key 1 tidies up the whole yard."""
        x, y, yaw, n, hint = PLACES[key]
        s, c = self.sim, self.car
        if key == "ONE":
            self.line_up_all()
        else:
            T = s.train()
            self.rest_all(T)
            c.q = Quaternion((0, 0, 1), math.radians(yaw))
            c.o = Vector((x, y, self.world.bare(x, y)))
            s.line_up()
            if key == "EIGHT":                               # the very tail stands at the edge
                d = track.EDGE - .3 - max(q.at(p).x for q in T for _, p in q.points)
                for q in T:
                    q.o.x += d
                    q.o.z = max([self.world.bare(*q.at(w.p).xy) for w in q.wheels] or [0])
            if key == "CRUSHER":                             # the very tail stands in front of the ramp
                d = -145 - min(q.at(p).x for q in T for _, p in q.points)
                for q in T:
                    q.o.x += d
        self.held = 1.5                                      # the brakes hold until everything has settled
        self.tell("%s. %s" % (n, hint), 8)

    def drive_next(self):
        P = self.sim.powered()
        if len(P) < 2:
            return self.tell("There is only one vehicle to drive. Add more in step 8")
        self.sim.select(P[(P.index(self.car) + 1) % len(P)])
        self.tell("You drive \"%s\"" % self.car.name)

    def beds(self):
        """Everything that can be loaded: the train front to back, then the rest."""
        T = self.sim.train()
        return [c for c in T + [c for c in self.sim.cars() if c not in T] if c.bed]

    def takes(self):
        """The one the dirt goes into."""
        B = self.beds()
        if self.target not in B:
            self.target = B[0] if B else None
        return self.target

    def next_target(self):
        B = self.beds()
        if not B:
            return self.tell("No load box here. A bed gets one in step 5")
        self.target = B[(B.index(self.takes()) + 1) % len(B)]
        self.tell("B loads \"%s\"" % self.name_of(self.target))

    def name_of(self, c):
        """Its name, with a number if several are called the same."""
        S = [q for q in self.sim.cars() if q.name == c.name]
        return c.name if len(S) < 2 else "%s (%d)" % (c.name, S.index(c) + 1)

    def full(self, c):
        return c.bed.L * c.bed.W * c.bed.H * 1.05

    def fill(self, dt, c=None, rate=1.6):
        """Dirt rains into the chosen bed, and only there."""
        c = c or self.takes()
        if c is None:
            return self.tell("No load box here. A bed gets one in step 5")
        if c.bed.volume >= self.full(c):
            return self.tell("\"%s\" is full and heaped%s" % (self.name_of(c), ". V picks another one" if len(self.beds()) > 1 else ""))
        self.sim.wake(c)
        c.bed.fill(rate * dt, .5 + .33 * math.sin(self.sim.t * 1.7))

    def load(self, i, what):
        """A button: FULL, HALF, EMPTY or THIS for the vehicle with this number."""
        B = self.beds()
        if not 0 <= i < len(B):
            return
        c = self.target = B[i]
        self.wanted.pop(c, None)
        if what == "EMPTY" or what == "HALF" and c.bed.volume > self.full(c) / 2:
            c.bed.h[:] = 0
            c.bed.version += 1
            c.refresh()                                      # the weight goes too
            self.sim.wake(c)
        if what in ("FULL", "HALF"):
            self.wanted[c] = self.full(c) * (.5 if what == "HALF" else 1)

    def pour(self, dt):
        """Goes on filling what a button asked for."""
        for c, v in list(self.wanted.items()):
            if c.bed.volume >= v - .01 or c.bed_angle() > 8:
                del self.wanted[c]
            else:
                self.fill(dt, c, max(1.6, v / 5))

    def silo(self, dt):
        """Whatever stands under the silo with a bed that is down gets filled, up to heaped."""
        x, y, z = land.CHUTE
        self.flows = False
        for c in self.sim.cars():
            if c.bed is None or abs(c.o.x - x) > 25 or abs(c.o.y - y) > 12 or abs(c.kmh) > 4 or c.bed.volume >= self.full(c) or c.bed_angle() > 3:
                continue
            p = (c.matrix() @ c.D[c.bed.part]).inverted() @ Vector((x, y, c.o.z + 2)) - c.bed.o
            if .4 < p.x < c.bed.L - .4 and abs(p.y) < c.bed.W / 2 - .2:
                self.sim.wake(c)
                c.bed.fill(2.4 * dt, max(.12, min(.88, p.x / c.bed.L + .34 * math.sin(self.sim.t * .9))))
                self.flows = True
                self.tell("The silo fills \"%s\": %.1f m³" % (self.name_of(c), c.bed.volume), .6)

    def wind(self, d, dt):
        """Winds the support leg of the trailer that stands free."""
        t = next(iter(self.sim.free()), None)
        most = ((t.sheet.get("hitch") or {}).get("jack_travel_m") or 0) if t else 0
        if not most or t.leg is None:
            return self.tell("No unhooked trailer with a leg that winds (step 5, Support leg)")
        self.sim.wake(t)
        t.wound = max(0.0, min(most, t.wound + d * .08 * dt))
        self.tell("Support leg wound up %.0f of %.0f cm" % (t.wound * 100, most * 100), 1)

    def count(self):
        """Dirt that reached the crusher."""
        d = self.sim.world.delivered
        if d > self.was_in + 1e-6:
            if self.sim.t - getattr(self, "last_in", -99) > 12:
                self.trips += 1
            self.was_in, self.last_in = d, self.sim.t
            self.tell("Delivered %.1f m³" % d, 2)

    def step(self, dt, **keys):
        for c in self.sim.cars():
            c.near = land.land().near(c.o.x, c.o.y)
        self.silo(dt)
        self.held = max(0.0, self.held - dt)
        if self.held and not keys.get("throttle"):
            keys["hand"] = True
        self.say_t -= dt
        if self.say_t <= 0:
            self.say = ""
        self.pour(dt)
        self.sim.step(dt, **keys)
        self.count()
        for c in self.sim.cars():
            if c.say:
                self.tell(c.say, 1.0)

    # ---- picture
    def draw(self):
        for c in self.sim.cars():
            M = c.matrix()
            for n, o in c.show.items():
                L = c.D.get(n, Matrix.Identity(4)) @ c.rest[n]
                w = c.mesh.get(n)
                if w is not None:
                    L = Matrix.Translation(c.D[w.part].to_3x3() @ Vector((0, 0, w.x + w.rock))) @ c.D[w.part] @ Matrix.Translation(c.rest[n].translation) @ Matrix.Rotation(w.delta, 4, "Z") @ Matrix.Rotation(w.angle, 4, "Y") \
                        @ Matrix.Translation(-c.rest[n].translation) @ c.rest[n]
                if c.hub and c.hub[0] == n:
                    _, p, ax, t = c.hub
                    L = c.D.get(n, Matrix.Identity(4)) @ Matrix.Translation(p) @ Matrix.Rotation(c.steer / c.max_steer * t * 2 * math.pi, 4, ax) @ Matrix.Translation(-p) @ c.rest[n]
                o.matrix_basis = M @ L
            for r in c.rams:                                 # tubes and rods point at each other
                A, B = c.D[r.pa] @ r.A, c.D[r.pb] @ r.B
                if (B - A).length < 1e-4 or (r.B - r.A).length < 1e-4:
                    continue
                Q = (r.B - r.A).rotation_difference(B - A).to_matrix().to_4x4()
                for n, p0, p in ((r.tube, r.A, A), (r.rod, r.B, B)):
                    if n in c.show:
                        c.show[n].matrix_basis = M @ Matrix.Translation(p) @ Q @ Matrix.Translation(-p0) @ c.rest[n]
            if c.heap:
                b = c.bed
                c.heap.matrix_basis = M @ c.D[b.part] @ Matrix.Translation(b.o)
                if b.version != c.heap_v:
                    c.heap_v = b.version
                    heap_update(c.heap.data, b)
                seen(c.heap, b.volume >= 1e-3)
        seen(self.jet, self.flows)
        alive = set()
        for p in self.world.piles:
            k = id(p)
            alive.add(k)
            if k not in self.piles:
                o = link(self.scene, bpy.data.objects.new("Test pile", pile_mesh(p)))
                self.piles[k] = [o, -1]
            o, v = self.piles[k]
            if v != p.version:
                self.piles[k][1] = p.version
                co = np.empty((p.N * p.N, 3), "f4")
                c = (np.arange(p.N) + .5) * p.C
                co[:, 0], co[:, 1] = np.repeat(p.x0 + c, p.N), np.tile(p.y0 + c, p.N)
                co[:, 2] = (p.base + p.h - np.where(p.h < .004, .03, 0)).reshape(-1)
                o.data.vertices.foreach_set("co", co.reshape(-1))
                o.data.update()
        for k in [k for k in self.piles if k not in alive]:
            o = self.piles.pop(k)[0]
            bpy.data.objects.remove(o, do_unlink=True)

    def close(self):
        drop_scene(self.scene)


def grid_mesh(name, n, m, col):
    i = np.arange((n - 1) * m).reshape(n - 1, m)[:, :-1].reshape(-1)
    F = np.stack([i, i + m, i + m + 1, i + 1], 1).astype("i4")
    me = bpy.data.meshes.new(name)
    me.vertices.add(n * m)
    me.loops.add(len(F) * 4)
    me.loops.foreach_set("vertex_index", F.reshape(-1))
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(len(F), dtype="i4") * 4)
    me.update(calc_edges=True)
    me.materials.append(build.make_material("DDM loose dirt", (.17, .105, .055), 0, 1))
    return me


def jet(b):
    """Dirt falling out of the silo."""
    x, y, z = land.CHUTE
    g = land.QUARRY[4]
    b.cyl((x, y, g + 1.4), (x, y, g + 5.2), .42, "Wood", 14, r2=.30)


def pile_mesh(p):
    return grid_mesh("Test pile", p.N, p.N, None)


def heap_mesh(me, b):
    """Surface of the load: the grid with a rim that goes down to the floor."""
    q = grid_mesh("Test load", b.nx + 2, b.ny + 2, None)
    n = len(q.vertices)
    me.vertices.add(n)
    me.loops.add(len(q.loops))
    a = np.empty(len(q.loops), "i4")
    q.loops.foreach_get("vertex_index", a)
    me.loops.foreach_set("vertex_index", a)
    me.polygons.add(len(q.polygons))
    me.polygons.foreach_set("loop_start", np.arange(len(q.polygons), dtype="i4") * 4)
    me.update(calc_edges=True)
    me.materials.append(q.materials[0])
    bpy.data.meshes.remove(q)


def heap_update(me, b):
    h = np.pad(b.h, 1, mode="edge")
    xs = np.concatenate([[0], (np.arange(b.nx) + .5) * b.dx, [b.L]])
    ys = np.concatenate([[0], (np.arange(b.ny) + .5) * b.dy, [b.W]]) - b.W / 2
    co = np.empty(((b.nx + 2) * (b.ny + 2), 3), "f4")
    co[:, 0], co[:, 1], co[:, 2] = np.repeat(xs, b.ny + 2), np.tile(ys, b.nx + 2), (h - np.where(h < .01, .05, 0) + .005).reshape(-1)
    me.vertices.foreach_set("co", co.reshape(-1))
    me.update()


def drop_scene(sc):
    """Removes a helper scene and everything only it used."""
    obs = list(sc.objects)
    datas = {o.data for o in obs if o.data is not None}
    bpy.data.batch_remove(obs)
    for d in datas:
        if d.users == 0:
            (bpy.data.meshes if isinstance(d, bpy.types.Mesh) else bpy.data.lights if isinstance(d, bpy.types.Light) else bpy.data.curves).remove(d)
    bpy.data.scenes.remove(sc)


def leftovers():
    """A playtest scene that was saved by accident or survived a crash."""
    for sc in [s for s in bpy.data.scenes if s.ddm.playtest and (current is None or s is not current.scene)]:
        if len(bpy.data.scenes) > 1:
            drop_scene(sc)


# ---------------------------------------------------------------- the window
# ---------------------------------------------------------------- the keys (kit 7: "Default keys" and the sheet's "levers")
GROUP = {n: g for g, ns in (("boom", "boom lift luff"), ("bucket", "bucket tilt crowd telescope extend"), ("tip", "tip bed body dump"), ("aux", "aux aux1"), ("swing", "swing slew rotate"),
                           ("stick", "stick arm hoist winch"), ("aux2", "aux2 outriggers jack")) for n in ns.split()}
TABLE = {"boom": ("I", "K"), "bucket": ("L", "J"), "tip": ("R", "F"), "aux": ("O", "U"), "swing": ("COMMA", "PERIOD"), "stick": ("Y", "H"), "aux2": ("HOME", "END")}      # (plus, minus)
SPARE = (("INSERT", "DEL"), ("NUMPAD_8", "NUMPAD_2"), ("NUMPAD_6", "NUMPAD_4"), ("NUMPAD_9", "NUMPAD_3"), ("NUMPAD_7", "NUMPAD_1"))
EVENT = {c: c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
EVENT.update({n: e for n, e in zip(("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"), ("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"))})
EVENT.update({"Insert": "INSERT", "Delete": "DEL", "Home": "HOME", "End": "END", "Up": "UP_ARROW", "Down": "DOWN_ARROW", "Left": "LEFT_ARROW", "Right": "RIGHT_ARROW", "Comma": "COMMA", "Period": "PERIOD",
              "Slash": "SLASH", "Semicolon": "SEMI_COLON", "Apostrophe": "QUOTE", "LeftBracket": "LEFT_BRACKET", "RightBracket": "RIGHT_BRACKET", "Backslash": "BACK_SLASH", "Hyphen": "MINUS", "Equals": "EQUAL",
              "Add": "NUMPAD_PLUS", "Subtract": "NUMPAD_MINUS", "Multiply": "NUMPAD_ASTERIX", "Divide": "NUMPAD_SLASH", "Decimal": "NUMPAD_PERIOD"})
EVENT.update({"NumPad" + n: "NUMPAD_%d" % i for i, n in enumerate(("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"))})
SHOWN = {"COMMA": ",", "PERIOD": ".", "DEL": "Delete", "INSERT": "Insert", "HOME": "Home", "END": "End", "UP_ARROW": "Up", "DOWN_ARROW": "Down", "LEFT_ARROW": "Left", "RIGHT_ARROW": "Right", "RET": "Enter",
         "BACK_SLASH": "Backslash", "LEFT_BRACKET": "[", "RIGHT_BRACKET": "]", "SEMI_COLON": ";", "QUOTE": "'", "SLASH": "/", "MINUS": "-", "EQUAL": "=", "NUMPAD_PLUS": "Num +", "NUMPAD_MINUS": "Num -",
         "NUMPAD_ASTERIX": "Num *", "NUMPAD_SLASH": "Num /", "NUMPAD_PERIOD": "Num .", "ZERO": "0", "ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4", "FIVE": "5", "SIX": "6", "SEVEN": "7", "EIGHT": "8", "NINE": "9"}


def shown(ev):
    return SHOWN.get(ev) or ("Num " + ev[7:] if ev.startswith("NUMPAD_") else ev)


def lever_names(c):
    """The levers this vehicle has: its cylinders' and its motors' (the ramps have their own key, steering cylinders follow the wheel)."""
    return ({r.lever for r in c.rams} | {j.motor.get("lever", "tip") for j in c.joint.values() if j.motor and j not in c.ramps and not j.rams}) - {"steer"}


def joints_of(c, name):
    return [r.joint for r in c.rams if r.lever == name and name != "steer"] + [j for j in c.joint.values() if j.motor and not j.rams and j not in c.ramps and j.motor.get("lever", "tip") == name]


def lever_map(c):
    """{lever: {plus, minus, mode, label}} with the keys (event names) the game gives it: the table by its name, the sheet's "levers" over it, a clash goes on spare keys."""
    if "_levers" in c.__dict__:
        return c._levers
    S = {str(k).lower(): v for k, v in (c.sheet.get("levers") or {}).items() if isinstance(v, dict)}
    first = c.bed.lever if c.bed is not None and c.bed.tipped else None
    names = sorted(lever_names(c), key=lambda n: (n != first, n))                  # a body that tips always first, then by name
    own = {}
    for n in names:
        k = S.get(n, {}).get("keys")
        if isinstance(k, (list, tuple)) and len(k) == 2 and EVENT.get(k[0]) and EVENT.get(k[1]):
            own[n] = (EVENT[k[0]], EVENT[k[1]])
    claimed = {e for p in own.values() for e in p}
    used, spare, out = set(), [s for s in SPARE if not set(s) & claimed], {}
    for n in names:
        if n in own:
            pair = own[n]
        elif n in GROUP:
            g = GROUP[n]
            if g in used or set(TABLE[g]) & claimed:
                pair = spare.pop(0) if spare else (None, None)
            else:
                used.add(g)
                pair = TABLE[g]
        else:
            pair = (None, None)                              # a lever of its own name has no key without "keys"
        o = S.get(n, {})
        out[n] = dict(plus=pair[0], minus=pair[1], mode="press" if o.get("mode") == "press" else "hold", label=str(o.get("label") or n)[:32])
    c._levers = out
    return out


def own_keys(taken):
    """The playtest's own keys, moved off a key a lever uses: hook, ramps, winding the leg (up, down)."""
    out = {}
    for fn, k in (("H", "H"), ("U", "U"), ("WIND+", "PERIOD"), ("WIND-", "COMMA")):
        if k in taken:
            k = next(p for p in (("RET", "BACK_SLASH") if fn in "HU" else ("RIGHT_BRACKET", "LEFT_BRACKET")) if p not in taken and p not in out.values())
        out[fn] = k
    return out


def keys_of(c):
    m = lever_map(c)
    return m, own_keys({k for d in m.values() for k in (d["plus"], d["minus"]) if k})


def mode_text(c):
    """The drive mode, for the button in the side panel."""
    M = c.drive_modes()
    return "Drive: %s" % c.MODE.get(c.mode, c.mode) + ("" if len(M) > 1 else " (one mode)")


class Pilot:
    """The keyboard of the playtest, without a window: keys held and pressed in, commands to the simulation out."""
    def __init__(self, stage):
        self.st, self.keys, self.car = stage, set(), None
        self.refit()

    def refit(self):
        """The keys of the vehicle that is driven now."""
        c = self.st.car
        if c is self.car:
            return
        self.car, self.runs, self.sig, self.still = c, {}, {}, {}
        self.map, self.own = keys_of(c)
        taken = {k for d in self.map.values() for k in (d["plus"], d["minus"]) if k}
        self.held = HOLD | taken | {self.own["WIND+"], self.own["WIND-"]}
        self.alias = {ev: fn for fn, ev in self.own.items() if fn in ("H", "U") and ev != fn}

    def hold(self):
        self.refit()
        return self.held

    def on(self, *a):
        return any(x in self.keys for x in a)

    def pressed(self, t):
        """A key went down (not a repeat)."""
        self.refit()
        if t in ("PAGE_UP", "PAGE_DOWN"):
            self.st.sim.tip_press(1 if t == "PAGE_UP" else -1)           # the beds that run on one press; the others follow the held key
            return
        for n, d in self.map.items():
            if d["mode"] == "press" and t in (d["plus"], d["minus"]):
                q = 1 if t == d["plus"] else -1
                self.runs[n] = 0 if self.runs.get(n) == q else q
                self.sig.pop(n, None)
                self.still[n] = 0.0

    def drive(self, dt):
        self.refit()
        st, c, on = self.st, self.car, self.on
        lev = {}
        for n, d in self.map.items():
            if d["plus"]:
                q = self.runs.get(n, 0) if d["mode"] == "press" else on(d["plus"]) - on(d["minus"])
                if q:
                    lev[n] = q
        for n in list(self.runs):                            # a lever that ran on one press stops where its stroke ends
            sig = tuple(round(j.th, 6) for j in joints_of(c, n))
            self.still[n] = self.still.get(n, 0.0) + dt if self.sig.get(n) == sig else 0.0
            self.sig[n] = sig
            if not self.runs[n] or self.still[n] > .3:
                del self.runs[n]
        if on("B"):
            st.fill(dt)
        q = on(self.own["WIND+"]) - on(self.own["WIND-"])
        if q:
            st.wind(q, dt)
        st.step(dt, throttle=on("W", "UP_ARROW") - on("S", "DOWN_ARROW"), steer=on("A", "LEFT_ARROW") - on("D", "RIGHT_ARROW"), hand=on("SPACE"), levers=lev, trailer_tip=on("PAGE_UP") - on("PAGE_DOWN"))

    def tap(self, t):
        """The keys that act on the vehicles. True if it was one of them."""
        st = self.st
        s, c = st.sim, st.car
        if t == "H":
            st.tell(s.hitch(), 5)
        elif t == "G":
            st.tell(c.cycle_mode())
        elif t == "X":
            if not any(w.driven for w in c.wheels):
                return st.tell("No driven wheels here, so no differential lock") or True
            c.lock = not c.lock
            st.tell("Differential lock on: every driven wheel turns at one speed. Hard to steer" if c.lock else "Differential lock off")
        elif t == "F7":
            st.tell(c.cycle_lights())
            for q in s.train()[1:]:
                q.lights = 1 if c.lights in (1, 2) else 0        # a trailer's tail lamps follow the machine that tows it
        elif t == "Z":
            B = [q for q in s.train() if q.bed and q.bed.gate]
            if not B:
                return st.tell("No tailgate here that the game opens by itself") or True
            if len(B) == 1:
                B[0].bed.locked = not B[0].bed.locked
                st.tell("Tailgate locked: it stays shut while the bed tips" if B[0].bed.locked else "Tailgate unlocked: it opens as the bed tips")
            else:                                            # truck, both, trailer, neither
                steps = ((1, 0), (1, 1), (0, 1), (0, 0))
                now = (int(B[0].bed.locked), int(all(q.bed.locked for q in B[1:])))
                n = steps[(steps.index(now) + 1) % 4] if now in steps else steps[0]
                B[0].bed.locked = bool(n[0])
                for q in B[1:]:
                    q.bed.locked = bool(n[1])
                st.tell(("Tailgate locked on neither", "Tailgate locked on the truck", "Tailgate locked on the trailer", "Tailgates locked on both")[(1 if n == (1, 0) else 3 if n == (1, 1) else 2 if n == (0, 1) else 0)])
        elif t == "N":
            if not c.modes():
                return st.tell("Steering modes need steered wheels at the front and at the rear") or True
            if abs(c.kmh) > 5:
                return st.tell("Slow down under 5 km/h first, like in the game") or True
            m = ["ALL", "FRONT", "CRAB"]
            c.smode = m[(m.index(c.smode) + 1) % 3]
            st.tell({"ALL": "All wheels steer: the tightest bend", "FRONT": "Only the front steers", "CRAB": "Crab: all wheels turn the same way"}[c.smode])
        elif t == "U":
            R = [q for q in s.train() + s.free()[:1] if q.ramps]
            if not R:
                return st.tell("No ramps here. Build > Ready pieces > Loading ramps") or True
            for q in R:
                s.wake(q)
                down = q.fold()
            st.tell("Ramps go down" if down else "Ramps go up")
        elif t == "V":
            st.next_target()
        elif t.startswith("LOAD "):
            _, what, i = t.split()
            st.load(int(i), what)
        elif t in ("PAGE_UP", "PAGE_DOWN"):
            self.pressed(t)
        else:
            return False
        return True


class DDM_OT_playtest(bpy.types.Operator):
    """Drives a copy of your vehicle on a test track. Esc brings you back"""
    bl_idname = "ddm.playtest"
    bl_label = "Playtest"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.scene.ddm.active and not context.scene.ddm.playtest and current is None

    def invoke(self, context, event):
        global current
        from . import ops
        b = ops.blocked(context.scene)
        if b:
            self.report({"ERROR"}, "Not yet: %s" % b[0])
            return {"CANCELLED"}
        if context.area is None or context.area.type != "VIEW_3D":
            self.report({"ERROR"}, "Start it from the 3D view")
            return {"CANCELLED"}
        s = context.scene.ddm
        live.quiet(True)
        leftovers()
        context.window.cursor_set("WAIT")
        try:
            self.stage = current = Stage(context.scene, crew(context.scene), s.play_hooked)
        except (ValueError, KeyError, ArithmeticError) as e:
            live.quiet(False)
            context.window.cursor_set("DEFAULT")
            self.report({"ERROR"}, "The playtest can't start: %s" % e)
            return {"CANCELLED"}
        context.window.cursor_set("DEFAULT")
        if s.play_look == "NICE" and self.stage.say.startswith("Ready"):
            self.stage.tell(self.stage.say + ". If it stays grey: Blender prepares the picture, the first time takes up to half a minute", 14)
        self.area, self.window = context.area, context.window
        self.region = next(r for r in self.area.regions if r.type == "WINDOW")
        sp = self.area.spaces.active
        r3 = sp.region_3d
        self.was = (r3.view_perspective, r3.view_location.copy(), r3.view_rotation.copy(), r3.view_distance, sp.shading.type, sp.shading.color_type, sp.shading.light, sp.overlay.show_overlays, sp.clip_end, sp.lens, sp.shading.show_cavity, sp.shading.show_shadows, sp.shading.background_type, tuple(sp.shading.background_color), sp.clip_start)
        context.window.scene = self.stage.scene
        r3.view_perspective = "PERSP"
        sp.shading.color_type, sp.shading.light = "MATERIAL", "STUDIO"
        sp.shading.show_shadows, sp.shading.show_cavity = False, True
        self.shade(s.play_look)
        sp.overlay.show_overlays = False
        sp.shading.background_type, sp.shading.background_color = "VIEWPORT", (.22, .33, .45)
        sp.clip_start, sp.clip_end = .1, 4000
        r3.view_rotation = Vector((1.0, .8, -.42)).to_track_quat("-Z", "Y")
        r3.view_distance = 17 + 8 * (len(self.stage.sim.train()) - 1)
        self.pilot = Pilot(self.stage)
        self.keys, self.cam, self.last, self.yaw0 = self.pilot.keys, 0, time.perf_counter(), 0.0
        wishes.clear()
        self.trailer_tip = 0
        self.timer = context.window_manager.event_timer_add(1 / 60, window=context.window)
        self.hud = bpy.types.SpaceView3D.draw_handler_add(hud, (self,), "WINDOW", "POST_PIXEL")
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def shade(self, look):
        """NICE: sun, sky and shadows with Blender's live renderer. FAST: plain colours."""
        sc, sp = self.stage.scene, self.area.spaces.active
        self.looks = look
        if look == "NICE":
            for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
                try:
                    sc.render.engine = e
                    break
                except TypeError:
                    pass
            for k, v in (("use_shadow_jitter_viewport", False), ("taa_samples", 8), ("use_raytracing", False), ("use_fast_gi", False), ("use_taa_reprojection", True), ("shadow_step_count", 2)):
                if hasattr(sc.eevee, k):
                    setattr(sc.eevee, k, v)
            sp.shading.use_scene_lights_render, sp.shading.use_scene_world_render = True, True
        sp.shading.type = "RENDERED" if look == "NICE" else "SOLID"

    def end(self, context):
        global current
        if current is None:
            return {"FINISHED"}
        st, current = self.stage, None
        context.window_manager.event_timer_remove(self.timer)
        bpy.types.SpaceView3D.draw_handler_remove(self.hud, "WINDOW")
        try:
            self.window.scene = st.home
            sp = self.area.spaces.active
            r3 = sp.region_3d
            r3.view_perspective, r3.view_location, r3.view_rotation, r3.view_distance = self.was[:4]
            sp.shading.type, sp.shading.color_type, sp.shading.light, sp.overlay.show_overlays, sp.clip_end, sp.lens, sp.shading.show_cavity, sp.shading.show_shadows, sp.shading.background_type, sp.shading.background_color, sp.clip_start = self.was[4:]
        except (ReferenceError, AttributeError, TypeError):
            pass
        st.close()
        live.quiet(False)
        self.area.tag_redraw() if self.area else None
        return {"FINISHED"}

    def cancel(self, context):
        self.end(context)

    def modal(self, context, event):
        st = self.stage
        if current is not st or stop_wish or context.window.scene is not st.scene:
            return self.end(context)
        t, v = event.type, event.value
        hold = self.pilot.hold()
        if t == "ESC" and v == "PRESS":
            return self.end(context)
        if t == "TIMER":
            while wishes:
                self.tap(wishes.pop(0))
            if self.looks != st.home.ddm.play_look:
                self.shade(st.home.ddm.play_look)
            now = time.perf_counter()
            dt, self.last = min(.05, now - self.last), now
            try:
                self.drive(dt)
            except ArithmeticError:
                st.tell("The simulation lost its footing. Back to the start", 5)
                st.place("ONE")
            st.draw()
            self.look(context)
            self.region.tag_redraw()
            self.tick = getattr(self, "tick", 0) + 1
            if self.tick % 20 == 0:                          # the loads in the side panel
                self.area.tag_redraw()
            return {"RUNNING_MODAL"}
        for r in self.area.regions:                          # the side panel lies on top of the view: its buttons must get the mouse
            if r.type in {"UI", "HEADER", "TOOL_HEADER", "TOOLS"} and r.width > 1 and r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height:
                if t not in hold and t not in TAP:
                    return {"PASS_THROUGH"}
        if t not in hold and t not in TAP:
            from . import panel
            b = panel.books.get(self.region.as_pointer())    # the same for the menu in the view
            if b and view.menu_on() and b.over(event.mouse_x - self.region.x, event.mouse_y - self.region.y):
                return {"PASS_THROUGH"}
        over = self.region.x <= event.mouse_x < self.region.x + self.region.width and self.region.y <= event.mouse_y < self.region.y + self.region.height
        if t in hold:
            (self.keys.add if v == "PRESS" else self.keys.discard if v == "RELEASE" else lambda k: None)(t)
            if v == "PRESS" and not event.is_repeat:
                self.pilot.pressed(t)
            return {"RUNNING_MODAL"}
        if v == "PRESS" and t in TAP:
            if not event.is_repeat:
                self.tap(self.pilot.alias.get(t, t))
            return {"RUNNING_MODAL"}
        if t in {"WINDOW_DEACTIVATE"}:
            self.keys.clear()
        if not over or t in {"MIDDLEMOUSE", "MOUSEMOVE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEROTATE", "INBETWEEN_MOUSEMOVE"}:
            return {"PASS_THROUGH"}
        return {"RUNNING_MODAL"}                             # nothing else reaches Blender, so no key can change the scene

    def tap(self, t):
        st = self.stage
        s, c = st.sim, st.car
        if self.pilot.tap(t):
            return
        if t == "C":
            r3 = self.area.spaces.active.region_3d
            if self.cam == 0:
                self.outside = (r3.view_distance, r3.view_rotation.copy(), self.yaw0)
            self.cam = (self.cam + 1) % 4
            if self.cam == 3:                                # back to where the view was before
                f = c.q @ Vector((1, 0, 0))
                r3.view_distance = self.outside[0]
                r3.view_rotation = Quaternion((0, 0, 1), math.atan2(f.y, f.x) - self.outside[2]) @ self.outside[1]
                r3.view_location = c.at(c.c) + Vector((0, 0, .5))
            st.tell(("Camera follows, turn it with the middle mouse button", "Driver's seat", "At the wheels, from the side", "Camera stands still")[self.cam])
        elif t == "TAB":
            st.drive_next()
            if self.cam == 3:
                self.area.spaces.active.region_3d.view_location = st.car.at(st.car.c)
        elif t in PLACES:
            st.place(t)
        elif t == "BACK_SPACE":
            x, y, yaw = c.o.x, c.o.y, math.atan2((c.q @ Vector((1, 0, 0))).y, (c.q @ Vector((1, 0, 0))).x)
            st.rest_all(s.train())
            c.q = Quaternion((0, 0, 1), yaw)
            c.o = Vector((x, y, st.world.bare(x, y) + .15))
            s.line_up()
            st.tell("Back on its wheels")

    def drive(self, dt):
        self.pilot.drive(dt)

    def look(self, context):
        c, r3 = self.stage.car, self.area.spaces.active.region_3d
        f = c.q @ Vector((1, 0, 0))
        yaw = math.atan2(f.y, f.x)
        if self.cam == 0:
            d = (yaw - self.yaw0 + math.pi) % (2 * math.pi) - math.pi
            self.yaw0 = yaw
            r3.view_rotation = Quaternion((0, 0, 1), d) @ r3.view_rotation
            at = c.at(c.c) + Vector((0, 0, .5))
            view = r3.view_rotation @ Vector((0, 0, 1))
            far, close = r3.view_distance, 0.0               # never inside a tree: slide along the view, closer to the vehicle
            L = land.land()
            while close < far - 9:
                eye = at + view * (far - close)
                if not any((q[0], q[1]) in L.crowns and math.hypot(q[0] - eye.x, q[1] - eye.y) < 13 * q[2] and eye.z < L.height(q[0], q[1]) + 40 * q[2] for q in L.near(eye.x, eye.y, 6)):
                    break
                close += .5
            self.pull = getattr(self, "pull", 0.0)
            self.pull += (close - self.pull) * (.5 if close > self.pull else .05)
            at -= view * self.pull
            eye = at + view * far
            need = max(0.0, self.stage.world.bare(eye.x, eye.y) + 1.2 - eye.z)                              # never under the ground
            self.lift = getattr(self, "lift", 0.0)
            self.lift += (need - self.lift) * (.5 if need > self.lift else .08)
            at.z += self.lift
            r3.view_location = at
        elif self.cam == 1:
            self.yaw0 = yaw
            s = c.sheet.get("seat") or {}
            p = c.at(c.places[s["camera"]].translation if s.get("camera") else c.c + Vector((0, 0, 1.2)))
            q = c.q @ Vector((1, 0, -.10)).to_track_quat("-Z", "Y")
            r3.view_rotation, r3.view_distance = q, .2
            r3.view_location = p + q @ Vector((0, 0, -.2))
        elif self.cam == 2:
            self.yaw0 = yaw
            xs = [w.p.x for w in c.wheels]
            q = Quaternion((0, 0, 1), yaw) @ Vector((.12, -1, -.10)).to_track_quat("-Z", "Y")
            r3.view_rotation, r3.view_distance = q, (max(xs) - min(xs)) * .75 + 4.5
            r3.view_location = c.at(Vector(((max(xs) + min(xs)) / 2, 0, .75)))
        else:
            self.yaw0 = yaw


HOLD = {"W", "A", "S", "D", "UP_ARROW", "DOWN_ARROW", "LEFT_ARROW", "RIGHT_ARROW", "SPACE", "R", "F", "I", "K", "L", "J", "B", "Q", "E", "PERIOD", "COMMA", "PAGE_UP", "PAGE_DOWN", "LEFT_BRACKET", "RIGHT_BRACKET"}
TAP = {"H", "G", "X", "V", "C", "Z", "N", "U", "BACK_SPACE", "TAB", "F7", "RET", "BACK_SLASH"} | set(PLACES)       # a lever's own keys join HOLD while that vehicle is driven (Pilot.hold)
stop_wish = False


class DDM_OT_playtest_stop(bpy.types.Operator):
    """Back to your vehicle"""
    bl_idname = "ddm.playtest_stop"
    bl_label = "End the playtest"

    def execute(self, context):
        global stop_wish
        if current is not None:
            stop_wish = True

            def off():
                global stop_wish
                stop_wish = False
            bpy.app.timers.register(off, first_interval=.5)
            return {"FINISHED"}
        sc = context.scene                                   # a saved or orphaned test scene
        other = next((s for s in bpy.data.scenes if not s.ddm.playtest), None) or bpy.data.scenes.new("Scene")
        context.window.scene = other
        if sc.ddm.playtest:
            drop_scene(sc)
        return {"FINISHED"}


class DDM_OT_play_tap(bpy.types.Operator):
    """Does the same as the key"""
    bl_idname = "ddm.play_tap"
    bl_label = "Go there"
    key: bpy.props.StringProperty()

    def execute(self, context):
        if current is None:
            return {"CANCELLED"}
        wishes.append(self.key)
        return {"FINISHED"}


def hud_text(st, trailer_tip=0):
    """[(line, strong)] for the corner of the view."""
    c, s = st.car, st.sim
    T = s.train()
    if len(T) == 1:
        T = T + s.free()[:1]
    g = "R" if c.gear < 0 else str(c.gear)
    out = [("%.0f km/h" % abs(c.kmh), True)]
    if len(s.powered()) > 1:
        out.append(("You drive \"%s\"" % c.name, False))
    out.append(("Gear %s   %d rpm   %s" % (g, c.rpm, (c.MODE[c.mode] if len(c.drive_modes()) > 1 else "") + ("   Diff lock" if c.lock else "") + {"FRONT": "   Front steering", "CRAB": "   Crab steering"}.get(c.smode, "")), False))
    if c.lamp_kinds() & {"head", "tail", "work"}:
        out.append(("Lights: %s" % c.LIGHTS[c.lights], False))
    for i, q in enumerate(T):
        if q.bed:
            x = "%s %.1f m³, %.1f t" % ("Load" if not i else "Trailer load" if len(T) == 2 else "Trailer %d load" % i, q.bed.volume, q.load / 1000)
            if q is st.takes() and len(st.beds()) > 1:
                x = "> " + x
            if q.bed.tipped:
                x += "   bed %.0f°%s" % (q.bed_angle(), ", tail open" if q.gate_open() else ", tailgate locked" if q.bed.locked else "")
            elif q.bed.gate and q.bed.locked:
                x += "   tailgate locked"
            out.append((x, False))
    R = [r for q in T for r in q.rams if abs(r.load) > .02]
    if R:
        r = max(R, key=lambda r: r.load)
        out.append(("Hydraulics at %.0f %% of their strength" % (100 * max(0, r.load)), False))
    W = [q.M / 1000 for q in s.train()]
    out.append(("Weight %.1f t" % W[0] + "".join(" + trailer %.1f t" % w for w in W[1:]) + (" = %.1f t" % sum(W) if len(W) > 2 else ""), False))
    lift = sum(w.air for w in c.wheels)
    if lift:
        out.append(("%d wheel%s off the ground" % (lift, "" if lift == 1 else "s") + ("" if c.lock or abs(c.kmh) > 10 else ". Stuck? Press X (differential lock)" + (" or G (drive mode, 4L)" if "Low" in c.drive_modes() else "")), False))
    d = s.world.delivered
    if d > 0:
        out.append(("Delivered: %.1f t in %d trip%s" % (d * c.dirt / 1000, st.trips, "" if st.trips == 1 else "s"), False))
    for q in s.train():
        t = q.touching()
        if t:
            out.append(("The %s%s touches the ground" % ("trailer's " if q is not c else "", t), False))
    lean = math.degrees(math.asin(max(-1, min(1, (c.q @ Vector((0, 1, 0))).z))))
    if abs(lean) > 3:
        out.append(("Leans %.0f° to the %s" % (abs(lean), "right" if lean > 0 else "left"), False))
    return out


def key_text(st):
    c, cars = st.car, st.sim.cars()
    lm, own = keys_of(c)
    M = c.drive_modes()
    out = ["W S A D or arrows: drive    Space: hand brake    " + ("G: drive mode (%s)    " % ", ".join(c.MODE[m] for m in M) if len(M) > 1 else "") + "X: diff lock    C: camera" + ("    Tab: next vehicle" if len(st.sim.powered()) > 1 else "")]
    q = []
    for n, d in lm.items():
        if d["plus"]:
            q.append("%s / %s: %s%s" % (shown(d["plus"]), shown(d["minus"]), d["label"], " (a press runs it, the next stops it)" if d["mode"] == "press" else ""))
        else:
            q.append("%s: no key (give it keys in the sheet's levers)" % d["label"])
    if any(x.bed for x in cars):
        q.append("B: load dirt" + (" into \"%s\"    V: load another one" % st.name_of(st.takes()) if len(st.beds()) > 1 else ""))
    if q:
        out.append("    ".join(q))
    w = (["N: steering mode"] if c.modes() else []) + (["Z: tailgate lock" + (" (truck, both, trailer, neither)" if sum(1 for x in st.sim.train() if x.bed and x.bed.gate) > 1 else "")] if any(x.bed and x.bed.gate for x in cars) else []) \
        + (["%s: ramps down / up" % shown(own["U"])] if any(x.ramps for x in cars) else [])
    if c.lamp_kinds() & {"head", "tail", "work"}:
        w.append("F7: lights (" + ("off, head, head and work, work only" if "work" in c.lamp_kinds() else "on / off") + ")")
    if any((x.sheet.get("hitch") or {}).get("jack_travel_m") for x in cars):
        w.append("%s / %s: wind the leg of an unhooked trailer" % (shown(own["WIND-"]), shown(own["WIND+"])))
    if w:
        out.append("    ".join(w))
    tr = [x for x in cars if not x.engine]
    if tr:
        beds = [x.bed for x in tr if x.bed and x.bed.tipped]
        how = ""
        if beds:
            how = "    Page Up / Page Down: " + ("hold to tip the trailer's bed up / down, it stops where you let go" if all(b.control == "hold" for b in beds) else "press to run the trailer's bed up / down, press again to stop" if all(b.control == "press" for b in beds)
                                                else "tip the trailers' beds (hold, or press and press again to stop, as each is set)")
        out.append("%s: hook a trailer on or off" % shown(own["H"]) + how)
    out.append("1 to 9: the stations of the track    Backspace: back on the wheels    Esc: end")
    if any(x.sheet.get("winch") or x.sheet.get("tiedowns") for x in cars):
        out.append("Winch, rope and chains only work in the game")
    if len(cars) > 1:
        out.append("Vehicles pass through each other here, in the game they collide")
    return out


def crew(scene):
    """What the list in step 8 puts on the track, for Stage."""
    s = scene.ddm
    if not len(s.crew):
        return ["TRAILER"] if s.play_ready and s.kind == "wheeled" else []
    out = []
    for m in s.crew:
        if not m.on:
            continue
        q = m.scene if m.source == "SCENE" else bpy.path.abspath(m.value) if m.source == "ZIP" else m.value
        if q:
            out.append(q)
    return out


def springs(st):
    """[[(left or right, 0 hanging .. 1 right up, hard)] for every axle of the train, front to back]: how far each wheel uses its spring."""
    out = []
    for c in st.sim.train():
        for x in sorted({round(w.p.x, 1) for w in c.wheels}, reverse=True):
            q = []
            for w in c.wheels:
                if round(w.p.x, 1) == x:
                    low = min(c.travel, w.static)
                    k = (w.x + low) / max(.01, low + c.travel)
                    if k > .985:
                        st.hits[id(w)] = st.sim.t
                    q.append((1 if w.p.y > .05 else -1 if w.p.y < -.05 else 0, max(0, min(1, k)), st.sim.t - st.hits.get(id(w), -9) < .8, w.air))
            out.append(q)
        out.append([])
    return out[:-1]


def lines_of(t, size, room):
    """The text in lines no wider than the room."""
    out = [""]
    for w in t.split(" "):
        if out[-1] and view.wide(out[-1] + " " + w, size) > room:
            out.append(w)
        else:
            out[-1] = (out[-1] + " " + w).strip()
    return out


def draw_springs(st, right, k, text, left=0, over=0):
    """Little bars at the bottom right: one for every wheel."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    S = springs(st)
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")

    def rect(x, y, w, h, col):
        sh.bind()
        sh.uniform_float("color", col)
        batch_for_shader(sh, "TRIS", {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)]}).draw(sh)
    wide = sum(26 if q else 14 for q in S) * k
    x0, y0, H = right - wide - 24 * k, 30 * k, 46 * k
    narrow = x0 - 56 * k < left
    if narrow:                                               # no room beside the keys: above them
        y0 += over
    rect(x0 - 52 * k, y0 - 12 * k, wide + 66 * k, 2 * H + 46 * k, (.05, .05, .05, .55))
    x = x0
    for q in S:
        for side, v, hard, air in q:
            y = y0 + (H + 8 * k if side > 0 else 0 if side < 0 else H * .5 + 4 * k)
            rect(x, y, 16 * k, H, (.30, .30, .30, .9))
            rect(x, y, 16 * k, H * v, (.95, .18, .12, 1) if hard else (.55, .55, .55, 1) if air else (.95, .70, .15, 1) if v > .85 else (.30, .80, .40, 1))
        x += (26 if q else 14) * k
    gpu.state.blend_set("NONE")
    text(x0 - 44 * k, y0 + H * 1.5, "left", 11)
    text(x0 - 44 * k, y0 + H * .4, "right", 11)
    text(x0 - 44 * k, y0 + 2 * H + 16 * k, "Springs, front to back" if wide > 70 * k else "Springs", 12)
    return narrow


_map = {}


def small_map(st, right, top, k, text):
    """The whole site from above: the roads, the water, where you are and where to go."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    L, size = land.land(), 170 * k
    f = size / land.NX
    x0, y0 = right - size - 14 * k, top - land.NY * f - 14 * k
    view.card(x0 - 8 * k, y0 - 8 * k, size + 16 * k, land.NY * f + 16 * k, view.CARD[:3] + (.62,), 8 * k)
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    if not _map:
        def band(P, w):
            co, F = scenery.ribbon(P, w)
            return batch_for_shader(sh, "TRIS", {"pos": [(a - land.X0, b - land.Y0) for a, b, _ in co.tolist()]}, indices=[(a, b, c) for a, b, c, _ in F.tolist()] + [(a, c, d) for a, _, c, d in F.tolist()])
        ring = lambda x, y, a, b: batch_for_shader(sh, "TRI_FAN", {"pos": [(x - land.X0 + a * math.cos(t / 5), y - land.Y0 + b * math.sin(t / 5)) for t in range(32)]})
        box = lambda a, b, c, d: batch_for_shader(sh, "TRI_FAN", {"pos": [(a - land.X0, c - land.Y0), (b - land.X0, c - land.Y0), (b - land.X0, d - land.Y0), (a - land.X0, d - land.Y0)]})
        q = land.QUARRY
        _map["all"] = [((.34, .31, .27, 1), ring(q[0], q[1], q[2] * .95, q[3] * .95)), ((.45, .41, .35, 1), ring(q[0], q[1], q[2] * .6, q[3] * .6)), ((.16, .30, .42, 1), ring(*land.LAKE[:4])), ((.16, .30, .42, 1), band(L.stream[::8], 3)),
                       ((.40, .36, .30, 1), box(-222, -122, -40, 48))] + [((.40, .36, .30, 1), box(-80, 215, y - 5, y + 5)) for y in (-40, 0, 40)] + [((.40, .36, .30, 1), box(a, b, -47, 60)) for a, b in ((-64, -50), (194, 206))] \
            + [((.40, .36, .30, 1), box(-96, -64, -4, 4))] + [((.62, .56, .46, 1) if n != "forest" else (.45, .32, .20, 1), band(W[::6], 3.5)) for n, W in L.way.items()]
    gpu.state.blend_set("ALPHA")
    with gpu.matrix.push_pop():
        gpu.matrix.translate((x0, y0))
        gpu.matrix.scale((f, f))
        sh.bind()
        for col, b in _map["all"]:
            sh.uniform_float("color", col)
            b.draw(sh)
    for q in st.sim.cars():                                  # everyone, the driven one as an arrow
        a, b = x0 + (q.o.x - land.X0) * f, y0 + (q.o.y - land.Y0) * f
        if q is not st.car:
            view.card(a - 2.5 * k, b - 2.5 * k, 5 * k, 5 * k, (.85, .85, .85, 1), 2 * k)
            continue
        d = (q.q @ Vector((1, 0, 0))).xy.normalized() * 7 * k
        sh.bind()
        sh.uniform_float("color", view.ACCENT)
        batch_for_shader(sh, "TRIS", {"pos": [(a + d.x, b + d.y), (a - d.x * .8 - d.y * .7, b - d.y * .8 + d.x * .7), (a - d.x * .8 + d.y * .7, b - d.y * .8 - d.x * .7)]}).draw(sh)
    gpu.state.blend_set("NONE")
    for n, x, y in (("Yard", -45, -8), ("Quarry", 60, 205), ("Crusher", -212, 8), ("Lookout", 118, 300)):
        text(x0 + (x - land.X0) * f, y0 + (y - land.Y0) * f, n, 9.5)


def hud(op):
    c = bpy.context
    st = op.stage
    if current is not st or c.area != op.area:
        return
    import blf
    k = c.preferences.system.ui_scale
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0, 0, 0, .9)

    def text(x, y, s, size, col=(1, 1, 1)):
        blf.size(0, size * k)
        blf.color(0, *col, 1)
        blf.position(0, x, y, 0)
        blf.draw(0, s)
    x, y = max(70 * k, view.room(c)[0] + 18 * k), c.region.height - 110 * k
    rows, dark = hud_text(st), view.CARD[:3] + (.62,)
    tall = sum(28 if strong else 20 for _, strong in rows) * k
    view.card(x - 14 * k, y - tall + 6 * k, max([view.wide(s, (26 if strong else 14) * k) for s, strong in rows] + [150 * k]) + 28 * k, tall + 32 * k, dark, 9 * k)
    if st.say:
        say = lines_of(st.say, 16 * k, max(200 * k, view.room(c)[1] - x - 60 * k))
        view.card(x - 14 * k, y - tall - 30 * k - (len(say) - 1) * 21 * k, max(view.wide(q, 16 * k) for q in say) + 28 * k, (30 + (len(say) - 1) * 21) * k, dark, 9 * k)
    keys = key_text(st)
    span = max(view.wide(s, 12 * k) for s in keys + [NOTE]) + 28 * k
    view.card(x - 14 * k, 14 * k, span, (18 * len(keys) + 30) * k, dark, 9 * k)
    for s, strong in rows:
        text(x, y, s, 26 if strong else 14)
        y -= (28 if strong else 20) * k
    if st.say:
        for i, q in enumerate(say):
            text(x, y - (20 + 21 * i) * k, q, 16, (1, .80, .25))
    side = next((r for r in c.area.regions if r.type == "UI"), None)
    narrow = draw_springs(st, min(view.room(c)[1], c.region.width - (side.width if side and side.width > 1 else 20)), k, text, x - 14 * k + span, (18 * len(keys) + 30) * k)
    small_map(st, view.room(c)[1] - 8 * k, (172 + (18 * len(keys) + 30 if narrow else 0)) * k + 170 * k * land.NY / land.NX + 24 * k, k, text)
    y = 24 * k
    text(x, y, NOTE, 12, (1, .80, .25))
    for s in reversed(keys):
        y += 18 * k
        text(x, y, s, 12, (.9, .9, .9))
    blf.disable(0, blf.SHADOW)


@bpy.app.handlers.persistent
def loaded(*_):
    """Another file was opened in the middle of a test."""
    global current
    current = None
    live.quiet(False)


classes = (DDM_OT_playtest, DDM_OT_playtest_stop, DDM_OT_play_tap)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.app.handlers.load_pre.append(loaded)


def unregister():
    if loaded in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(loaded)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
