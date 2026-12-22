# SPDX-License-Identifier: GPL-3.0-or-later
"""Keeps checking in the background: after a change the add-on waits a moment, then redraws the cylinders and looks for problems."""
import time

import bpy

_dirty = False
_last = 0.0
_busy = False
_key = None


def mark():
    from . import solid
    sc = getattr(bpy.context, "scene", None)
    d = getattr(sc, "ddm", None)
    if d is not None and d.step == "SOLID":
        solid._made.clear()                                  # drawn anew; the blocks' shapes are only read again where one changed (see changed)
    else:
        solid.forget(bool(d is not None and d.posing))
    global _dirty, _last
    _dirty, _last = True, time.time()


def quiet(on):
    global _busy, _dirty
    _busy = on
    _dirty = False


def opened(scene):
    """A wheel was clicked: its axle is the open one in step 4, and stays it when something else is clicked next."""
    o = bpy.context.view_layer.objects.active if bpy.context.view_layer else None
    if o is None or o.ddm.role != "WHEEL" or o.name not in scene.objects or not o.select_get():
        return
    from . import axles, view
    from .model import Vehicle
    i = axles.index_of(Vehicle(scene), o)
    if i != scene.ddm.axle:
        scene.ddm.axle = i
        view.redraw()


@bpy.app.handlers.persistent
def changed(scene, depsgraph=None):
    from . import blockedit
    blockedit.stale()
    if not _busy and depsgraph is not None and getattr(scene, "ddm", None) and scene.ddm.active and scene.ddm.step == "SOLID":
        for u in depsgraph.updates:                          # a block reshaped in Edit Mode shows its new shape, also while moved
            if u.is_updated_geometry and isinstance(u.id, bpy.types.Object) and u.id.original.ddm.role == "SHAPE":
                from . import solid
                solid.drop(scene.name, u.id.name)
    if not _busy and getattr(scene, "ddm", None) and scene.ddm.active and not scene.ddm.playtest and scene.ddm.mod == "VEHICLE" and scene == bpy.context.scene:
        opened(scene)
    if _busy or not getattr(scene, "ddm", None) or not scene.ddm.active or scene.ddm.playtest or scene.ddm.posing:
        return
    if depsgraph is None or any(isinstance(u.id, (bpy.types.Object, bpy.types.Mesh, bpy.types.Material)) for u in depsgraph.updates):
        if depsgraph is None or any(u.is_updated_geometry for u in depsgraph.updates):
            from . import tint
            tint.forget()
        mark()


def working():
    """Something is being moved with the mouse just now."""
    return any(op.bl_idname.startswith("TRANSFORM_") for w in bpy.context.window_manager.windows for op in w.modal_operators)


def drag(scene):
    """While a point is being moved: its cylinder goes along at once."""
    global _busy, _dirty
    from . import build
    _busy = True
    try:
        build.draw_rams(scene, live=True)
        _dirty = False
    except Exception as e:
        print("Dirt Digger Mod Maker, dragging:", type(e).__name__, e)
    finally:
        _busy = False


def tick():
    """Runs every half second; works only when something changed and the hands are off the mouse."""
    global _dirty, _busy
    sc = bpy.context.scene
    if not _busy and sc is not None and sc.ddm.active and not sc.ddm.playtest and bpy.context.mode == "OBJECT":
        o = getattr(bpy.context, "object", None)
        if o is not None and o.ddm.role in ("RAM_A", "RAM_B", "HINGE"):
            from . import moving, view
            if not working():
                if moving.dragged(sc):                       # moved while the vehicle is shown tipped
                    _busy = True
                    try:
                        moving.again(sc)
                        view.redraw()
                    finally:
                        _busy = False
                    return .1
            elif _dirty and not sc.ddm.posing:
                drag(sc)
                return .03
    if not _dirty or _busy or time.time() - _last < .4:
        return .1
    if sc is None or not sc.ddm.active or sc.ddm.playtest or sc.ddm.posing or bpy.context.mode != "OBJECT":
        _dirty = False if sc is None or not sc.ddm.active else _dirty
        return .5
    if working():
        return .1
    _busy = True
    try:
        from . import build, check, engine, rig, solid, tint, view
        solid.forget()
        tint.forget()
        if sc.ddm.mod == "VEHICLE":
            rig.measure_wheels(sc)
            engine.ensure(sc)
            build.draw_rams(sc)
        check.run(sc)
        view.apply(sc)
        for w in bpy.context.window_manager.windows:
            for a in w.screen.areas:
                if a.type == "VIEW_3D":
                    a.tag_redraw()
    except Exception as e:                                   # a half finished scene must never break the timer
        print("Dirt Digger Mod Maker, live check:", type(e).__name__, e)
    finally:
        _busy = False
        _dirty = False
    return .5


def register():
    bpy.app.handlers.depsgraph_update_post.append(changed)
    if not bpy.app.background:
        bpy.app.timers.register(tick, first_interval=1.0, persistent=True)


def unregister():
    if changed in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(changed)
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
