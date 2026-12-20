# SPDX-License-Identifier: GPL-3.0-or-later
"""Click pieces of the model and cut them out as a part of their own."""
import json

import bpy
import numpy as np
from bpy.props import StringProperty
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import loose, make, moving, ops, view
from .model import Vehicle, up
from .props import BODY
from .shapes import attach, world_of

picked = {}                                                  # {object name: set of piece numbers}
hover = None                                                 # (object name, piece) under the mouse
active = False                                               # the tool is running
why = ""                                                     # what take() could not do, in words
ORANGE, WHITE = (1, .55, .1, .55), (1, 1, 1, .25)
_data = {}                                                   # {object name: what is known about its pieces}
_mine = set()                                                # keys this file put into tint._kept
_buttons = {}                                                # {region: [(x, y, w, h, what)]}
_over = ""                                                   # the button the mouse is on
_handles = []


def forget():
    _data.clear()


# ---------------------------------------------------------------- what is known about an object
def fits(o):
    """Can this object be cut: a mesh as it is, no modifiers, no shape keys."""
    return o.type == "MESH" and not len(o.modifiers) and not o.data.shape_keys and len(o.data.polygons) > 0


def info(o):
    """Pieces of an object: point -> piece, polygon -> piece, its triangles and which polygon each one is from. Kept until the shape changes."""
    me = o.data
    k = (me.name, len(me.vertices), len(me.polygons), len(me.edges))
    d = _data.get(o.name)
    if d is None or d["key"] != k or d["me"] is not me:
        at, n = loose.pieces(me)
        a, b = np.empty(len(me.polygons), "i4"), np.empty(len(me.loops), "i4")
        me.polygons.foreach_get("loop_start", a)
        me.loops.foreach_get("vertex_index", b)
        me.calc_loop_triangles()
        T, tp = np.empty(len(me.loop_triangles) * 3, "i4"), np.empty(len(me.loop_triangles), "i4")
        me.loop_triangles.foreach_get("vertices", T)
        me.loop_triangles.foreach_get("polygon_index", tp)
        d = _data[o.name] = dict(key=k, me=me, at=at, n=n, pp=at[b[a]], T=T.reshape(-1, 3), tp=tp, P=loose.read(me)[0], box=None)
    return d


def boxes(o, d):
    """(low corners, high corners, diagonals, the points) of the pieces in the world."""
    M = world_of(o)
    key = tuple(round(x, 5) for r in M for x in r)
    if d["box"] is None or d["box"][0] != key:
        from .model import apply
        W = apply(M, d["P"])
        lo, hi = loose.bounds(W, d["at"], d["n"])
        d["box"] = key, lo, hi, np.linalg.norm(hi - lo, axis=1), W
    return d["box"][1:]


def tree(d, W, pieces):
    """A search tree over the triangles of some pieces, or None if they have none."""
    t = d["T"][np.isin(d["pp"][d["tp"]], list(pieces))]
    if not len(t):
        return None
    used, inv = np.unique(t, return_inverse=True)
    return BVHTree.FromPolygons(W[used].tolist(), inv.reshape(-1, 3).tolist())


def sitting(d, W, bvh, cands, reach=.015):
    """Which of these pieces come within reach of the tree, looked at with up to 40 of their points."""
    if bvh is None or not len(cands):
        return set()
    order = np.argsort(d["at"], kind="stable")
    start = np.searchsorted(d["at"][order], np.arange(d["n"] + 1))
    out = set()
    for c in cands:
        ix = order[start[c]:start[c + 1]]
        if len(ix) > 40:
            ix = ix[np.linspace(0, len(ix) - 1, 40).astype(int)]
        if any(bvh.find_nearest(Vector(p), reach)[0] is not None for p in W[ix].tolist()):
            out.add(int(c))
    return out


def with_small(scene, o, piece):
    """The clicked piece and the small things sitting on it (bolts, lamps, handles)."""
    d = info(o)
    lo, hi, diag, W = boxes(o, d)
    g = .02
    cand = (diag < .5 * diag[piece]) & (lo >= lo[piece] - g).all(1) & (hi <= hi[piece] + g).all(1)
    cand[piece] = False
    c = np.flatnonzero(cand)
    return {int(piece)} | sitting(d, W, tree(d, W, [piece]), c)


def touching(scene, o, pieces):
    """The pieces that touch the picked ones and are not much bigger than the biggest of them."""
    d = info(o)
    lo, hi, diag, W = boxes(o, d)
    ps = sorted(pieces)
    if not ps:
        return set()
    g = .015
    near = np.zeros(d["n"], bool)
    for i in ps:
        near |= (lo < hi[i] + g).all(1) & (hi > lo[i] - g).all(1)
    near &= diag <= 1.5 * diag[ps].max()
    near[ps] = False
    return sitting(d, W, tree(d, W, ps), np.flatnonzero(near))


# ---------------------------------------------------------------- clicking
def ray(context, event, past=("SHAPE", "RAMMESH")):
    """(object, polygon number, the area's region) under the mouse, past the see-through blocks. None if the mouse is on nothing. False if it is not in a 3D view."""
    for a in context.screen.areas:
        r = next((r for r in a.regions if r.type == "WINDOW" and a.type == "VIEW_3D" and r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height), None)
        if r is None:
            continue
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
        q = event.mouse_x - r.x, event.mouse_y - r.y
        rv = a.spaces.active.region_3d
        p, d = region_2d_to_origin_3d(r, rv, q), region_2d_to_vector_3d(r, rv, q)
        for _ in range(60):
            ok, at, n, i, o, _ = context.scene.ray_cast(context.evaluated_depsgraph_get(), p, d)
            if not ok:
                return None
            if o.original.ddm.role not in past and o.original.ddm.made not in make.FIT:
                return o.original, i, r
            p = at + d * .002
        return None
    return False


def on_menu(context, event):
    """The mouse is over the menu in the view, not over the model."""
    for a in context.screen.areas:
        r = next((r for r in a.regions if r.type == "WINDOW" and a.type == "VIEW_3D" and r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height), None)
        if r is not None:
            with context.temp_override(area=a, region=r):
                lo, hi = view.room(context)
            return not lo <= event.mouse_x - r.x <= hi
    return False


def piece_at(o, i):
    return int(info(o)["pp"][i])


# ---------------------------------------------------------------- cutting
def take(scene, choice):
    """Cuts the chosen pieces ({object name: pieces}) out into objects of their own. Returns them. When it can't, `why` says why."""
    global why
    why = ""
    work = []
    for name, ps in choice.items():
        o = scene.objects.get(name)
        if o is None or not ps:
            continue
        if not fits(o):
            why = "That one can't be cut. Click another piece"
            return []
        d = info(o)
        out = np.isin(d["at"], list(ps))
        if out.all() and o.ddm.role in ("FRAME", "WHEEL"):
            why = "That would be the whole frame"
            return []
        work.append((o, out))
    new = []
    for o, out in work:
        r = loose.cut(scene, o, out, "Piece", o if o.ddm.role in BODY else o.parent)
        if r is None:
            why = "That one can't be cut. Click another piece"
            return new
        if r is not o:
            o.ddm.heavy = None
            thin(r)
            middle(r)
        new.append(r)
    forget()
    return new


def thin(o):
    """Takes out the material slots nobody uses any more and numbers the rest again."""
    me = o.data
    if not len(me.materials) or not len(me.polygons):
        return
    m = np.empty(len(me.polygons), "i4")
    me.polygons.foreach_get("material_index", m)
    m = np.minimum(m, len(me.materials) - 1)
    used, inv = np.unique(m, return_inverse=True)
    mats = [me.materials[i] for i in used]
    me.materials.clear()
    for q in mats:
        me.materials.append(q)
    me.polygons.foreach_set("material_index", inv.astype("i4").ravel())
    me.update()


def middle(o):
    """The origin goes to the middle of the piece's box. Nothing moves."""
    P = loose.read(o.data)[0]
    if not len(P):
        return
    c = Vector(((P.min(0) + P.max(0)) / 2).tolist())
    W = world_of(o) @ Matrix.Translation(c)
    o.data.transform(Matrix.Translation(-c))
    o.data.update()
    attach(o, o.parent, W)
    bpy.context.view_layer.update()


# ---------------------------------------------------------------- colours
def colours(scene=None):
    """[(object, key, colour with its strength)] for the picked pieces and the one under the mouse. Their triangles go to tint._kept."""
    from . import tint
    scene = scene or bpy.context.scene
    now, out = set(), []
    if active:
        for name, ps, col in [(n, ps, ORANGE) for n, ps in picked.items()] + ([(hover[0], {hover[1]}, WHITE)] if hover and hover[1] not in picked.get(hover[0], ()) else []):
            o = scene.objects.get(name)
            if o is None or not ps or not fits(o):
                continue
            d = info(o)
            k = (name, "CUT", hash((len(d["P"]), tuple(sorted(ps)))))
            if k not in tint._kept:
                tint._kept[k] = d["P"][d["T"][np.isin(d["pp"][d["tp"]], list(ps))]]
            _mine.add(k)
            now.add(k)
            out.append((o, k, col))
    for k in list(_mine - now):
        _mine.discard(k)
        tint._kept.pop(k, None)
        tint._made.pop(k, None)
    return out


# ---------------------------------------------------------------- the buttons in the view
def count():
    return sum(len(p) for p in picked.values())


def words():
    n = count()
    if not n:
        return "Click the pieces. Enter: cut them out"
    return "1 piece. Enter: cut it out, +: what touches it too" if n == 1 else "%d pieces. Enter: cut them out, +: what touches them too" % n


def row(c):
    """[(x, y, w, h, text, what)] of the two buttons, centred under the hint."""
    k, g = view.scale(), 15 * view.scale()
    a, b = view.room(c)
    n = count()
    T = [("Cut out %d piece%s" % (n, "" if n == 1 else "s") if n else "Cut out", "GO"), ("Stop", "STOP")]
    W = [view.wide(t, g) + 36 * k for t, _ in T]
    x, y = (a + b - sum(W) - 12 * k) / 2, c.region.height - 120 * k - 40 * k - 32 * k
    out = []
    for (t, what), w in zip(T, W):
        out.append((x, y, w, 32 * k, t, what))
        x += w + 12 * k
    return out


def draw_buttons():
    c = bpy.context
    if not active or c.scene.ddm.mod != "VEHICLE":
        return
    k, g = view.scale(), 15 * view.scale()
    R = row(c)
    _buttons[c.region.as_pointer()] = [q[:4] + (q[5],) for q in R]
    for x, y, w, h, t, what in R:
        go = what == "GO" and count() > 0
        view.card(x, y, w, h, view.ACCENT if go else view.HOT if _over == what else view.SOFT, 8 * k)
        view.write(x + 18 * k, y + h / 2 - g * .36, t, g, view.INK if go else view.WHITE)


def button_at(context, event):
    """Which of the two buttons the mouse is on."""
    for a in context.screen.areas:
        r = next((r for r in a.regions if r.type == "WINDOW" and a.type == "VIEW_3D" and r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height), None)
        if r is not None:
            x, y = event.mouse_x - r.x, event.mouse_y - r.y
            return next((w for bx, by, bw, bh, w in _buttons.get(r.as_pointer(), []) if bx <= x <= bx + bw and by <= y <= by + bh), "")
    return ""


# ---------------------------------------------------------------- the tool
def finish(context, choice):
    """Cuts and selects the new objects. Returns the objects, or [] with `why` set."""
    sc = context.scene
    moving.rest(sc)
    new = take(sc, choice)
    if new:
        ops.refresh(sc)
        ops.only(context, new)
    return new


class DDM_OT_cut(ops.Vehicled, bpy.types.Operator):
    """Click pieces right on the model and cut them out as parts of their own. Esc stops, the view can still be turned"""
    bl_idname = "ddm.cut"
    bl_label = "Click pieces on the model"
    spots: StringProperty(options={"HIDDEN"})                # for scripts: JSON list of [object name, piece number]

    def execute(self, context):
        choice = {}
        for name, i in json.loads(self.spots or "[]"):
            choice.setdefault(name, set()).add(int(i))
        if not choice:
            self.report({"WARNING"}, "Nothing is picked")
            return {"CANCELLED"}
        if not finish(context, choice):
            self.report({"WARNING"}, why or "Nothing was cut")
            return {"CANCELLED"}
        return {"FINISHED"}

    def invoke(self, context, event):
        global active
        moving.rest(context.scene)
        picked.clear()
        self.history, self.groups, self.scene = [], [], context.scene
        active = True
        make.hint = words()
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        view.redraw()
        return {"RUNNING_MODAL"}

    def stop(self, context):
        global active, hover, _over
        active, hover, _over = False, None, ""
        picked.clear()
        colours(context.scene)
        make.hint = ""
        _buttons.clear()
        context.window.cursor_modal_restore()
        view.redraw()

    def cancel(self, context):
        self.stop(context)

    def save(self):
        self.history.append({k: set(v) for k, v in picked.items()})

    def say(self, text=""):
        make.hint = text or words()
        view.redraw()

    def grow(self, context):
        self.save()
        new = 0
        for name, ps in list(picked.items()):
            o = context.scene.objects.get(name)
            if o is not None and fits(o):
                more = touching(context.scene, o, ps) - ps
                new += len(more)
                ps |= more
        if not new:
            self.history.pop()
            return self.say("Nothing more touches them")
        self.say()

    def back(self):
        if not self.history:
            return self.say("Nothing to take back")
        picked.clear()
        picked.update(self.history.pop())
        self.groups = [(n, g & picked.get(n, set())) for n, g in self.groups]
        self.say()

    def go(self, context):
        if not count():
            return self.say("Nothing is picked yet. Click a piece")
        new = finish(context, {k: set(v) for k, v in picked.items()})
        if not new:
            return self.say(why or "Nothing was cut")
        self.stop(context)
        self.report({"INFO"}, "Cut out. Now say what it is, or move it with G")
        return "DONE"

    def click(self, context, h):
        o, i, _ = h
        if not fits(o):
            return self.say("That one can't be cut. Click another piece")
        p = piece_at(o, i)
        self.save()
        have = picked.setdefault(o.name, set())
        if p in have:                                        # a second click takes that group away again
            g = next((g for n, g in reversed(self.groups) if n == o.name and p in g), {p})
            have -= g
            self.groups = [x for x in self.groups if x[1] != g]
        else:
            g = with_small(context.scene, o, p)
            have |= g
            self.groups.append((o.name, g))
        if not have:
            del picked[o.name]
        self.say()

    def modal(self, context, event):
        global hover, _over
        if context.scene is not self.scene:
            self.stop(context)
            return {"CANCELLED"}
        t, press = event.type, event.value == "PRESS"
        if t == "MOUSEMOVE":
            h = None if on_menu(context, event) else ray(context, event)
            b = button_at(context, event)
            new = (h[0].name, piece_at(h[0], h[1])) if h and not b and fits(h[0]) else None
            if new != hover or b != _over:
                hover, _over = new, b
                view.redraw()
            return {"PASS_THROUGH"}
        if t in ("ESC", "RIGHTMOUSE") and press:
            self.stop(context)
            return {"CANCELLED"}
        if t in ("NUMPAD_PLUS", "PLUS", "EQUAL") and press:
            self.grow(context)
            return {"RUNNING_MODAL"}
        if t in ("MINUS", "NUMPAD_MINUS") and press:
            self.back()
            return {"RUNNING_MODAL"}
        if t in ("RET", "NUMPAD_ENTER", "SPACE") and press:
            return {"FINISHED"} if self.go(context) == "DONE" else {"RUNNING_MODAL"}
        if t == "LEFTMOUSE" and press:
            if on_menu(context, event):
                self.say("Cut the pieces out or stop first")
                return {"RUNNING_MODAL"}
            h = ray(context, event)
            if h is False:                                   # not in a 3D view: the other panels work as always
                return {"PASS_THROUGH"}
            b = button_at(context, event)
            if b == "STOP":
                self.stop(context)
                return {"CANCELLED"}
            if b == "GO":
                return {"FINISHED"} if self.go(context) == "DONE" else {"RUNNING_MODAL"}
            if h is None:
                return self.say("That was beside the model. Click a piece") or {"RUNNING_MODAL"}
            self.click(context, h)
            return {"RUNNING_MODAL"}
        if t in ("MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "INBETWEEN_MOUSEMOVE", "TIMER", "TRACKPADPAN", "TRACKPADZOOM", "TRACKPADROTATE") or t.startswith("NUMPAD"):
            return {"PASS_THROUGH"}
        return {"RUNNING_MODAL"}


# ---------------------------------------------------------------- putting a piece back or deleting it
def is_detail(o):
    return o.ddm.role == "NONE" and not o.ddm.fixed and not o.ddm.made and o.type == "MESH" and o.parent is not None


class DDM_OT_piece_end(ops.Vehicled, bpy.types.Operator):
    """Deletes the selected details, or joins them back into the model they hang on"""
    bl_idname = "ddm.piece_end"
    bl_label = "Piece"
    what: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        v = Vehicle(sc)
        sel = [o for o in context.selected_objects if o.ddm.role == "NONE" and o is not v.frame and not o.ddm.made and not o.ddm.fixed]
        if not sel:
            self.report({"WARNING"}, "Select a piece you cut out first")
            return {"CANCELLED"}
        if self.what == "DELETE":
            near = self.delete(sel)
        else:
            near = self.back(context, sel)
        if near is None:
            return {"CANCELLED"}
        loose.forget()
        _data.clear()
        from . import solid, tint
        tint.forget()
        solid.forget()
        ops.refresh(sc)
        ops.only(context, [o for o in near if o.name in sc.objects])
        return {"FINISHED"}

    def delete(self, sel):
        gone = set()
        for o in sel:
            gone.add(o)
            gone |= {c for c in o.children_recursive if c.ddm.role in ("NONE", "CAB") and not c.ddm.made}
        near = []
        for o in gone:                                       # what hangs on them and is not a detail goes to the one above
            for c in list(o.children):
                if c not in gone:
                    up = o.parent
                    while up in gone:
                        up = up.parent
                    attach(c, up, world_of(c))
        for o in gone:
            if o.parent not in gone and o.parent is not None and o.parent not in near:
                near.append(o.parent)
        meshes = [o.data for o in gone if o.type == "MESH"]
        bpy.data.batch_remove(list(gone))
        for m in meshes:
            if m.users == 0:
                bpy.data.meshes.remove(m)
        return near

    def back(self, context, sel):
        sel = sorted(sel, key=lambda o: -len(list(up(o))))     # the deepest first
        todo = []
        for o in sel:
            t = o.parent
            while t is not None and t.type != "MESH":
                t = t.parent
            if o.type != "MESH" or t is None:
                self.report({"WARNING"}, "\"%s\" has no model it could go back into" % o.name)
                return None
            if len(o.modifiers) or o.data.shape_keys or len(t.modifiers) or t.data.shape_keys:
                self.report({"WARNING"}, "\"%s\" or the model it hangs on has modifiers or shape keys. Nothing is joined" % o.name)
                return None
            if t.ddm.role in ("WHEEL", "STEERWHEEL") or t.ddm.made:
                self.report({"WARNING"}, "\"%s\" hangs on a wheel or a made part. It can't go back" % o.name)
                return None
            todo.append((o, t))
        near = []
        for o, t in todo:
            bpy.context.view_layer.update()
            for c in list(o.children):
                attach(c, t, world_of(c))
            if t.data.users > 1:
                t.data = t.data.copy()
            me = o.data
            ob = [t, o]
            with context.temp_override(active_object=t, object=t, selected_objects=ob, selected_editable_objects=ob):
                bpy.ops.object.join()
            t.ddm.heavy = None
            if me.users == 0 and me.name in bpy.data.meshes:
                bpy.data.meshes.remove(me)
            if t not in near:
                near.append(t)
        return near


def panel(l, context):
    """Its place in the menu."""
    r = l.row()
    r.scale_y = 1.3
    r.operator("ddm.cut", text="Click pieces on the model", icon="RESTRICT_SELECT_OFF")
    o = context.object
    if o is not None and is_detail(o) and o.select_get():
        from .model import owner
        if owner(o) is not None:
            r = l.row(align=True)
            r.operator("ddm.piece_end", text="Put it back").what = "BACK"
            r.operator("ddm.piece_end", text="Delete it").what = "DELETE"


classes = (DDM_OT_cut, DDM_OT_piece_end)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    if not bpy.app.background:
        _handles.append(bpy.types.SpaceView3D.draw_handler_add(draw_buttons, (), "WINDOW", "POST_PIXEL"))


def unregister():
    while _handles:
        bpy.types.SpaceView3D.draw_handler_remove(_handles.pop(), "WINDOW")
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
