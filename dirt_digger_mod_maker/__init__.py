# SPDX-License-Identifier: GPL-3.0-or-later
"""Dirt Digger Mod Maker: build, rig, test and export vehicles, paint and building blocks for the game Dirt Digger inside Blender."""


def modules():
    from . import adopt, axles, belt, engine, kit9, baking, blockedit, blocks, cut, groups, lighter, live, livery, make, moving, lightview, oldfile, ops, overlay, pages, panel, picview, playtest, points, props, shelf, stretch, ui, view
    return (props, oldfile, engine, kit9, view, adopt, ops, belt, groups, blockedit, make, axles, cut, shelf, lighter, stretch, points, pages, playtest, livery, blocks, baking, ui, panel, overlay, picview, lightview, moving, live)


def register():
    for m in modules():
        m.register()


def unregister():
    for m in reversed(modules()):
        m.unregister()
