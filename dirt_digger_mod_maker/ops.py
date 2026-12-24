# SPDX-License-Identifier: GPL-3.0-or-later
"""The buttons."""
import json
import math
import os
import re
import subprocess
import sys
import time
import zipfile

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from mathutils import Matrix, Vector

from . import blendopen, blockedit, build, check, engine, groups, importer, kit9, live, moving, rig, rules, solid, templates, view
from .model import GEOMETRY, Vehicle, owner, wheel_centre
from .moving import Posing
from .shapes import attach, world_of

COLOURS = [(n, n, "") for n, _ in rules.PALETTE]


def refresh(scene):
    """Cylinders redrawn and everything checked, at once."""
    bpy.context.view_layer.update()
    live.quiet(True)
    solid.forget()
    try:
        if scene.ddm.mod != "VEHICLE":
            check.run(scene)
            view.apply(scene)
            view.redraw()
            return
        rig.measure_wheels(scene)
        if scene.ddm.auto_drive:
            rig.guess_engine(scene)
        kit9.follow_tracks(scene)
        engine.ensure(scene)
        build.draw_rams(scene)
        bpy.context.view_layer.update()
        check.run(scene)
        view.apply(scene)
    finally:
        live.quiet(False)


def look_at(context, all_=True):
    """Fits the vehicle into the view and shows its colours."""
    for a in context.screen.areas if context.screen else []:
        if a.type == "VIEW_3D":
            sh = a.spaces.active.shading
            if sh.type == "SOLID":
                sh.color_type = "MATERIAL" if context.scene.ddm.mod != "PAINT" else "TEXTURE"
            a.spaces.active.overlay.show_relationship_lines = False         # the dashed lines only hide the model
            r = next((r for r in a.regions if r.type == "WINDOW"), None)
            if r:
                with context.temp_override(area=a, region=r):
                    (bpy.ops.view3d.view_all if all_ else bpy.ops.view3d.view_selected)()


def only(context, obs):
    for o in context.view_layer.objects:
        if o.select_get():
            o.select_set(False)
    for o in obs:
        if o.name in context.view_layer.objects:
            o.hide_set(False)
            o.select_set(True)
            context.view_layer.objects.active = o


def part_of(context):
    """The part that belongs to the active object; for a handle the part or cylinder it stands for."""
    o = context.object
    if o is None:
        return None
    if o.ddm.role == "HINGE":
        return o.ddm.target
    return owner(o)


class Base:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and not context.scene.ddm.playtest


class Vehicled(Base):
    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.scene.ddm.active and not context.scene.ddm.playtest


# ---------------------------------------------------------------- 1 start
class DDM_OT_template(Base, bpy.types.Operator):
    """Builds a finished vehicle in a new scene. Change it as you like"""
    bl_idname = "ddm.template"
    bl_label = "Start with a ready vehicle"
    kind: EnumProperty(name="Vehicle", items=templates.ITEMS)
    paint: EnumProperty(name="Paint", items=COLOURS, default="Petrol")
    second: EnumProperty(name="Bed and rims", items=COLOURS, default="Silver")
    front_axles: IntProperty(name="Front axles", default=1, min=1, max=2)
    rear_axles: IntProperty(name="Rear axles", default=2, min=1, max=3)
    bed_length: FloatProperty(name="Bed length (m)", default=5.2, min=2.5, max=9, precision=1)
    bed_height: FloatProperty(name="Bed height (m)", default=1.0, min=.4, max=2, precision=2)
    tool_for: EnumProperty(name="For", items=[("CTL", "Track loader (quick plate)", "Goes on the ready track loader"), ("EXCAVATOR", "Excavator (two pins)", "Goes on the ready excavator")], default="CTL")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Build it")

    def draw(self, context):
        c = self.layout.column()
        c.use_property_split = True
        c.prop(self, "kind")
        c.prop(self, "paint")
        c.prop(self, "second")
        if self.kind == "BUCKET":
            c.prop(self, "tool_for")
        elif self.kind in ("TIPPER", "FLATBED", "TRAILER", "FLATTRAILER", "FLATSEMI", "TIPSEMI"):
            if self.kind in ("TIPPER", "FLATBED"):
                c.prop(self, "front_axles")
            c.prop(self, "rear_axles", text="Rear axles" if self.kind in ("TIPPER", "FLATBED") else "Axles")
            c.prop(self, "bed_length")
            if self.kind in ("TIPPER", "TRAILER", "TIPSEMI"):
                c.prop(self, "bed_height")
        c.label(text="It comes in a new scene, yours stays as it is.", icon="INFO")

    def execute(self, context):
        sc = bpy.data.scenes.new(templates.NAMES[self.kind])
        sc.unit_settings.system = "METRIC"
        if context.window:
            context.window.scene = sc
        live.quiet(True)
        try:
            templates.make(sc, self.kind, self.paint, self.second, self.front_axles, self.rear_axles, self.bed_length, self.bed_height, self.tool_for)
        finally:
            live.quiet(False)
        refresh(sc)
        look_at(context)
        view.tidy(context)
        self.report({"INFO"}, "Done. It is ready to drive: press Playtest" if sc.ddm.kind in ("wheeled", "trailer") else "Done. Try its hinges and cylinders, then export it")
        return {"FINISHED"}


class DDM_OT_own(Base, bpy.types.Operator):
    """Use the model that is in this scene now"""
    bl_idname = "ddm.own"
    bl_label = "Use my own model"
    kind: EnumProperty(name="This is a", items=[("wheeled", "Truck or tractor", "Has wheels, an engine and a driver"), ("trailer", "Trailer", "Is pulled by another vehicle"),
                                                ("tracked", "Tracked machine", "Excavator, track loader: tracks, an engine and a driver"), ("attachment", "Attachment", "A bucket or other tool that goes on a machine")])

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Start")

    def draw(self, context):
        c = self.layout.column()
        c.prop(self, "kind")
        c.label(text="Front along the red X axis, sizes in metres.", icon="INFO")

    def execute(self, context):
        s = context.scene.ddm
        s.active, s.kind, s.auto_drive = True, self.kind, True
        s.shelf = rules.SHELF_OF[self.kind]
        if not s.source and s.name == "My Truck" and self.kind == "trailer":
            s.name = "My Trailer"
        refresh(context.scene)
        look_at(context)
        view.tidy(context)
        return {"FINISHED"}


class DDM_OT_open(Base, bpy.types.Operator):
    """Opens a finished mod zip in a new scene, ready to change: a vehicle, a paint mod or building blocks"""
    bl_idname = "ddm.open_mod"
    bl_label = "Open a mod zip"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.zip", options={"HIDDEN"})

    def invoke(self, context, event):
        if not self.filepath:
            m = mods_folder(context)
            self.filepath = os.path.join(m, "") if m else ""
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        sc, was = bpy.data.scenes.new(os.path.splitext(os.path.basename(self.filepath))[0] or "Mod"), context.window.scene if context.window else None
        sc.unit_settings.system = "METRIC"
        if context.window:
            context.window.scene = sc
        live.quiet(True)
        try:
            say = importer.open_any(sc, self.filepath)
            if sc.ddm.mod == "PAINT":                        # shown on the vehicle it is made for, if that mod is there too
                from . import livery
                z = livery.find(sc, os.path.dirname(self.filepath))
                try:
                    livery.load(sc, "ZIP" if z else "READY", z or "TIPPER")
                except (importer.ModError, ValueError) as e:
                    say.append(str(e))
                livery.show(sc)
        except importer.ModError as e:
            for o in list(sc.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            if was:
                context.window.scene = was
            bpy.data.scenes.remove(sc)
            self.report({"ERROR"}, "%s." % str(e).rstrip("."))
            return {"CANCELLED"}
        finally:
            live.quiet(False)
        refresh(sc)
        look_at(context)
        view.tidy(context)
        for t in say:
            self.report({"WARNING"}, t)
        sc.ddm.last_file = ""
        from . import picview
        shown = picview.after_open(sc) if picview.has_pictures(sc) else ""
        if shown:
            self.report({"INFO"} if "Showing" in shown else {"WARNING"}, shown)
        self.report({"INFO"}, "Opened %s. Share changed mods only if they are yours or you may" % sc.ddm.name)
        return {"FINISHED"}


class DDM_OT_open_blend(Base, bpy.types.Operator):
    """Opens a .blend of a mod the way it is modelled: parts, hinges, cylinders, wheels and places show up right away"""
    bl_idname = "ddm.open_blend"
    bl_label = "Open a .blend"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.blend", options={"HIDDEN"})
    front: EnumProperty(name="Which way does the front face", items=[("AUTO", "Find it for me", "Looked up from the wheels, the seat and the lamps"), ("-y", "-Y (Blender's front view)", ""), ("+x", "+X", ""), ("+y", "+Y", ""), ("-x", "-X", "")], default="AUTO")

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = os.path.join(os.path.dirname(bpy.data.filepath), "") if bpy.data.filepath else ""
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        live.quiet(True)
        try:
            prep = blendopen.prepare(self.filepath, self.front)
        except importer.ModError as e:
            self.report({"ERROR"}, "%s." % str(e).rstrip("."))
            return {"CANCELLED"}
        finally:
            live.quiet(False)
        sc, was = bpy.data.scenes.new(prep.name or "Mod"), context.window.scene if context.window else None
        sc.unit_settings.system = "METRIC"
        if context.window:
            context.window.scene = sc
        live.quiet(True)
        try:
            say = blendopen.build(sc, prep)
        except importer.ModError as e:
            for o in list(sc.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            if was:
                context.window.scene = was
            bpy.data.scenes.remove(sc)
            self.report({"ERROR"}, "%s." % str(e).rstrip("."))
            return {"CANCELLED"}
        finally:
            live.quiet(False)
        refresh(sc)
        look_at(context)
        view.tidy(context)
        for t in say:
            self.report({"WARNING"}, t)
        sc.ddm.last_file = ""
        self.report({"INFO"}, "Opened %s. Share changed mods only if they are yours or you may" % sc.ddm.name)
        for t in reversed(prep.info):                        # what was found, and last what was guessed
            self.report({"INFO"}, t)
        return {"FINISHED"}


# ---------------------------------------------------------------- 2 parts
class DDM_OT_mark(Vehicled, bpy.types.Operator):
    """Tells the add-on what the selected objects are"""
    bl_idname = "ddm.mark"
    bl_label = "This is the ..."
    role: StringProperty(options={"HIDDEN"})

    @classmethod
    def description(cls, context, p):
        return {"FRAME": "The main body with frame, engine and cab. Select it and press this first", "WHEEL": "Each selected object becomes one wheel. Join twin tyres into one object first",
                "BED": "A bed that tips. It gets a hinge, a dump area and (from the check) a cylinder", "FIXED": "A bed that stands still. It gets a dump area, but no hinge and no cylinder", "GATE": "The flap at the back of the bed. It gets a hinge at its top edge",
                "MOVING": "Anything else that turns on a hinge", "TRACKLINK": "One link, lying flat on the ground: forward is forward, its inner side up. The game lays copies of it round both tracks",
                "TRACKWHEEL": "A sprocket, idler or roller that turns with the moving track. Each selected piece turns round its own middle", "CAB": "The cab. Helps to place the driver", "STEERWHEEL": "Turns when the player steers. Its middle and its column are measured from the model",
                "NONE": "Ordinary detail. It moves with the part it belongs to"}.get(p.role, "")

    def execute(self, context):
        sc, obs = context.scene, [o for o in context.selected_objects if o.type in GEOMETRY]
        if not obs:
            self.report({"WARNING"}, "Select an object first")
            return {"CANCELLED"}
        v = Vehicle(sc)
        if self.role not in rules.marks(sc.ddm.kind):
            self.report({"WARNING"}, "%s has no such part" % {"tracked": "A tracked machine", "attachment": "A tool", "trailer": "A trailer"}.get(sc.ddm.kind, "This machine"))
            return {"CANCELLED"}
        if self.role not in ("FRAME", "WHEEL") and v.frame is None:
            self.report({"WARNING"}, "Mark the frame first")
            return {"CANCELLED"}
        had = len(v.wheels())
        out = rig.mark(sc, obs, self.role, context.active_object)
        if self.role == "WHEEL" and (not had or not any(w.ddm.steer or w.ddm.drive != "NO" for w in Vehicle(sc).wheels() if w not in out)):
            rig.guess_wheels(sc)
        refresh(sc)
        only(context, out)
        self.report({"INFO"}, "\"%s\" is the %s now" % (out[0].name, dict([(a, b) for a, b, _ in _roles()] + [("FIXED", "Fixed bed")])[self.role].lower()) if len(out) == 1 else "%d parts marked" % len(out))
        return {"FINISHED"}


def _roles():
    from .props import ROLES
    return ROLES


class DDM_OT_bed(Vehicled, bpy.types.Operator):
    """Switches the bed between fixed and tipping"""
    bl_idname = "ddm.bed"
    bl_label = "Fixed or tipping bed"
    tips: BoolProperty(options={"HIDDEN"})

    @classmethod
    def description(cls, context, p):
        return "It tips: the bed gets a hinge and a cylinder, its tailgate opens" if p.tips else "It stands still: hinge and cylinder go away, the tailgate stays shut"

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        v = Vehicle(sc)
        o = v.bed()
        if o is None or o is v.frame:
            self.report({"WARNING"}, "Add or mark a bed first")
            return {"CANCELLED"}
        if self.tips != (o.ddm.role == "BED"):
            (rig.tip_bed if self.tips else rig.fix_bed)(sc, o)
        refresh(sc)
        only(context, [o])
        return {"FINISHED"}


class DDM_OT_belongs(Vehicled, bpy.types.Operator):
    """The selected objects become details of the part you clicked last, and move with it"""
    bl_idname = "ddm.belongs"
    bl_label = "Hang on the last clicked part"

    def execute(self, context):
        a = context.active_object
        part = owner(a) if a else None
        if part is None:
            self.report({"WARNING"}, "Click a marked part last, for example the bed")
            return {"CANCELLED"}
        n = 0
        for o in rig.top_of([o for o in context.selected_objects if o.type in GEOMETRY and o is not a], context.scene):
            if o is part or o in set(x for x in _ups(part)):
                continue
            rig.clear(context.scene, o)
            attach(o, part, world_of(o))
            n += 1
        refresh(context.scene)
        self.report({"INFO"}, "%d object%s on \"%s\" now" % (n, " hangs" if n == 1 else "s hang", part.name))
        return {"FINISHED"}


def _ups(o):
    while o is not None:
        yield o
        o = o.parent


class DDM_OT_mirror(Vehicled, bpy.types.Operator):
    """Puts a copy of the selected wheels, handles or collision blocks on the other side of the vehicle. What sits on a ramp or gate goes to its partner on the other side"""
    bl_idname = "ddm.mirror"
    bl_label = "Copy to the other side"

    def execute(self, context):
        out, lost, said = [], [], []
        chosen = [o for o in context.selected_objects if o.ddm.role in ("WHEEL", "LAMP", "RAM_A", "RAM_B", "SHAPE")]
        if any(o.ddm.role != "SHAPE" for o in chosen) or not chosen:
            moving.rest(context.scene)                       # blocks alone can be copied while things are shown moved
        context.view_layer.update()
        for o in [o for o in chosen if o.ddm.role == "SHAPE"]:
            q, c = blockedit.copy_over(context.scene, o)
            if c is None:
                lost.append(o)
            else:
                out.append(c)
                if q:
                    said.append(q)
        for o in [o for o in chosen if o.ddm.role != "SHAPE"]:
            M = world_of(o)
            if abs((M @ Vector(o.ddm.center)).y if o.ddm.role == "WHEEL" else M.translation.y) < .02:
                continue
            fam = [o] if o.ddm.role != "WHEEL" else [o] + [c for c in o.children_recursive if c.ddm.role == "NONE"]
            if o.ddm.role == "RAM_A":
                fam = [o, o.ddm.partner]
            if o.ddm.role == "RAM_B":
                continue
            new = {}
            for q in fam:
                c = q.copy()
                context.scene.collection.objects.link(c)
                c.ddm.gid = 0
                W = world_of(q)
                if o.ddm.role == "WHEEL":
                    W = Matrix.Rotation(math.pi, 4, "Z") @ W
                    ctr = world_of(o) @ Vector(o.ddm.center)
                    W = Matrix.Translation(Vector((ctr.x, -ctr.y, ctr.z)) - Matrix.Rotation(math.pi, 4, "Z") @ ctr) @ W
                else:
                    W = W.copy()
                    W.translation.y *= -1
                up = new.get(q.parent, q.parent)
                if o.ddm.role in ("RAM_A", "LAMP") and up is not None and owner(up) is not None and abs(groups.middle_of(owner(up))) > .1:
                    up = groups.partner(context.scene, owner(up)) or up             # on a ramp: onto the other ramp
                attach(c, up, W)
                new[q] = c
            if o.ddm.role == "RAM_A":
                a, b = new[o], new[o.ddm.partner]
                a.ddm.partner, b.ddm.partner = b, a
            out += list(new.values())
        if lost:
            self.report({"WARNING"}, "No matching part on the other side of \"%s\". Make it first (Hydraulics: Make the other side)" % owner(lost[0].parent).name)
        if not out:
            if not lost:
                self.report({"WARNING"}, "Select a wheel, lamp, cylinder end or collision shape that isn't in the middle")
            return {"CANCELLED"}
        if context.scene.ddm.posing:
            blockedit.after(context.scene)
        else:
            refresh(context.scene)
        only(context, out)
        for t in dict.fromkeys(said):
            self.report({"INFO"}, t)
        return {"FINISHED"}


class DDM_OT_stand(Vehicled, bpy.types.Operator):
    """Puts the wheels on the ground and the vehicle in the middle"""
    bl_idname = "ddm.stand"
    bl_label = "Put it on the ground"
    turn: BoolProperty(name="Also turn it by 90 degrees", default=False)

    def execute(self, context):
        rig.stand(context.scene, self.turn)
        refresh(context.scene)
        look_at(context)
        return {"FINISHED"}


class DDM_OT_size(Vehicled, bpy.types.Operator):
    """Makes the whole model bigger or smaller until it has the length you type"""
    bl_idname = "ddm.size"
    bl_label = "Set the real length"
    length: FloatProperty(name="Length in metres", default=8, min=1, max=25, precision=2)

    def measure(self, sc):
        P = rig.points_of([o for o in sc.objects if o.type in GEOMETRY and not o.hide_render])
        return (P.min(0), P.max(0)) if len(P) else (None, None)

    def invoke(self, context, event):
        lo, hi = self.measure(context.scene)
        if lo is not None:
            self.length = float(max(hi[0] - lo[0], hi[1] - lo[1]))
        return context.window_manager.invoke_props_dialog(self, width=280)

    def execute(self, context):
        sc = context.scene
        lo, hi = self.measure(sc)
        if lo is None:
            return {"CANCELLED"}
        k = self.length / max(1e-6, float(max(hi[0] - lo[0], hi[1] - lo[1])))
        for o in sc.objects:
            if o.parent is None:
                o.matrix_basis = Matrix.Scale(k, 4) @ o.matrix_basis
            d = o.ddm
            if d.role == "WHEEL":
                d.radius, d.width = d.radius * k, d.width * k
            elif d.role == "RAM_A":
                d.tube_r, d.rod_r, d.closed, d.stroke, d.known[0] = d.tube_r * k, d.rod_r * k, d.closed * k, d.stroke * k, 0
        refresh(sc)
        look_at(context)
        return {"FINISHED"}


# ---------------------------------------------------------------- 3 movement
class DDM_OT_ram(Vehicled, bpy.types.Operator):
    """Adds a hydraulic cylinder between this part and the one it hangs on, strong enough for a full load"""
    bl_idname = "ddm.ram"
    bl_label = "Add a cylinder"
    double: BoolProperty(name="One on each side", default=False)

    def execute(self, context):
        sc, p = context.scene, part_of(context)
        v = Vehicle(sc)
        if p is None or v.hinge(p) is None:
            p = next((o for o in v.role("BED", "MOVING") if v.hinge(o)), None)
        if p is None:
            self.report({"WARNING"}, "A cylinder needs a part with a hinge, for example the bed")
            return {"CANCELLED"}
        out = rig.guess_ram(sc, p, self.double)
        for a in out:
            a.ddm.mount = a.ddm.partner.ddm.mount = "PIN"
        refresh(sc)
        only(context, [a.ddm.partner for a in out] + out)
        self.report({"INFO"}, "Move the two round ends where you want them, the cylinder follows")
        return {"FINISHED"}


class DDM_OT_ram_remove(Vehicled, bpy.types.Operator):
    """Takes this cylinder out"""
    bl_idname = "ddm.ram_remove"
    bl_label = "Remove the cylinder"
    name: StringProperty()

    def execute(self, context):
        o = context.scene.objects.get(self.name)
        if o:
            rig.remove_ram(context.scene, o)
            refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_hinge_spot(Vehicled, bpy.types.Operator):
    """Moves this part's hinge"""
    bl_idname = "ddm.hinge_spot"
    bl_label = "Move the hinge"
    to: EnumProperty(items=[("CURSOR", "To the 3D cursor", ""), ("TOPBACK", "Top edge", ""), ("LOWBACK", "Low at the back", ""), ("LOWFRONT", "Low at the front", "")])

    def execute(self, context):
        v, p = Vehicle(context.scene), part_of(context)
        h = v.hinge(p) if p else None
        if h is None:
            return {"CANCELLED"}
        lo, hi = rig.box_of(p)
        y = (lo.y + hi.y) / 2
        at = {"CURSOR": context.scene.cursor.location.copy(), "TOPBACK": Vector(((lo.x + hi.x) / 2, y, hi.z)), "LOWBACK": Vector((lo.x, y, lo.z)), "LOWFRONT": Vector((hi.x, y, lo.z))}[self.to]
        M = world_of(h)
        M.translation = at
        attach(h, h.parent, M)
        refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_hinge_flip(Vehicled, bpy.types.Operator):
    """Lets the part swing the other way"""
    bl_idname = "ddm.hinge_flip"
    bl_label = "Swing the other way"

    def execute(self, context):
        p = part_of(context)
        h = Vehicle(context.scene).hinge(p) if p else None
        if h is None:
            return {"CANCELLED"}
        h.ddm.lo, h.ddm.hi = -h.ddm.hi, -h.ddm.lo
        h.ddm.start = min(max(h.ddm.start, h.ddm.lo), h.ddm.hi)
        refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_show_move(Vehicled, bpy.types.Operator):
    """Moves the part through its whole way and back, then everything stands as before"""
    bl_idname = "ddm.show_move"
    bl_label = "Show the movement"
    bl_options = {"REGISTER"}
    every: BoolProperty(default=False, options={"HIDDEN"})

    def invoke(self, context, event):
        v, p = Vehicle(context.scene), part_of(context)
        ps = [o for o in v.role("BED", "GATE", "MOVING") if v.hinge(o)] if self.every or p is None or v.hinge(p) is None else [p]
        if not ps:
            self.report({"WARNING"}, "Nothing here has a hinge yet")
            return {"CANCELLED"}
        live.quiet(True)
        self.pose, self.parts, self.t0 = Posing(context.scene), [(p, v.hinge(p).ddm.lo, v.hinge(p).ddm.hi) for p in ps], time.time()
        self.scene = context.scene
        self.timer = context.window_manager.event_timer_add(1 / 60, window=context.window)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def finish(self, context):
        context.window_manager.event_timer_remove(self.timer)
        self.pose.back()
        live.quiet(False)
        return {"FINISHED"}

    def cancel(self, context):
        self.finish(context)

    def modal(self, context, event):
        if event.type in ("ESC", "RIGHTMOUSE", "LEFTMOUSE") or context.scene is not self.scene:
            self.finish(context)
            return {"FINISHED"}
        if event.type == "TIMER":
            t = (time.time() - self.t0) / 3.6
            if t >= 1:
                return self.finish(context)
            k = .5 - .5 * math.cos(2 * math.pi * t)
            a = {}
            for p, lo, hi in self.parts:
                far, near = (lo, hi) if abs(lo) > abs(hi) else (hi, lo)
                q = math.sin(2 * math.pi * t)
                a[p] = far * k if abs(near) < .01 else (hi * max(0, q) + lo * max(0, -q))
            self.pose.show(self.pose.settle(a))
            for ar in context.screen.areas:
                if ar.type == "VIEW_3D":
                    ar.tag_redraw()
        return {"RUNNING_MODAL"}


# ---------------------------------------------------------------- 4 wheels, 5 places
class DDM_OT_wheels(Vehicled, bpy.types.Operator):
    """Measures radius and width of every wheel from your model. The front axles steer, the others drive"""
    bl_idname = "ddm.wheels"
    bl_label = "Set up all wheels for me"

    def execute(self, context):
        sc = context.scene
        rig.guess_wheels(sc)
        refresh(sc)
        ws = Vehicle(sc).wheels()
        if ws:
            self.report({"INFO"}, "%d wheels measured, the first is %.2f m high and %.2f m wide" % (len(ws), ws[0].ddm.radius * 2, ws[0].ddm.width))
        return {"FINISHED"}


class DDM_OT_place(Vehicled, bpy.types.Operator):
    """Adds this place to the vehicle. Move it with G like any object"""
    bl_idname = "ddm.place"
    bl_label = "Add a place"
    what: StringProperty(options={"HIDDEN"})
    lamp: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        v = Vehicle(sc)
        f = v.frame
        if f is None:
            self.report({"WARNING"}, "Mark the frame first")
            return {"CANCELLED"}
        before = set(sc.objects)
        if self.what == "SEAT":
            rig.seat_set(sc)
        elif self.what == "COM":
            rig.com_handle(sc)
        elif self.what == "LOAD":
            if v.one("LOAD") is None:
                rig.load_box(sc, v.deck())
        elif self.what in ("TOW", "HITCH", "JACK"):
            if v.one(self.what) is None:
                check.fix(sc, self.what.lower())
        elif self.what == "LAMP":
            lo, hi = rig.box_of(f)
            back = self.lamp in ("tail", "reverse")
            y = (hi.y - lo.y) * .5 * (.78 if self.lamp != "reverse" else .6)
            at = {"head": (hi.x + .02, y, .85), "tail": (lo.x - .03, y, .85), "reverse": (lo.x - .03, y, .85), "work": (hi.x - .4, y, hi.z), "beacon": (hi.x - .8, y, hi.z + .1)}[self.lamp]
            for s, q in ((1, "L"), (-1, "R")):
                h = rig.handle(sc, "LAMP", "LAMP_%s%s" % (self.lamp.capitalize(), q), (at[0], at[1] * s, at[2]), f, Matrix.Rotation(math.pi, 4, "Z") if back else None)
                h.ddm.lamp = self.lamp
        refresh(sc)
        only(context, [o for o in sc.objects if o not in before and o.ddm.role != "RAMMESH"] or v.role(self.what))
        return {"FINISHED"}


# ---------------------------------------------------------------- 6 colours
class DDM_OT_colour(bpy.types.Operator):
    """Paints the selected objects. In edit mode it paints only the selected faces"""
    bl_idname = "ddm.colour"
    bl_label = "Paint"
    bl_options = {"REGISTER", "UNDO"}
    name: StringProperty(options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.mode in ("OBJECT", "EDIT_MESH") and not context.scene.ddm.playtest

    def execute(self, context):
        s = context.scene.ddm
        if self.name:
            m = build.make_material(self.name, rules.COLOUR[self.name])
        else:
            m = build.make_material(s.colour_name.strip() or "My colour", tuple(s.colour))
        n = 0
        if context.mode == "EDIT_MESH":
            import bmesh
            for o in context.objects_in_mode:
                bm = bmesh.from_edit_mesh(o.data)
                fs = [f for f in bm.faces if f.select]
                if not fs:
                    continue
                i = next((k for k, q in enumerate(o.material_slots) if q.material == m), None)
                if i is None:
                    if not o.data.materials:
                        o.data.materials.append(build.make_material("Dark grey", rules.COLOUR["Dark grey"]))
                    o.data.materials.append(m)
                    i = len(o.data.materials) - 1
                for f in fs:
                    f.material_index = i
                    n += 1
                bmesh.update_edit_mesh(o.data)
        else:
            for o in context.selected_objects:
                if o.type in GEOMETRY and o.ddm.role not in ("SHAPE", "RAMMESH"):
                    o.data.materials.clear()
                    o.data.materials.append(m)
                    n += 1
        if not n:
            self.report({"WARNING"}, "Select an object first, or faces in edit mode")
            return {"CANCELLED"}
        live.mark()
        return {"FINISHED"}


def swap(scene, a, b):
    for o in scene.objects:
        for q in o.material_slots:
            if q.material is a:
                q.material = b


class DDM_OT_finish(bpy.types.Operator):
    """Changes what the game makes of this colour, everywhere on the vehicle. The game reads it from the colour's name"""
    bl_idname = "ddm.finish"
    bl_label = "Finish"
    bl_options = {"REGISTER", "UNDO"}
    kind: StringProperty(options={"HIDDEN"})
    wear: StringProperty(options={"HIDDEN"})
    slot: IntProperty(default=-1, options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.object is not None and not context.scene.ddm.playtest

    def execute(self, context):
        o = context.object
        if self.slot >= 0:                                   # only picks the colour
            o.active_material_index = self.slot
            return {"FINISHED"}
        m = o.active_material
        if m is None:
            self.report({"WARNING"}, "Give it a colour first")
            return {"CANCELLED"}
        name, rgb = re.sub(r"\.\d{3}$", "", m.name), build.colour(m)[1]
        new = rules.named(name, self.kind, self.wear)
        if new == name:
            return {"CANCELLED"}
        if self.kind == "MIRROR":
            rgb = rules.COLOUR["Mirror"]
        elif self.kind == "CHROME":
            rgb = rules.COLOUR["Chrome"]
        elif self.kind == "GLASS" and max(rgb) > .2:
            rgb = rules.COLOUR["Cab glass"]
        swap(context.scene, m, build.make_material(new, tuple(rgb)[:3]))
        live.mark()
        return {"FINISHED"}


class DDM_OT_swap_paint(Vehicled, bpy.types.Operator):
    """Changes one colour everywhere on the vehicle, also for opened mods"""
    bl_idname = "ddm.swap_paint"
    bl_label = "Repaint the whole vehicle"

    def mats(self, context):
        DDM_OT_swap_paint._m = [(m.name, m.name, "") for m in sorted({q.material for o in (context or bpy.context).scene.objects for q in o.material_slots if q.material}, key=lambda m: m.name)] or [("-", "-", "")]
        return DDM_OT_swap_paint._m
    old: EnumProperty(name="Change", items=mats)
    new: EnumProperty(name="Into", items=COLOURS + [("OWN", "My own colour", "The colour from the panel")])

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=280)

    def execute(self, context):
        a = bpy.data.materials.get(self.old)
        s = context.scene.ddm
        b = build.make_material(s.colour_name.strip() or "My colour", tuple(s.colour)) if self.new == "OWN" else build.make_material(self.new, rules.COLOUR[self.new])
        swap(context.scene, a, b)
        refresh(context.scene)
        return {"FINISHED"}


# ---------------------------------------------------------------- 9 check and export
class DDM_OT_check(Vehicled, bpy.types.Operator):
    """Looks for everything the game would refuse or handle badly"""
    bl_idname = "ddm.check"
    bl_label = "Check now"

    def execute(self, context):
        refresh(context.scene)
        n = sum(p.level == "STOP" for p in context.scene.ddm.problems)
        self.report({"INFO"}, "Ready for the game" if not n else "%d thing%s still in the way" % (n, "" if n == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_fix(Vehicled, bpy.types.Operator):
    """Repairs this for you. Ctrl Z takes it back"""
    bl_idname = "ddm.fix"
    bl_label = "Fix it"
    what: StringProperty(options={"HIDDEN"})
    target: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        live.quiet(True)
        try:
            t = check.fix(context.scene, self.what, self.target)
        finally:
            live.quiet(False)
        refresh(context.scene)
        self.report({"INFO"}, t)
        return {"FINISHED"}


class DDM_OT_fix_all(Vehicled, bpy.types.Operator):
    """Repairs everything that has a repair button, one after the other"""
    bl_idname = "ddm.fix_all"
    bl_label = "Fix everything that can be fixed"

    def execute(self, context):
        sc, tried = context.scene, set()
        for _ in range(30):
            check.run(sc)
            p = next((p for p in sc.ddm.problems if p.fix and p.level != "TIP" and (p.fix, p.target) not in tried), None)
            if p is None:
                break
            tried.add((p.fix, p.target))
            check.fix(sc, p.fix, p.target)
        refresh(sc)
        n = sum(p.level == "STOP" for p in sc.ddm.problems)
        self.report({"INFO"}, "Everything is fine now" if not n else "%d thing%s you must decide" % (n, " needs" if n == 1 else "s need"))
        return {"FINISHED"}


class DDM_OT_goto(Vehicled, bpy.types.Operator):
    """Selects it and moves the view there"""
    bl_idname = "ddm.goto"
    bl_label = "Show me"
    bl_options = {"REGISTER"}
    target: StringProperty(options={"HIDDEN"})
    zoom: BoolProperty(default=True, options={"HIDDEN"})

    def execute(self, context):
        o = context.scene.objects.get(self.target)
        if o is None:
            return {"CANCELLED"}
        only(context, [o])
        if self.zoom:
            look_at(context, False)
        return {"FINISHED"}


READY = (("TRAILER", "Tipper trailer", True), ("FLATTRAILER", "Flatbed trailer", True), ("TIPPER", "Tipper truck", False), ("FLATBED", "Flatbed truck", False), ("TRACTOR", "Tractor", False))


class DDM_OT_crew_add(Vehicled, bpy.types.Operator):
    """Puts this vehicle on the test track too"""
    bl_idname = "ddm.crew_add"
    bl_options = {"UNDO", "INTERNAL"}
    bl_label = "Add to the playtest"
    source: StringProperty()
    value: StringProperty()

    def execute(self, context):
        if self.source == "SCENE":
            o = bpy.data.scenes.get(self.value)
            if o is None:
                return {"CANCELLED"}
            m = context.scene.ddm.crew.add()
            m.scene, m.name, m.trailer = o, o.ddm.name, o.ddm.kind == "trailer"
        else:
            k, n, t = next(q for q in READY if q[0] == self.value)
            m = context.scene.ddm.crew.add()
            m.name, m.trailer = "Ready: " + n.lower(), t
        m.source, m.value = self.source, self.value
        return {"FINISHED"}


class DDM_OT_crew_zip(Vehicled, bpy.types.Operator):
    """Puts finished mods on the test track too. Pick several with Ctrl"""
    bl_idname = "ddm.crew_zip"
    bl_options = {"UNDO", "INTERNAL"}
    bl_label = "Add to the playtest"
    directory: StringProperty(subtype="DIR_PATH")
    files: CollectionProperty(type=bpy.types.OperatorFileListElement)
    filter_glob: StringProperty(default="*.zip", options={"HIDDEN"})

    def invoke(self, context, event):
        self.directory = os.path.join(mods_folder(context) or documents(), "")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        n = 0
        for f in self.files:
            p = os.path.join(self.directory, f.name)
            if not f.name:
                continue
            try:
                q = importer.read_zip(p)[1][0]
                if q.get("kind") not in ("wheeled", "trailer"):
                    raise importer.ModError("only trucks, tractors and trailers can be driven here")
            except importer.ModError as e:
                self.report({"ERROR"}, "%s: %s" % (f.name, str(e).rstrip(".")))
                continue
            m = context.scene.ddm.crew.add()
            m.source, m.value, m.name, m.trailer = "ZIP", p, str(q.get("name") or f.name), q["kind"] == "trailer"
            n += 1
        return {"FINISHED"} if n else {"CANCELLED"}


class DDM_OT_crew_edit(Vehicled, bpy.types.Operator):
    """Moves it in the list or takes it out. Trailers are hooked on in the order of the list"""
    bl_idname = "ddm.crew_edit"
    bl_options = {"UNDO", "INTERNAL"}
    bl_label = "Change the list"
    index: IntProperty()
    what: StringProperty()

    def execute(self, context):
        c, i = context.scene.ddm.crew, self.index
        if self.what == "ON" and i < 0:
            context.scene.ddm.play_ready = not context.scene.ddm.play_ready
            return {"FINISHED"}
        if not 0 <= i < len(c):
            return {"CANCELLED"}
        if self.what == "UP":
            c.move(i, max(0, i - 1))
        elif self.what == "ON":
            c[i].on = not c[i].on
        else:
            c.remove(i)
        return {"FINISHED"}


def prefs(context):
    a = context.preferences.addons.get(__package__)
    return a.preferences if a else None


def documents():
    if sys.platform == "win32":
        try:                                                 # Windows knows where Documents really is, also when OneDrive moved it
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
            g = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
            out = ctypes.c_wchar_p()
            f = ctypes.windll.shell32.SHGetKnownFolderPath
            f.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            if f(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0:
                return out.value
        except (OSError, AttributeError):
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def templates_line(p):
    """One plain line: is a template folder found."""
    from . import texfolder
    f = texfolder.resolve()
    if p is not None and p.templates and not os.path.isdir(bpy.path.abspath(p.templates)):
        return "That folder is not there. %s" % ("Found instead: %s" % f if f else "No template folder: plain built-in materials are used")
    return "Template folder found: %s" % f if f else "No template folder: plain built-in materials are used"


def mods_folder(context):
    p = prefs(context)
    if p and p.mods and os.path.isdir(bpy.path.abspath(p.mods)):
        return bpy.path.abspath(p.mods)
    d = os.path.join(documents(), "Dirt Digger", "Mods")
    return d if os.path.isdir(d) else ""


def blocked(scene):
    refresh(scene)
    return [p.text for p in scene.ddm.problems if p.level == "STOP"]


class DDM_OT_export(Vehicled, bpy.types.Operator):
    """Writes the finished mod as one zip file"""
    bl_idname = "ddm.export"
    bl_label = "Export the mod zip"
    bl_options = {"REGISTER"}
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.zip", options={"HIDDEN"})
    check_existing: BoolProperty(default=True, options={"HIDDEN"})

    def invoke(self, context, event):
        b = blocked(context.scene)
        if b:
            self.report({"ERROR"}, "Not yet: %s" % b[0])
            return {"CANCELLED"}
        base = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else documents()
        self.filepath = os.path.join(base, context.scene.ddm.mod_id + ".zip")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        b = blocked(context.scene)
        if b:
            self.report({"ERROR"}, "Not yet: %s" % b[0])
            return {"CANCELLED"}
        f = self.filepath if self.filepath.lower().endswith(".zip") else self.filepath + ".zip"
        return write(self, context, f)


def write(op, context, path):
    live.quiet(True)
    try:
        build.export(context.scene, path)
    except (OSError, ValueError) as e:
        op.report({"ERROR"}, "The file wasn't written: %s" % e)
        return {"CANCELLED"}
    finally:
        live.quiet(False)
    context.scene.ddm.last_file = path
    op.report({"INFO"}, "Finished: %s (%.1f MB)" % (path, os.path.getsize(path) / 1e6))
    return {"FINISHED"}


class DDM_OT_install(Vehicled, bpy.types.Operator):
    """Writes the mod into the game's Mods folder"""
    bl_idname = "ddm.install"
    bl_label = "Put it into my game"
    bl_options = {"REGISTER"}

    def others(self, folder, i):
        """Other files in the folder that use the same id."""
        out = []
        for n in os.listdir(folder):
            p = os.path.join(folder, n)
            if n.lower() == (i + ".zip").lower() or os.path.isdir(p) and not os.path.isfile(os.path.join(p, "manifest.json")):
                continue
            try:
                if n.lower().endswith(".zip"):
                    with zipfile.ZipFile(p) as z:
                        if json.loads(z.read("manifest.json")).get("id") == i:
                            out.append(n)
                elif os.path.isfile(os.path.join(p, "manifest.json")):
                    with open(os.path.join(p, "manifest.json"), encoding="utf-8") as fh:
                        if json.load(fh).get("id") == i:
                            out.append(n)
            except (OSError, ValueError, KeyError, zipfile.BadZipFile, AttributeError):
                pass
        return out

    def invoke(self, context, event):
        b, f = blocked(context.scene), mods_folder(context)
        if b:
            self.report({"ERROR"}, "Not yet: %s" % b[0])
            return {"CANCELLED"}
        if not f:
            self.report({"ERROR"}, "I can't find the game's Mods folder. Set it in the add-on's preferences")
            return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(self, width=460, confirm_text="Write it")

    def draw(self, context):
        c, f, i = self.layout.column(), mods_folder(context), context.scene.ddm.mod_id
        c.label(text="The mod goes here:")
        c.label(text=os.path.join(f, i + ".zip"), icon="FILE_FOLDER")
        if os.path.exists(os.path.join(f, i + ".zip")):
            c.label(text="A file with this name is there already and will be replaced.", icon="ERROR")
        for n in self.others(f, i):
            c.label(text="\"%s\" uses the same file id. Take it out, the game wants each id once." % n, icon="ERROR")
        c.label(text="Then start the game again. It reads mods only at the start.", icon="INFO")

    def execute(self, context):
        f = mods_folder(context)
        if not f or blocked(context.scene):
            return {"CANCELLED"}
        return write(self, context, os.path.join(f, context.scene.ddm.mod_id + ".zip"))


class DDM_OT_official(Vehicled, bpy.types.Operator):
    """Runs the checker from the official modding kit over your exported file"""
    bl_idname = "ddm.official"
    bl_label = "Run the official checker"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return super().poll(context) and bool(checker(context))

    def execute(self, context):
        import tempfile
        if blocked(context.scene):
            self.report({"ERROR"}, "Clear the red points first")
            return {"CANCELLED"}
        py = os.path.join(sys.prefix, "bin", "python.exe" if sys.platform == "win32" else "python3")
        with tempfile.TemporaryDirectory(prefix="ddm_") as d:
            f = os.path.join(d, context.scene.ddm.mod_id + ".zip")
            live.quiet(True)
            try:
                build.export(context.scene, f, png=True)
                r = subprocess.run([py if os.path.exists(py) else "python", checker(context), f], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError, ValueError) as e:
                self.report({"ERROR"}, "The checker didn't run: %s" % e)
                return {"CANCELLED"}
            finally:
                live.quiet(False)
        t = (r.stdout + r.stderr).replace(d + os.sep, "").strip()
        context.scene.ddm.official = ("PASS" if r.returncode == 0 else "FAIL") + "\n" + t[-1500:]
        self.report({"INFO"} if r.returncode == 0 else {"ERROR"}, "Official checker: %s" % ("passed" if r.returncode == 0 else t[-300:]))
        return {"FINISHED"}


def checker(context):
    p = prefs(context)
    if p and p.kit:
        k = bpy.path.abspath(p.kit)
        for q in (k, os.path.join(k, "check_pack.py"), os.path.join(k, "tools", "check_pack.py")):
            if os.path.isfile(q) and os.path.basename(q) == "check_pack.py":
                return q
    return ""


class DDM_OT_folder(bpy.types.Operator):
    """Opens the folder with the exported file"""
    bl_idname = "ddm.folder"
    bl_label = "Open the folder"

    def execute(self, context):
        f = context.scene.ddm.last_file
        if f and os.path.isdir(os.path.dirname(f)):
            bpy.ops.wm.path_open(filepath=os.path.dirname(f))
        return {"FINISHED"}


# ---------------------------------------------------------------- pictures, levers, support leg (kit 7)
LAYERS = [("base", "Machine", ""), ("wear", "Wear", ""), ("dirt", "Dirt", ""), ("livery", "Livery", "")]
KINDS = [("color", "Colour", ""), ("roughness", "Roughness", ""), ("metallic", "Metallic", ""), ("normal", "Normal", "")]


class DDM_OT_tex_add(Vehicled, bpy.types.Operator):
    """Puts a PNG or JPEG picture on the machine, or takes another one in its place. The picture is kept inside the .blend and goes into the mod"""
    bl_idname = "ddm.tex_add"
    bl_label = "Add a picture"
    layer: EnumProperty(items=LAYERS, options={"HIDDEN"})
    kind: EnumProperty(items=KINDS, default="color", options={"HIDDEN"})
    index: IntProperty(default=-1, options={"HIDDEN"})
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        s = context.scene.ddm
        try:
            with open(bpy.path.abspath(self.filepath), "rb") as fh:
                data = fh.read(rules.TEX_MAX_BYTES + 1)
        except OSError:
            self.report({"ERROR"}, "That file can't be read")
            return {"CANCELLED"}
        if len(data) > rules.TEX_MAX_BYTES:
            self.report({"ERROR"}, "That picture is over 48 MB, the game takes no bigger one")
            return {"CANCELLED"}
        try:
            n = build.tex_add(context.scene, self.layer, self.kind, self.filepath, data, self.index, s.tex_id, s.tex_name)
        except ValueError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        refresh(context.scene)
        self.report({"INFO"}, "Kept as %s" % n)
        return {"FINISHED"}


class DDM_OT_tex_remove(Vehicled, bpy.types.Operator):
    """Takes this picture, layer or livery off the machine"""
    bl_idname = "ddm.tex_remove"
    bl_label = "Remove"
    layer: StringProperty(options={"HIDDEN"})
    kind: StringProperty(options={"HIDDEN"})
    index: IntProperty(default=-1, options={"HIDDEN"})

    def execute(self, context):
        build.tex_remove(context.scene, self.layer, self.kind, self.index)
        refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_tex_materials(Vehicled, bpy.types.Operator):
    """Chooses which paints get the pictures"""
    bl_idname = "ddm.tex_materials"
    bl_label = "Which paints"
    what: EnumProperty(items=[("ALL", "Every paint", ""), ("SELECTED", "The paints of what I selected", "")], options={"HIDDEN"})

    def execute(self, context):
        b = json.loads(json.dumps(build.tex_block(context.scene)))
        if not b:
            return {"CANCELLED"}
        if self.what == "ALL":
            b.pop("materials", None)
        else:
            names = []
            for o in context.selected_objects:
                for m in (q.material for q in o.material_slots if q.material):
                    if rules.finish(m.name)[0] == "PAINT" and m.name not in names:
                        names.append(m.name)
            if not names:
                self.report({"WARNING"}, "Select an object with paint on it first")
                return {"CANCELLED"}
            b["materials"] = names[:rules.TEX_MAX_MATERIALS]
        build.tex_set_block(context.scene, b)
        refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_lever_add(Vehicled, bpy.types.Operator):
    """Gives a lever keys of its own"""
    bl_idname = "ddm.lever_add"
    bl_label = "+ Lever"
    name: StringProperty(default="aux1", options={"HIDDEN"})

    def execute(self, context):
        s = context.scene.ddm
        if len(s.levers) >= rules.MAX_LEVERS:
            self.report({"WARNING"}, "The game takes %d levers with their own keys" % rules.MAX_LEVERS)
            return {"CANCELLED"}
        d = s.levers.add()
        d.name = self.name
        refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_lever_remove(Vehicled, bpy.types.Operator):
    """Takes this lever's own keys away: it goes back to the table's"""
    bl_idname = "ddm.lever_remove"
    bl_label = "Remove"
    index: IntProperty(options={"HIDDEN"})

    def execute(self, context):
        s = context.scene.ddm
        if 0 <= self.index < len(s.levers):
            s.levers.remove(self.index)
        refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_jack_leg(Vehicled, bpy.types.Operator):
    """Makes the selected model the support leg that slides: the inner tube and foot, drawn as a part of its own. Its zero point goes to the support leg place"""
    bl_idname = "ddm.jack_leg"
    bl_label = "Make the leg a moving part"
    undo: BoolProperty(default=False, options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        v = Vehicle(sc)
        if self.undo:
            for o in v.role("JACKLEG"):
                o.ddm.role = "NONE"
            refresh(sc)
            return {"FINISHED"}
        j = v.one("JACK")
        o = context.active_object
        if v.frame is None or j is None:
            self.report({"WARNING"}, "Place the support leg first (step 6)")
            return {"CANCELLED"}
        if o is None or o.type not in GEOMETRY or o.ddm.role not in ("NONE", "JACKLEG") or not o.select_get():
            self.report({"WARNING"}, "Select the leg's model first: the inner tube and foot")
            return {"CANCELLED"}
        for q in v.role("JACKLEG"):
            if q is not o:
                q.ddm.role = "NONE"
        if o.parent is None:
            attach(o, v.frame, o.matrix_world)
        o.ddm.role = "JACKLEG"
        build.leg_to_jack(sc, o)
        if not o.name.startswith("JackLeg"):
            o.name = "JackLeg"
        refresh(sc)
        only(context, [o])
        self.report({"INFO"}, "\"%s\" slides with the support leg now. Keep the outer tube in the frame" % o.name)
        return {"FINISHED"}


class DDM_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    mods: StringProperty(name="Mods folder", description="Leave it empty to use Documents / Dirt Digger / Mods", subtype="DIR_PATH")
    big: FloatProperty(name="Text size in the view", description="Names and big buttons in the 3D view", default=1.0, min=.7, max=2.0, step=10, precision=1, update=lambda s, c: view.redraw())
    bar: BoolProperty(name="Big buttons in the view", description="The steps, switches and sliders at the bottom of the 3D view", default=True, update=lambda s, c: view.redraw())
    menu: BoolProperty(name="Menu in the view", description="The big side panel right in the 3D view. Off: the menu is in the sidebar (N), tab Dirt Digger", default=True, update=lambda s, c: view.redraw())
    side: EnumProperty(name="Menu side", items=[("LEFT", "Left", ""), ("RIGHT", "Right", "")], default="LEFT", update=lambda s, c: view.redraw())
    wide: FloatProperty(name="Menu width", description="Or pull the edge of the menu", default=300, min=220, max=900, soft_max=700, step=1000, precision=0, update=lambda s, c: view.redraw())
    folded: BoolProperty(default=False)
    kit: StringProperty(name="Modding kit", description="The unpacked official kit, for a second check with its own checker (optional)", subtype="DIR_PATH")
    templates: StringProperty(name="Personal template folder", description="Folder with your own texture templates (optional). Leave it empty to use Documents / Dirt Digger Mod Maker / Templates when that exists", subtype="DIR_PATH")

    def draw(self, context):
        c = self.layout.column()
        c.label(text="Open the sidebar of a 3D view with N and pick the tab \"Dirt Digger\".", icon="INFO")
        c.prop(self, "mods")
        if not self.mods:
            c.label(text="Found: %s" % (mods_folder(context) or "no Mods folder yet. Start the game once or choose it here"))
        c.prop(self, "kit")
        c.prop(self, "templates")
        c.label(text=templates_line(self))
        c.prop(self, "menu")
        c.prop(self, "side")
        c.prop(self, "bar")
        c.prop(self, "big")


class DDM_OT_gear_add(Vehicled, bpy.types.Operator):
    """Adds one more gear at the end, a little higher than the last one"""
    bl_idname = "ddm.gear_add"
    bl_label = "Add a gear"

    def execute(self, context):
        s = context.scene.ddm
        if len(s.gears) >= engine.MAX_GEARS:
            self.report({"WARNING"}, "The gearbox has %d gears at most" % engine.MAX_GEARS)
            return {"CANCELLED"}
        last = s.gears[-1].ratio if len(s.gears) else 1.0
        s.gears.add().ratio = round(max(.05, last * .78), 2)
        s.engine_ver = 1
        live.mark()
        return {"FINISHED"}


class DDM_OT_gear_remove(Vehicled, bpy.types.Operator):
    """Takes the last gear away"""
    bl_idname = "ddm.gear_remove"
    bl_label = "Take the last gear away"

    def execute(self, context):
        s = context.scene.ddm
        if len(s.gears) <= engine.MIN_GEARS:
            self.report({"WARNING"}, "A gearbox needs %d gears at least" % engine.MIN_GEARS)
            return {"CANCELLED"}
        s.gears.remove(len(s.gears) - 1)
        live.mark()
        return {"FINISHED"}


class DDM_OT_engine_reset(Vehicled, bpy.types.Operator):
    """Puts the numbers of the chosen engine preset (or of the opened mod) back"""
    bl_idname = "ddm.engine_reset"
    bl_label = "Use the preset's numbers"
    what: EnumProperty(items=[("GEARS", "Gears", "Gears, reverse and low range"), ("ALL", "All", "Gears, engine speeds, converter and drag")], default="GEARS", options={"HIDDEN"})

    def execute(self, context):
        s = context.scene.ddm
        d = rules.DRIVES.get(s.drive)
        if d:
            (engine.fill if self.what == "ALL" else engine.fill_gears)(s, d)
        elif s.drive == "OWN" and self.what == "ALL":
            try:
                M = json.loads(s.source or "{}").get("machine") or {}
            except ValueError:
                M = {}
            engine.from_sheet(s, M)
        else:
            return {"CANCELLED"}
        live.mark()
        return {"FINISHED"}


classes = [c for c in list(globals().values()) if isinstance(c, type) and (c.__name__.startswith("DDM_OT_") or c.__name__ == "DDM_Preferences")]


class DDM_OT_rest(Vehicled, bpy.types.Operator):
    """Puts every part back to how you modelled it"""
    bl_idname = "ddm.rest"
    bl_label = "Put everything back"

    def execute(self, context):
        moving.rest(context.scene)
        live.mark()
        return {"FINISHED"}


def at_rest(fn):
    """Buttons work on the vehicle as it was modelled, not on one that is shown tipped."""
    def run(self, context, *a):
        moving.rest(context.scene)
        return fn(self, context, *a)
    run.at_rest = True
    return run


classes.append(DDM_OT_rest)
for _c in classes:
    if issubclass(_c, Base) and not _c.__name__.startswith(("DDM_OT_goto", "DDM_OT_crew", "DDM_OT_colour", "DDM_OT_rest", "DDM_OT_mirror")):
        if "invoke" in _c.__dict__ and not hasattr(_c.invoke, "at_rest"):
            _c.invoke = (lambda g: lambda self, context, event: g(self, context, event))(at_rest(_c.invoke))
        if "execute" in _c.__dict__ and not hasattr(_c.execute, "at_rest"):
            _c.execute = (lambda g: lambda self, context: g(self, context))(at_rest(_c.execute))


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
