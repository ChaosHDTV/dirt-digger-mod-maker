# SPDX-License-Identifier: GPL-3.0-or-later
"""Paint and bake in the panel: material kinds, the steps (run one after the other in background Blender processes), the result and putting the pictures into the mod.

The work itself is texturing.py; this file is the buttons, the runner that polls the background process (never blocks Blender) and the panel part.
"""
import json
import os
import sys
import time

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import build, texpreview, texturing, view

STEP_NAMES = {"prepare": "Prepare", "unwrap": "Unwrap", "bake": "Bake", "layers": "Layers", "check": "Check", "pack": "Pack into the mod", "preview": "Preview"}
STEP_HELP = {"prepare": "your template's own preparation (nothing to do when you have none)", "unwrap": "gives every part a plain UV map", "bake": "paints the shading into the pictures",
             "layers": "makes the game's picture layers: machine, liveries, wear, dirt", "check": "looks for stretched or flipped surfaces and makes a preview", "pack": "puts the pictures into this vehicle"}
STATE_ICON = {"done": "CHECKMARK", "stale": "ERROR", "failed": "CANCEL", "todo": "NONE"}
STATE_WORD = {"done": "done", "stale": "out of date", "failed": "failed", "todo": "not yet"}
VERDICT = {"ok": ("Looks good", "CHECKMARK"), "warnings": ("Works, with warnings", "ERROR"), "fail": ("Problems found", "CANCEL")}


# ---------------------------------------------------------------- settings and cached status
def settings(scene):
    """The engine's settings dict from the scene's switches."""
    s = scene.ddm
    d = {"size": int(s.bake_size), "samples": s.bake_samples, "wear": s.bake_wear, "dirt": s.bake_dirt, "livery": s.bake_livery, "inside_clean": s.bake_inside_clean,
         "use_template": s.bake_use_template, "parts": None}
    if len(s.bake_tpl):                                           # the global amount of each type of wear and dirt (the built-in ones or the template's; 1.0 = as made, the same as none)
        d["tpl_sliders"] = {it.name: round(float(it.value), 3) for it in s.bake_tpl if round(float(it.value), 3) != 1.0}
    if s.bake_only_selected:
        vl = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
        sel = {o.name for o in scene.objects if o.name in vl.objects and o.select_get(view_layer=vl)}
        names = [o.name for o in texturing.part_objects(scene, {}) if o.name in sel]
        d["parts"] = names or None
    return d


_cache = {"key": None, "time": 0.0, "value": None}


def invalidate():
    _cache["key"] = None


def touch(self=None, context=None):
    invalidate()
    view.redraw()


def info(scene, fresh=False):
    """The engine's status for the panel, kept for a moment because the panel is drawn all the time."""
    st = settings(scene)
    key = (scene.name, json.dumps(st, sort_keys=True))
    now = time.time()
    if not fresh and key == _cache["key"] and now - _cache["time"] < 1.5:
        return _cache["value"]
    try:
        v = texturing.status(scene, settings=st)
        v["report"] = read_report(v.get("work", ""))
        v["error"] = ""
    except Exception as e:                                       # the panel must never break because of this
        v = {"template": None, "needs_confirm": False, "notes": [], "steps": {}, "work": "", "verdict": None, "problems": [], "warnings": [], "report": {}, "error": str(e)[:120]}
    _cache.update(key=key, time=now, value=v)
    return v


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def read_report(work):
    if not work:
        return {}
    out = {"check": read_json(os.path.join(work, "check_report.json")), "uv": read_json(os.path.join(work, "uv_report.json"))}
    return out


def kind_table(scene):
    """The kinds the add-on offers now: the built-in ones, plus the template's when it is used."""
    if scene.ddm.bake_use_template:
        return texturing.kind_table(scene)
    return {k["id"]: k for k in texturing.BUILTIN}


def parts_materials(scene):
    """Every material used by the vehicle's parts, once, sorted by name."""
    seen = {}
    for o in texturing.part_objects(scene, {}):
        for sl in o.material_slots:
            m = texturing.real(sl.material)
            if m is not None:
                seen.setdefault(m.name, m)
    return [seen[n] for n in sorted(seen)]


def material_for(kind, scene):
    """The material named like the kind (made when it is not there yet)."""
    m = bpy.data.materials.get(kind)
    if m is None or m.get("ddm_kind") != kind:
        m = bpy.data.materials.new(kind)
    texturing.set_kind(m, kind, folder=template_folder(scene))
    return m


def template_folder(scene):
    if not scene.ddm.bake_use_template:
        return None
    from . import texfolder
    return texfolder.resolve()


# ---------------------------------------------------------------- the runner
class Run:
    def __init__(self, scene, st, queue):
        self.scene_name, self.settings, self.queue, self.total = scene.name, st, list(queue), len(queue)
        self.handle, self.step, self.lines, self.progress = None, "", [], 0.0
        self.after = ""                                           # "preview": switch the template preview on when this run is done
        self.state, self.message, self.started, self.beat = "running", "", time.time(), time.time()


RUN = None                                                       # the run in progress or the last one
LAST = {"scene": "", "good": True, "lines": []}                  # what the last pack or run said


def running():
    return RUN is not None and RUN.state == "running"


def say(scene, good, lines):
    LAST.update(scene=scene.name if hasattr(scene, "name") else str(scene), good=good, lines=list(lines))


def _after_run(r, state, lines):
    """A run made for the preview: show it when it worked; when it did not, the built-in recipe shows."""
    sc = bpy.data.scenes.get(r.scene_name)
    if sc is None or texpreview.is_on(sc):
        return lines
    try:
        if state == "done":
            texpreview.on(sc, "template", texturing.work_dir(sc, r.settings))
            if texpreview.mode(sc) != "template":
                lines = list(lines) + ["The template's preview could not be read, so the built-in recipe is shown."]
        elif state == "failed":
            texpreview.on(sc, "generic")
            lines = list(lines) + ["Your template's preview did not work, so the built-in recipe is shown."]
    except Exception as e:                                       # the panel must not break because of this
        lines = list(lines) + ["The preview could not be switched on: %s" % str(e)[:100]]
    return lines


def finish(state, lines=()):
    r = RUN
    r.state = state
    r.handle = None
    if r.after == "preview":
        lines = _after_run(r, state, list(lines))
    r.message = lines[0] if lines else ""
    say(r.scene_name, state == "done", lines)
    invalidate()
    view.redraw()


def begin(scene, queue, st, after=""):
    """Starts a run of these steps (names of texturing.ALL_STEPS, or "preview"). The caller has checked the plan and the confirmation."""
    global RUN
    if running():
        raise ValueError("Something is running already: wait for it, or cancel it")
    if not queue:
        raise ValueError("Nothing to do: every step is up to date")
    RUN = Run(scene, st, queue)
    RUN.after = after
    LAST.update(scene=scene.name, good=True, lines=[])
    invalidate()
    return RUN


def tick():
    """One look at the background process; starts the next step when the one before is done. Returns True while the run goes on."""
    r = RUN
    if r is None or r.state != "running":
        return False
    r.beat = time.time()
    scene = bpy.data.scenes.get(r.scene_name)
    if scene is None:
        finish("failed", ["The vehicle's scene is gone, so the run was stopped."])
        return False
    try:
        if r.handle is None:
            r.step = r.queue[0]
            r.lines, r.progress = [], 0.0
            if r.step == "pack":
                good, msgs = texturing.pack(scene, settings=r.settings)
                r.queue.pop(0)
                if not good:
                    finish("failed", msgs)
                    return False
                msgs = list(msgs) + [m for m in [after_pack(scene)] if m]
                say(r.scene_name, True, msgs)
                if not r.queue:
                    finish("done", msgs)
                    return False
            else:
                r.handle = texturing.start(scene, r.step, r.settings)
        if r.handle is not None:
            state, lines, pr = texturing.poll(r.handle)
            r.lines, r.progress = lines, pr
            if state == "failed":
                finish("failed", ["%s did not finish." % STEP_NAMES[r.step]] + lines[-4:])
                return False
            if state == "done":
                r.queue.pop(0)
                r.handle = None
                if not r.queue:
                    finish("done", ["All steps are done." if r.total > 1 else "%s is done." % STEP_NAMES[r.step]])
                    return False
                return tick()
    except PermissionError as e:
        finish("failed", [str(e)])
        return False
    except (ValueError, OSError) as e:
        finish("failed", [str(e)])
        return False
    invalidate()
    return True


def cancel():
    """Stops the process; the step stays as it was before."""
    r = RUN
    if r is None or r.state != "running":
        return
    h = r.handle
    if h is not None and h.proc is not None:
        h.cancel()
        try:
            h.proc.wait(5)
        except Exception:
            pass
        try:
            texturing.poll(h)                                    # records the stop and removes what was half written
            texturing.record(h.work, h.step, "todo", h.stamp)
        except Exception:
            pass
    finish("cancelled", ["Stopped. %s was not finished." % (STEP_NAMES.get(r.step, "The step"))])


def after_pack(scene):
    s = scene.ddm
    if build.tex_block(scene).get("mapping") == "box":
        s.tex_mapping = "uv"
    invalidate()
    from . import picview
    return picview.after_pack(scene)


def plan(scene, step):
    """(queue, settings, problem text, template steps that need the user's yes). step is a step name or "ALL"."""
    st = settings(scene)
    if not texturing.part_objects(scene, st):
        return [], st, "There are no parts with surfaces to paint. Make the parts first (step 2).", []
    v = info(scene, True)
    steps = v["steps"]
    if not steps:
        return [], st, "The steps could not be read: %s" % (v.get("error") or "unknown reason"), []
    if step == "ALL":
        first = next((i for i, k in enumerate(texturing.ALL_STEPS) if steps[k]["state"] != "done"), None)
        queue = list(texturing.ALL_STEPS[first:]) if first is not None else []
    else:
        i = texturing.ALL_STEPS.index(step)
        late = next((k for k in texturing.ALL_STEPS[:i] if steps[k]["state"] != "done"), None)
        if late:
            return [], st, "Run %s first." % STEP_NAMES[late], []
        queue = [step]
    asks = [STEP_NAMES[k] for k in queue if k != "pack" and steps[k]["source"] == "template"] if texturing.needs_confirm(st) else []
    return queue, st, "", asks


def watch():
    """Lets Blender call tick() twice a second: the modal operator (Esc stops the run), or a plain timer when there is no window."""
    try:
        if not bpy.app.background and bpy.ops.ddm.bake_watch.poll():
            if bpy.ops.ddm.bake_watch("INVOKE_DEFAULT") == {"RUNNING_MODAL"}:
                return
    except RuntimeError:
        pass
    if not bpy.app.background:
        bpy.app.timers.register(_timer, first_interval=.5)


def _timer():
    return .5 if tick() else None


# ---------------------------------------------------------------- operators
class Base:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.active and not context.scene.ddm.playtest


class Quiet(Base):
    bl_options = {"INTERNAL"}


def wrap_lines(layout, text, width=60):
    line = ""
    for w in text.split():
        if len(line) + len(w) + 1 > width:
            layout.label(text=line)
            line = w
        else:
            line = (line + " " + w).strip()
    if line:
        layout.label(text=line)


_asked = {"folder": "", "asks": []}                              # what the confirmation popup was shown for


class DDM_OT_bake_run(Quiet, bpy.types.Operator):
    """Runs a step of Paint and bake in a background Blender, or all the steps that are missing or out of date. Blender keeps working meanwhile"""
    bl_idname = "ddm.bake_run"
    bl_label = "Run"
    step: StringProperty(default="ALL", options={"HIDDEN"})
    confirmed: BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return super().poll(context) and not running()

    def invoke(self, context, event):
        sc = context.scene
        queue, st, problem, asks = plan(sc, self.step)
        if problem or not queue:
            problem = problem or "Nothing to do: every step is up to date"
            self.report({"ERROR" if not queue and "Nothing" not in problem else "INFO"}, problem)
            say(sc, "Nothing" in problem, [problem + ("." if not problem.endswith(".") else "")])
            return {"CANCELLED"}
        if asks:
            _asked.update(folder=(info(sc).get("template") or {}).get("path", ""), asks=asks)
            return context.window_manager.invoke_props_dialog(self, width=440, title="Run your template?", confirm_text="Confirm")
        return self.execute(context)

    def draw(self, context):
        wrap_lines(self.layout.column(), "Your template folder %s will run its own scripts (%s) on your computer. Only continue if this folder is yours." % (_asked["folder"], ", ".join(_asked["asks"])), 58)

    def execute(self, context):
        sc = context.scene
        queue, st, problem, asks = plan(sc, self.step)
        if problem:
            self.report({"ERROR"}, problem)
            say(sc, False, [problem])
            return {"CANCELLED"}
        if asks:
            if not (self.confirmed or _asked["asks"]):
                self.report({"ERROR"}, "Your template needs your yes first")
                return {"CANCELLED"}
            texturing.confirm(st)
        _asked.update(folder="", asks=[])
        try:
            begin(sc, queue, st)
        except ValueError as e:
            self.report({"ERROR"}, str(e))
            say(sc, False, [str(e)])
            return {"CANCELLED"}
        watch()
        return {"FINISHED"}


class DDM_OT_bake_watch(Quiet, bpy.types.Operator):
    """Looks at the background work twice a second. Esc stops it"""
    bl_idname = "ddm.bake_watch"
    bl_label = "Watch the bake"
    _timer = None

    @classmethod
    def poll(cls, context):
        return running() and context.window is not None

    def invoke(self, context, event):
        wm = context.window_manager
        self._timer = wm.event_timer_add(.5, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC" and event.value == "PRESS" and running():
            cancel()
            return self.end(context, {"CANCELLED"})
        if event.type == "TIMER":
            if not tick():
                return self.end(context, {"FINISHED"})
            view.redraw()
        return {"PASS_THROUGH"}

    def end(self, context, r):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        view.redraw()
        return r


class DDM_OT_bake_cancel(Quiet, bpy.types.Operator):
    """Stops the work that is running"""
    bl_idname = "ddm.bake_cancel"
    bl_label = "Cancel"

    @classmethod
    def poll(cls, context):
        return running()

    def execute(self, context):
        cancel()
        return {"FINISHED"}


class DDM_OT_bake_kind(Base, bpy.types.Operator):
    """Gives a material a kind (steel, rubber, glass ...). The bake and the look in Blender follow"""
    bl_idname = "ddm.bake_kind"
    bl_label = "Set the kind"
    material: StringProperty(options={"HIDDEN"})
    kind: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        if self.kind not in kind_table(sc):
            self.report({"ERROR"}, "There is no material kind \"%s\"" % self.kind)
            return {"CANCELLED"}
        if not self.material:                                    # the pick for "the selected parts"
            sc.ddm.bake_kind = self.kind
        else:
            m = bpy.data.materials.get(self.material)
            if m is None:
                return {"CANCELLED"}
            texturing.set_kind(m, self.kind, folder=template_folder(sc))
        texpreview.refresh(sc)
        touch()
        return {"FINISHED"}


class DDM_OT_bake_kind_pick(Quiet, bpy.types.Operator):
    """Pick the kind of this material"""
    bl_idname = "ddm.bake_kind_pick"
    bl_label = "Pick the kind"
    material: StringProperty(options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return super().poll(context)

    def invoke(self, context, event):
        tbl = kind_table(context.scene)
        groups = {}
        for k in tbl.values():
            groups.setdefault(k["group"], []).append(k)
        mat = self.material

        def draw(menu, ctx):
            for g, ks in groups.items():
                menu.layout.label(text=g)
                for k in ks:
                    q = menu.layout.operator("ddm.bake_kind", text=k["label"])
                    q.material, q.kind = mat, k["id"]
        context.window_manager.popup_menu(draw, title="What is this material?")
        return {"FINISHED"}


class DDM_OT_bake_kind_selected(Base, bpy.types.Operator):
    """Gives the picked kind to every material of the selected parts"""
    bl_idname = "ddm.bake_kind_selected"
    bl_label = "Give it to the selected parts"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.mode == "OBJECT" and any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        sc = context.scene
        kind = sc.ddm.bake_kind
        if kind not in kind_table(sc):
            self.report({"ERROR"}, "Pick a kind first")
            return {"CANCELLED"}
        n = 0
        for o in context.selected_objects:
            if o.type != "MESH":
                continue
            if not any(sl.material for sl in o.material_slots):
                o.data.materials.append(material_for(kind, sc))
                n += 1
                continue
            for sl in o.material_slots:
                if sl.material is not None:
                    texturing.set_kind(texturing.real(sl.material), kind, folder=template_folder(sc))
                    n += 1
        texpreview.refresh(sc)
        touch()
        self.report({"INFO"}, "%d material%s now %s" % (n, "" if n == 1 else "s", kind_table(sc)[kind]["label"]))
        return {"FINISHED"}


class DDM_OT_bake_faces(Base, bpy.types.Operator):
    """Edit Mode: the selected faces get a material of the picked kind (a new slot when needed), the other faces keep theirs"""
    bl_idname = "ddm.bake_faces"
    bl_label = "Give these faces another kind"
    kind: StringProperty(default="", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.mode == "EDIT_MESH" and context.edit_object is not None

    def execute(self, context):
        import bmesh
        sc = context.scene
        kind = self.kind or sc.ddm.bake_kind
        if kind not in kind_table(sc):
            self.report({"ERROR"}, "Pick a kind first")
            return {"CANCELLED"}
        me = context.edit_object.data
        bm = bmesh.from_edit_mesh(me)
        faces = [f for f in bm.faces if f.select]
        if not faces:
            self.report({"ERROR"}, "Select some faces first")
            return {"CANCELLED"}
        m = material_for(kind, sc)
        idx = next((i for i, x in enumerate(me.materials) if x == m), -1)
        if idx < 0:
            me.materials.append(m)
            idx = len(me.materials) - 1
        for f in faces:
            f.material_index = idx
        bmesh.update_edit_mesh(me)
        texpreview.refresh(sc)
        touch()
        self.report({"INFO"}, "%s now %s" % ("1 face is" if len(faces) == 1 else "%d faces are" % len(faces), kind_table(sc)[kind]["label"]))
        return {"FINISHED"}


def preview_plan(scene):
    """(queue, settings, template steps that need the user's yes). queue is None when the template has no preview step (the built-in recipe shows),
    [] when its preview is made already (it loads at once), else the steps to run first."""
    st = settings(scene)
    v = info(scene, True)
    pv = v.get("preview") or {}
    if not v.get("template") or not pv.get("available"):
        return None, st, []
    steps = v.get("steps") or {}
    q = []
    if steps.get("prepare", {}).get("source") == "template" and steps["prepare"]["state"] != "done":
        q.append("prepare")
    if pv["state"] != "done":
        q.append("preview")
    asks = [STEP_NAMES[k] for k in q] if q and texturing.needs_confirm(st) else []
    return q, st, asks


class DDM_OT_bake_preview_on(Quiet, bpy.types.Operator):
    """Shows the wear and dirt of the bake on the model in the Material Preview view. With a template that has its own preview, that one is made (first time) and shown"""
    bl_idname = "ddm.bake_preview_on"
    bl_label = "Preview on"
    mode: EnumProperty(items=[("AUTO", "Your template when it has one", ""), ("BUILTIN", "Built-in recipe", "")], default="AUTO", options={"HIDDEN"})
    confirmed: BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        if self.mode == "AUTO" and not texpreview.is_on(context.scene):
            q, st, asks = preview_plan(context.scene)
            if q and asks:
                _asked.update(folder=(info(context.scene).get("template") or {}).get("path", ""), asks=asks)
                return context.window_manager.invoke_props_dialog(self, width=440, title="Run your template?", confirm_text="Confirm")
        return self.execute(context)

    def draw(self, context):
        wrap_lines(self.layout.column(), "Your template folder %s will run its own scripts (%s) on your computer to make the preview. Only continue if this folder is yours. Not now: use the built-in recipe button." % (_asked["folder"], ", ".join(_asked["asks"])), 58)

    def execute(self, context):
        sc = context.scene
        if texpreview.is_on(sc):
            texpreview.refresh(sc)
            return {"FINISHED"}
        if self.mode == "AUTO":
            q, st, asks = preview_plan(sc)
            if q is not None:
                if not q:                                         # made already: loads at once
                    n = texpreview.on(sc, "template", texturing.work_dir(sc, st))
                    touch()
                    self.report({"INFO"}, "Preview on: %d material%s" % (n, "" if n == 1 else "s"))
                    return {"FINISHED"}
                if asks:
                    if not (self.confirmed or _asked["asks"]):
                        self.report({"ERROR"}, "Your template needs your yes first")
                        return {"CANCELLED"}
                    texturing.confirm(st)
                _asked.update(folder="", asks=[])
                try:
                    begin(sc, q, st, after="preview")
                except ValueError as e:
                    self.report({"ERROR"}, str(e))
                    say(sc, False, [str(e)])
                    return {"CANCELLED"}
                watch()
                self.report({"INFO"}, "Making your template's preview")
                return {"FINISHED"}
        n = texpreview.on(sc)
        touch()
        self.report({"INFO"}, "Preview on: %d material%s" % (n, "" if n == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_bake_preview_off(Quiet, bpy.types.Operator):
    """Back to your own materials and view"""
    bl_idname = "ddm.bake_preview_off"
    bl_label = "Preview off"

    def execute(self, context):
        texpreview.off(context.scene)
        touch()
        return {"FINISHED"}


AMOUNT_KIND = [("wear", "Wear", ""), ("dirt", "Dirt", ""), ("both", "Both", "")]


def _names(kind, typ="ALL"):
    """The attributes an Apply button writes: one type's own (ddm_a_<Type>), or the class masters (which scale every type of the class)."""
    if typ != "ALL":
        return [texpreview.recipe.type_attr(typ)]
    return [texpreview.ATTR[k] for k in (("wear", "dirt") if kind == "both" else (kind,))]


def _type_items(self, context):
    from .props import type_items
    return type_items(self, context)


def _amount_names(me):
    """Every per-face amount attribute a mesh has (also in Edit Mode)."""
    import bmesh
    names = list(bmesh.from_edit_mesh(me).faces.layers.float.keys()) if me.is_editmode else [a.name for a in me.attributes if a.domain == "FACE" and a.data_type == "FLOAT"]
    return [n for n in names if n in texpreview.ATTR.values() or n.startswith(texpreview.recipe.AATTR)]


class DDM_OT_bake_amount_faces(Base, bpy.types.Operator):
    """Edit Mode: gives the selected faces their own amount of wear or dirt (0 none, 1 normal, 2 heavy)"""
    bl_idname = "ddm.bake_amount_faces"
    bl_label = "Wear / dirt of these faces"
    kind: bpy.props.EnumProperty(name="What", items=AMOUNT_KIND, default="both")
    type: bpy.props.EnumProperty(name="Which", items=_type_items)
    value: bpy.props.FloatProperty(name="Amount", default=1.0, min=0.0, max=2.0, precision=2)

    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.mode == "EDIT_MESH" and context.edit_object is not None

    def execute(self, context):
        import bmesh
        n = 0
        for ob in context.objects_in_mode_unique_data:
            if ob.type != "MESH":
                continue
            me = ob.data
            bm = bmesh.from_edit_mesh(me)
            if not any(f.select for f in bm.faces):
                continue
            lys = []
            for name in _names(self.kind, self.type):
                ly = bm.faces.layers.float.get(name)
                if ly is None:                                   # made now: every face starts at 1.0
                    ly = bm.faces.layers.float.new(name)
                    for f in bm.faces:
                        f[ly] = 1.0
                lys.append(ly)
                texpreview.keep_amount(me, name)
            faces = [f for f in bm.faces if f.select]            # taken after the layers: adding one moves the faces
            for ly in lys:
                for f in faces:
                    f[ly] = self.value
            bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
            n += len(faces)
        if not n:
            self.report({"ERROR"}, "Select some faces first")
            return {"CANCELLED"}
        touch()
        self.report({"INFO"}, "%d face%s set" % (n, "" if n == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_bake_amount_parts(Base, bpy.types.Operator):
    """Object Mode: gives every face of the selected parts the same amount of wear or dirt (0 none, 1 normal, 2 heavy)"""
    bl_idname = "ddm.bake_amount_parts"
    bl_label = "Wear / dirt of these parts"
    kind: bpy.props.EnumProperty(name="What", items=AMOUNT_KIND, default="both")
    type: bpy.props.EnumProperty(name="Which", items=_type_items)
    value: bpy.props.FloatProperty(name="Amount", default=1.0, min=0.0, max=2.0, precision=2)

    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.mode == "OBJECT" and any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        done = set()
        for o in context.selected_objects:
            me = o.data if o.type == "MESH" else None
            if me is None or me in done or not len(me.polygons):
                continue
            done.add(me)
            texpreview.ensure_amounts(me, types=[] if self.type == "ALL" else [self.type])
            for name in _names(self.kind, self.type):
                me.attributes[name].data.foreach_set("value", [self.value] * len(me.polygons))
                texpreview.keep_amount(me, name)
            me.update()
        if not done:
            self.report({"ERROR"}, "Select some parts first")
            return {"CANCELLED"}
        touch()
        self.report({"INFO"}, "%d part%s set" % (len(done), "" if len(done) == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_bake_amount_reset(Base, bpy.types.Operator):
    """Takes the per-face wear and dirt amounts off the selected parts (or the parts in Edit Mode): everything is normal again"""
    bl_idname = "ddm.bake_amount_reset"
    bl_label = "Reset wear / dirt amounts"
    type: bpy.props.EnumProperty(name="Which", items=_type_items)

    @classmethod
    def poll(cls, context):
        return super().poll(context) and (context.mode == "EDIT_MESH" or any(o.type == "MESH" for o in context.selected_objects))

    def execute(self, context):
        objs = context.objects_in_mode_unique_data if context.mode == "EDIT_MESH" else context.selected_objects
        done = set()
        for o in objs:
            if o.type != "MESH" or o.data in done:
                continue
            done.add(o.data)
            for name in ([texpreview.recipe.type_attr(self.type)] if self.type != "ALL" else _amount_names(o.data)):
                texpreview.drop_amount(o.data, name)
            for k in (texpreview.KEY_AUTO,):
                if k in o.data and self.type == "ALL":
                    del o.data[k]
        if texpreview.is_on(context.scene):                       # the preview needs them present
            texpreview.refresh(context.scene)
        touch()
        self.report({"INFO"}, "%d part%s back to normal" % (len(done), "" if len(done) == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_bake_amount_material(Base, bpy.types.Operator):
    """Sets how much of one kind of wear or dirt (or of all) one material gets, on top of the amounts for everything"""
    bl_idname = "ddm.bake_amount_material"
    bl_label = "Wear / dirt of this material"
    material: StringProperty(options={"HIDDEN"})
    type: bpy.props.EnumProperty(name="Which", items=_type_items)
    value: bpy.props.FloatProperty(name="Amount", default=1.0, min=0.0, max=2.0, precision=2)
    reset: BoolProperty(default=False, options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        m = bpy.data.materials.get(self.material) if self.material else (context.object.active_material if context.object is not None else None)
        m = texturing.real(m)
        if m is None:
            self.report({"ERROR"}, "Pick a material first")
            return {"CANCELLED"}
        texpreview.sync_materials(sc)
        n = 0
        for it in m.ddm_amounts:
            if self.type in ("ALL", it.name):
                it.value = 1.0 if self.reset else self.value
                n += 1
        texpreview.set_values(sc)
        touch()
        self.report({"INFO"}, "%s: %d kind%s set" % (m.name, n, "" if n == 1 else "s"))
        return {"FINISHED"}


class DDM_OT_bake_pack(Quiet, bpy.types.Operator):
    """Puts the baked pictures and their sheet into this vehicle, and the UV maps on its parts"""
    bl_idname = "ddm.bake_pack"
    bl_label = "Put the pictures into the mod"
    force: BoolProperty(default=False, options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return super().poll(context) and not running()

    def invoke(self, context, event):
        if self.force:
            return context.window_manager.invoke_props_dialog(self, width=420, title="Pack anyway?", confirm_text="Pack anyway")
        return self.execute(context)

    def draw(self, context):
        wrap_lines(self.layout.column(), "The check found problems with these pictures. The game may show stretched or flipped surfaces. Put them in anyway?", 56)

    def execute(self, context):
        sc = context.scene
        good, msgs = texturing.pack(sc, force=self.force, settings=settings(sc))
        if good:
            msgs = list(msgs) + [m for m in [after_pack(sc)] if m]
        say(sc, good, msgs)
        invalidate()
        view.redraw()
        if not good:
            self.report({"ERROR"}, msgs[0] if msgs else "The pictures were not put in")
            return {"CANCELLED"}
        self.report({"INFO"}, msgs[0])
        return {"FINISHED"}


class DDM_OT_bake_preview(Quiet, bpy.types.Operator):
    """Shows the preview picture of the last check in an image editor"""
    bl_idname = "ddm.bake_preview"
    bl_label = "Show the preview picture"

    @classmethod
    def poll(cls, context):
        w = info(context.scene).get("work")
        return bool(w) and os.path.isfile(os.path.join(w, "preview_all.png"))

    def execute(self, context):
        path = os.path.join(info(context.scene)["work"], "preview_all.png")
        try:
            img = bpy.data.images.load(path, check_existing=True)
            img.reload()
        except RuntimeError:
            self.report({"ERROR"}, "The preview picture can't be read")
            return {"CANCELLED"}
        if bpy.app.background or context.window is None:
            return {"FINISHED"}
        area = next((a for a in context.screen.areas if a.type == "IMAGE_EDITOR"), None) if context.screen else None
        if area is None:
            before = len(context.window_manager.windows)
            try:
                bpy.ops.wm.window_new()
            except RuntimeError:
                return {"FINISHED"}
            if len(context.window_manager.windows) > before:
                win = context.window_manager.windows[-1]
                area = win.screen.areas[0] if win.screen.areas else None
                if area is not None:
                    area.type = "IMAGE_EDITOR"
        if area is not None and area.spaces.active.type == "IMAGE_EDITOR":
            area.spaces.active.image = img
        return {"FINISHED"}


class DDM_OT_bake_folder(Quiet, bpy.types.Operator):
    """Opens the folder where the bake keeps its files"""
    bl_idname = "ddm.bake_folder"
    bl_label = "Open the work folder"

    @classmethod
    def poll(cls, context):
        w = info(context.scene).get("work")
        return bool(w) and os.path.isdir(w)

    def execute(self, context):
        if not bpy.app.background:
            bpy.ops.wm.path_open(filepath=info(context.scene)["work"])
        return {"FINISHED"}


classes = [DDM_OT_bake_run, DDM_OT_bake_watch, DDM_OT_bake_cancel, DDM_OT_bake_kind, DDM_OT_bake_kind_pick, DDM_OT_bake_kind_selected, DDM_OT_bake_faces, DDM_OT_bake_pack,
           DDM_OT_bake_preview_on, DDM_OT_bake_preview_off, DDM_OT_bake_amount_faces, DDM_OT_bake_amount_parts, DDM_OT_bake_amount_reset, DDM_OT_bake_amount_material,
           DDM_OT_bake_preview, DDM_OT_bake_folder]


# ---------------------------------------------------------------- the panel part
def bar(p):
    n = 12
    k = int(round(max(0.0, min(1.0, p)) * n))
    return "[%s%s] %d %%" % ("=" * k, "-" * (n - k), round(p * 100))


def template_line(v):
    t = v.get("template")
    if t:
        return "Your template \"%s\"%s" % (t["name"], " (version %d)" % t["version"] if t["version"] else "")
    return "No personal templates: plain built-in materials"


def bake_box(l, context):
    """Paint and bake: kinds, strengths, the steps, the result."""
    from .ui import wrap
    sc = context.scene
    s = sc.ddm
    if running() and time.time() - RUN.beat > 3:                 # nobody is watching (the window went away): look now
        tick()
    v = info(sc)
    t = v.get("template")
    wrap(l, "Makes the pictures for your vehicle in a background Blender: a plain UV map, the shading, and the game's layers for machine, liveries, wear and dirt. Blender stays free to work.", context, "NONE", 8)
    wrap(l, template_line(v), context, "CHECKMARK" if t else "INFO", 8)
    if not t:
        wrap(l, "To use your own templates, set the folder in the add-on's preferences (Edit > Preferences > Add-ons > Dirt Digger Mod Maker).", context, "NONE", 8)
    elif t["problems"]:
        for p in t["problems"][:3]:
            wrap(l, p, context, "ERROR", 8)
    if v.get("error"):
        wrap(l, "The state of the steps could not be read: %s" % v["error"], context, "ERROR", 8)
    # ---- kinds
    g = l.box()
    g.label(text="Kinds of material")
    mats = parts_materials(sc)
    tbl = kind_table(sc)
    if not mats:
        wrap(g, "No parts with surfaces yet.", context, "INFO", 8)
    guessed = 0
    for m in mats:
        kid = texturing.kind_of(m, tbl)
        have = isinstance(m.get("ddm_kind"), str) and m.get("ddm_kind") in tbl
        guessed += not have
        r = g.row()
        r.label(text=m.name)
        q = r.operator("ddm.bake_kind_pick", text="%s%s" % (tbl[kid]["label"] if kid in tbl else kid, "" if have else " ?"))
        q.material = m.name
    if guessed:
        wrap(g, "%d of %d kinds are guessed from the material's name (marked ?). Pick one to make sure." % (guessed, len(mats)), context, "INFO", 8)
    g.separator()
    g.label(text="Kind for the selected parts")
    r = g.row()
    r.operator("ddm.bake_kind_pick", text=tbl[s.bake_kind]["label"] if s.bake_kind in tbl else "Pick a kind").material = ""
    r.operator("ddm.bake_kind_selected", text="Give it to the selected")
    g.operator("ddm.bake_faces", text="Give these faces another kind", icon="FACESEL")
    wrap(g, "For single faces: pick the kind, go into Edit Mode (Tab), select the faces and press the button.", context, "NONE", 8)
    # ---- layers
    g = l.box()
    g.label(text="See it before you bake")
    on = texpreview.is_on(sc)
    pv = v.get("preview") or {}
    making = running() and RUN.after == "preview"
    if on:
        g.operator("ddm.bake_preview_off", text="Preview off", icon="HIDE_ON")
    elif not making:
        g.operator("ddm.bake_preview_on", text="Preview on", icon="HIDE_OFF")
        if pv.get("available"):
            g.operator("ddm.bake_preview_on", text="Preview on with the built-in recipe").mode = "BUILTIN"
    wrap(g, texpreview.line(sc), context, "CHECKMARK" if on else "INFO", 8)
    if on:
        wrap(g, texpreview.source_line(sc), context, "NONE", 8)
    elif pv.get("available") and not making:
        wrap(g, "Your template has its own preview: it is made the first time and again when the model or materials change; then it shows at once.", context, "NONE", 8)
    if making:
        wrap(g, "Making your template's preview (%s)" % STEP_NAMES.get(RUN.step, "..."), context, "FORWARD", 8)
        g.label(text=bar(RUN.progress))
        g.operator("ddm.bake_cancel", text="Cancel (or press Esc)", icon="CANCEL")
    if on and texpreview.mode(sc) == "template" and pv.get("state") in ("stale", "todo"):
        wrap(g, "The model or its materials changed since the preview was made: switch it off and on again to make it new.", context, "ERROR", 8)
    wrap(g, "Preview shows in the Material Preview view; edge chips and soft shadows look a little different from the bake. Switch it off before you export.", context, "INFO", 8)
    # ---- 1: everywhere
    g = l.box()
    g.label(text="Wear and dirt, everywhere")
    g.prop(s, "bake_wear", slider=True)
    g.prop(s, "bake_dirt", slider=True)
    if len(s.bake_tpl):
        for it in s.bake_tpl:
            g.prop(it, "value", text=it.label or it.name, slider=True)
        wrap(g, "Each kind of wear and dirt on its own: 0 none, 1 as made, 2 double.", context, "NONE", 8)
    else:
        wrap(g, "Switch the preview on to get a slider for each kind of wear and dirt (rust, chips, scratches, grime, streaks ...).", context, "NONE", 8)
    # ---- 2: this material
    g = l.box()
    g.label(text="This material")
    ob = context.object
    mat = texturing.real(ob.active_material) if ob is not None and ob.type == "MESH" and ob.active_material else None
    if mat is None or not len(mat.ddm_amounts):
        wrap(g, "Pick a part and one of its materials (Material tab); with the preview on, each kind of wear and dirt gets a slider for that material alone.", context, "NONE", 8)
    else:
        g.label(text=mat.name, icon="MATERIAL")
        for it in mat.ddm_amounts:
            g.prop(it, "value", text=it.label or it.name, slider=True)
        q = g.operator("ddm.bake_amount_material", text="Reset this material", icon="LOOP_BACK")
        q.material, q.reset = mat.name, True
    # ---- 3: these faces / parts
    g = l.box()
    g.label(text="These faces / parts")
    g.prop(s, "bake_amount_type")
    g.prop(s, "bake_amount_value", slider=True)
    edit = context.mode == "EDIT_MESH"
    op = "ddm.bake_amount_faces" if edit else "ddm.bake_amount_parts"
    q = g.operator(op, text="Apply to the selected %s" % ("faces" if edit else "parts"))
    q.type, q.value = s.bake_amount_type, s.bake_amount_value
    q = g.operator("ddm.bake_amount_reset", text="Reset these to normal", icon="LOOP_BACK")
    q.type = s.bake_amount_type
    wrap(g, "Select faces in Edit Mode or parts in Object Mode, pick the kind (or all), set the amount, press Apply. The final amount is everywhere x this material x these faces.", context, "NONE", 8)
    g = l.box()
    g.label(text="Layers and strengths")
    g.prop(s, "bake_livery")
    g.prop(s, "bake_inside_clean")
    g.prop(s, "bake_size")
    g.prop(s, "bake_samples")
    g.prop(s, "bake_only_selected")
    if t:
        g.prop(s, "bake_use_template")
    # ---- steps
    g = l.box()
    g.label(text="Steps")
    steps = v.get("steps") or {}
    busy = running()
    for i, k in enumerate(texturing.ALL_STEPS):
        d = steps.get(k)
        if d is None:
            continue
        name = "%d %s" % (i + 1, STEP_NAMES[k])
        if busy and RUN.step == k:
            r = g.row()
            r.label(text="%s: working" % name, icon="FORWARD")
            r.label(text="")
            continue
        r = g.row()
        word = STATE_WORD.get(d["state"], d["state"])
        if k == "prepare" and d["source"] == "core":
            word = "nothing to do"
        r.label(text="%s: %s" % (name, word), icon=STATE_ICON.get(d["state"], "NONE"))
        if k == "pack":
            r.operator("ddm.bake_pack", text="Put in")
        else:
            q = r.operator("ddm.bake_run", text="Run (template)" if d["source"] == "template" else "Run")
            q.step = k
    todo = [k for k in texturing.ALL_STEPS if steps.get(k, {}).get("state") != "done"]
    g.operator("ddm.bake_run", text="Do all steps", icon="PLAY").step = "ALL"
    if busy:
        r = g.column()
        r.label(text="Working on %s (step %d of %d)" % (STEP_NAMES.get(RUN.step, "..."), RUN.total - len(RUN.queue) + 1, RUN.total))
        r.label(text=bar(RUN.progress))
        if RUN.lines:
            wrap(r, RUN.lines[-1][:140], context, "NONE", 8)
        g.operator("ddm.bake_cancel", text="Cancel (or press Esc)", icon="CANCEL")
    elif not todo:
        wrap(g, "Everything is done and up to date.", context, "CHECKMARK", 8)
    elif LAST["scene"] != sc.name or not LAST["lines"]:
        for k in texturing.ORDER:
            d = steps.get(k)
            if d and d["state"] == "failed":
                wrap(g, "%s failed last time: %s" % (STEP_NAMES[k], (d.get("log") or ["no reason was kept"])[-1][:100]), context, "CANCEL", 8)
                break
    if t and v.get("needs_confirm") and not busy and any(d["source"] == "template" and d["state"] != "done" for d in steps.values()):
        wrap(g, "Your template will run its own scripts: you are asked once before the first run.", context, "INFO", 8)
    # ---- result
    if v.get("verdict"):
        g = l.box()
        text, icon = VERDICT.get(v["verdict"], (str(v["verdict"]), "INFO"))
        g.label(text="Result: %s" % text, icon=icon)
        for p in v["problems"][:5]:
            wrap(g, p, context, "CANCEL", 8)
        for p in v["warnings"][:4]:
            wrap(g, p, context, "ERROR", 8)
        uv = (v.get("report") or {}).get("uv") or {}
        parts = uv.get("parts") or []
        worst = max(parts, key=lambda q: q.get("stretch_max", 0), default=None)
        if worst and worst.get("stretch_max"):
            g.label(text="Most stretched: %.1f times" % worst["stretch_max"])
        g.operator("ddm.bake_preview", text="Show the preview picture", icon="IMAGE_DATA")
        g.operator("ddm.bake_folder", text="Open the work folder", icon="FILE_FOLDER")
        if v["verdict"] == "fail" and steps.get("pack", {}).get("state") != "done":
            q = g.operator("ddm.bake_pack", text="Pack anyway", icon="ERROR")
            q.force = True
    elif v.get("work") and os.path.isdir(v["work"]):
        l.operator("ddm.bake_folder", text="Open the work folder", icon="FILE_FOLDER")
    if LAST["scene"] == sc.name and LAST["lines"] and not busy:
        for line in LAST["lines"][:6]:
            wrap(l, line, context, "CHECKMARK" if LAST["good"] else "CANCEL", 8)
    shown = [n for n in v.get("notes", []) if not n.startswith("Template \"") and not n.startswith("No personal template folder") and not n.startswith("It replaces")]
    for n in shown[:4]:
        wrap(l, n, context, "NONE", 8)
    wrap(l, "A template folder runs its own scripts on your computer: only point the preferences at a folder that is yours. The plain built-in look is procedural and simple; a template can replace any step.", context, "INFO", 8)


# ---------------------------------------------------------------- warnings for the check
def check_lines(scene):
    """[(level, text)] for check.py: kinds guessed, pictures older than the model. Only once the user has begun with the bake."""
    try:
        work = texturing.work_dir(scene, None)
        begun = os.path.isfile(os.path.join(work, "state.json")) or bool(build.tex_list(scene))
        if not begun:
            return []
        out = []
        guess = [m.name for m in parts_materials(scene) if not isinstance(m.get("ddm_kind"), str)]
        if guess:
            out.append(("WARN", "The bake guesses the kind of these materials from their names: %s%s. Set their kinds in Paint and bake." % (", ".join(guess[:4]), " and more" if len(guess) > 4 else "")))
        v = info(scene)
        steps = v.get("steps") or {}
        if steps.get("pack", {}).get("state") == "stale" and any(steps.get(k, {}).get("state") == "stale" for k in ("unwrap", "bake", "layers")):
            out.append(("WARN", "The model, its materials or the bake settings changed since the pictures were made: make them again in Paint and bake."))
        elif v.get("verdict") == "fail":
            out.append(("WARN", "The last check of the pictures found problems: see Paint and bake."))
        return out
    except Exception:
        return []


def register():
    for c in classes:
        bpy.utils.register_class(c)
    texpreview.register()


def unregister():
    texpreview.unregister()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
