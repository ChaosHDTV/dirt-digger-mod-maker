"""Pieces cut off a part (Separate by material, by selection, by loose parts) stay ONE part: they become children of the part they came from, so the export still has one frame, one bed, one cab."""
import bpy
import numpy as np
from bpy.app.handlers import persistent

from .props import BODY

CUTTABLE = {"FRAME", "BED", "GATE", "MOVING", "JACKLEG"}      # parts that are cut up while modelling (a wheel copy at the same place is not a piece)
_wait = [False]


def _bodies(scene):
    return [b for b in scene.objects if b.type == "MESH" and b.ddm.role in BODY and not b.name.startswith("UCX_")]


def source_of(o, bodies):
    """The part a cut-off piece came from: its name is that part's name plus a suffix (Blender names the pieces 'Chassis.001' or 'Chassis.Material'), and it sits where the part sits."""
    if o.type != "MESH" or o.parent is not None or o.get("ddm_adopted") or o.name.startswith("UCX_") or o.get("ddm_decal"):
        return None
    best = None
    for b in bodies:
        if b is not o and b.ddm.role in CUTTABLE and o.name.startswith(b.name + ".") and np.allclose(np.array(o.matrix_world), np.array(b.matrix_world), atol=1e-4):
            if best is None or len(b.name) > len(best.name):
                best = b
    return best


def adopt(scene, only=None):
    """Makes the cut-off pieces children of their part. Returns how many."""
    bodies = _bodies(scene)
    n = 0
    for o in list(scene.objects) if only is None else only:
        b = source_of(o, bodies)
        if b is None:
            continue
        o.parent = b
        o.matrix_parent_inverse = b.matrix_world.inverted()
        o["ddm_adopted"] = 1
        o.ddm.role = "NONE"                                 # Separate copies the part's job: the piece is no second frame, it is a piece of this one
        n += 1
    return n


def _later():
    """A moment after a change: every piece that is named after a part and sits exactly where it sits joins that part (once: a piece the user frees again stays free)."""
    _wait[0] = False
    try:
        sc = bpy.context.scene
        if sc is not None and hasattr(sc, "ddm") and any("." in o.name and o.parent is None for o in sc.objects):
            adopt(sc)
    except (ReferenceError, RuntimeError, AttributeError):
        pass
    return None


@persistent
def changed(scene, depsgraph=None):
    if _wait[0]:
        return
    if depsgraph is not None and not depsgraph.id_type_updated("OBJECT"):
        return
    _wait[0] = True
    bpy.app.timers.register(_later, first_interval=0.05)


class DDM_OT_adopt_pieces(bpy.types.Operator):
    bl_idname = "ddm.adopt_pieces"
    bl_label = "Keep cut-off pieces with their part"
    bl_description = "Pieces cut off a part (their name is the part's name plus a suffix) become children of that part, so the part stays one in the export"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = adopt(context.scene)
        self.report({"INFO"}, "%d piece%s now belong%s to their part." % (n, "" if n == 1 else "s", "s" if n == 1 else "") if n else "No loose pieces found.")
        return {"FINISHED"}


def register():
    bpy.utils.register_class(DDM_OT_adopt_pieces)
    for h in (bpy.app.handlers.depsgraph_update_post,):
        if changed not in h:
            h.append(changed)


def unregister():
    if changed in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(changed)
    bpy.utils.unregister_class(DDM_OT_adopt_pieces)
