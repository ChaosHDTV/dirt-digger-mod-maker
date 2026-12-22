# SPDX-License-Identifier: GPL-3.0-or-later
"""Files saved with 1.13.1 or older. A .blend keeps a part's job as a number, and 1.14 put the support leg in the middle of the list, so every later job came out as its neighbour
(wheels as tailgates, hinges as cylinder parts). Such a file is recognised by jobs no part can have, and every job goes back to what it was. Files saved from now on carry a mark."""
import bpy
from bpy.app.handlers import persistent

from . import props

MARK = "ddm_roles"                                            # on the scene: the numbers are the ones since 1.14
NOW = [r[0] for r in props.ROLES]
OLD = [n for n in NOW[:NOW.index("HELPER") + 1] if n != "JACKLEG"]      # the list up to 1.13.1
SURE = 1797805275                                             # a part kept before 1.13.1 came out was surely kept with the old list


def shifted(obs, mod="VEHICLE"):
    """Whether these parts' jobs are old numbers."""
    n = {}
    for o in obs:
        k = o.ddm.role, o.type == "EMPTY"
        n[k] = n.get(k, 0) + 1
    count = lambda r: n.get((r, True), 0) + n.get((r, False), 0)
    if n.get(("RAMOWN", True)):                                # a hinge that came out as a cylinder's model
        return True
    if mod == "VEHICLE" and count("WHEEL") == 0 and count("GATE") > 1:      # wheels that came out as tailgates
        return True
    if mod == "BLOCKS" and n.get(("TIE", False)) and not count("PIECE"):
        return True
    return mod == "PAINT" and (count("PIECE") > 0 or count("STICKER") > 0 and not count("SHOWN"))      # stickers as building blocks, or the shown vehicle as stickers


def back(obs):
    """Every job as it was. Returns how many changed."""
    c = 0
    for o in obs:
        k = NOW.index(o.ddm.role)
        if k < len(OLD) and OLD[k] != o.ddm.role:
            o.ddm.role = OLD[k]
            c += 1
    return c


def repair(scene):
    if scene.get(MARK) or not scene.ddm.active:
        return 0
    obs = list(scene.objects)
    c = back(obs) if shifted(obs, scene.ddm.mod) else 0
    if c:
        print("Dirt Digger Mod Maker: \"%s\" was saved with an older version, %d parts got their job back" % (scene.name, c))
    scene[MARK] = 2
    return c


@persistent
def _load_post(*a):
    for sc in bpy.data.scenes:
        if hasattr(sc, "ddm"):
            repair(sc)


@persistent
def _save_pre(*a):
    for sc in bpy.data.scenes:
        if hasattr(sc, "ddm") and sc.ddm.active:
            sc[MARK] = 2


HANDLERS = (("load_post", _load_post), ("save_pre", _save_pre))


def register():
    for n, f in HANDLERS:
        if f not in getattr(bpy.app.handlers, n):
            getattr(bpy.app.handlers, n).append(f)


def unregister():
    for n, f in HANDLERS:
        if f in getattr(bpy.app.handlers, n):
            getattr(bpy.app.handlers, n).remove(f)
