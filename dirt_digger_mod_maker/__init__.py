# SPDX-License-Identifier: GPL-3.0-or-later
"""Dirt Digger Mod Maker: build, rig, test and export vehicles, paint and building blocks for the game Dirt Digger inside Blender."""


def modules():
    from . import axles, blocks, cut, lighter, live, livery, make, moving, ops, overlay, panel, playtest, points, props, shelf, stretch, ui, view
    return (props, view, ops, make, axles, cut, shelf, lighter, stretch, points, playtest, livery, blocks, ui, panel, overlay, moving, live)


def register():
    for m in modules():
        m.register()


def unregister():
    for m in reversed(modules()):
        m.unregister()
