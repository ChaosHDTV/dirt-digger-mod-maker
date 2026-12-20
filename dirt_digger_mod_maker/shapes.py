# SPDX-License-Identifier: GPL-3.0-or-later
"""Small drawing kit for the templates: boxes, plates, tubes, turned shapes, all in metres, coloured by palette name."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import rules


class Builder:
    def __init__(self, name, paint=None, second=None):
        self.name, self.bm, self.mats = name, bmesh.new(), []
        self.alias = {"Paint": paint or ("Petrol", rules.COLOUR["Petrol"]), "Second": second or ("Silver", rules.COLOUR["Silver"])}

    def mat(self, m):
        n, c = self.alias.get(m) or (m, rules.COLOUR[m])
        if (n, c) not in self.mats:
            self.mats.append((n, c))
        return self.mats.index((n, c))

    def _take(self, b, m, bevel=0.0, seg=2):
        if bevel:
            bmesh.ops.bevel(b, geom=[e for e in b.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .6], offset=bevel, segments=seg, profile=.6, affect="EDGES", clamp_overlap=True)
        i = self.mat(m)
        bmesh.ops.recalc_face_normals(b, faces=b.faces[:])
        me = bpy.data.meshes.new("ddm_tmp")
        b.to_mesh(me)
        b.free()
        had = len(self.bm.faces)
        self.bm.from_mesh(me)
        bpy.data.meshes.remove(me)
        self.bm.faces.ensure_lookup_table()
        for k in range(had, len(self.bm.faces)):             # a mesh without materials forgets the index, so it is set here
            self.bm.faces[k].material_index = i

    def box(self, x0, x1, y0, y1, z0, z1, m, bevel=.008):
        b = bmesh.new()
        bmesh.ops.create_cube(b, size=1, matrix=Matrix.Translation(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)) @ Matrix.Diagonal((abs(x1 - x0), abs(y1 - y0), abs(z1 - z0), 1)))
        self._take(b, m, min(bevel, min(abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)) * .45))

    def prism(self, pts, y0, y1, m, bevel=.006):
        """A side view (x, z) pulled from y0 to y1."""
        b = bmesh.new()
        a, c = [b.verts.new((x, y0, z)) for x, z in pts], [b.verts.new((x, y1, z)) for x, z in pts]
        b.faces.new(a), b.faces.new(c[::-1])
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            b.faces.new((a[i], a[j], c[j], c[i]))
        self._take(b, m, bevel)

    def loft(self, rings, m):
        """Skin over closed rings of points, with both ends shut."""
        b = bmesh.new()
        v = [[b.verts.new(p) for p in r] for r in rings]
        n = len(rings[0])
        for a, c in zip(v, v[1:]):
            for i in range(n):
                b.faces.new((a[i], a[(i + 1) % n], c[(i + 1) % n], c[i]))
        b.faces.new(v[0][::-1]), b.faces.new(v[-1])
        self._take(b, m)

    def cyl(self, p, q, r, m, seg=20, r2=None, bevel=0.0):
        p, q = Vector(p), Vector(q)
        d = q - p
        b = bmesh.new()
        bmesh.ops.create_cone(b, cap_ends=True, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=d.length,
                              matrix=Matrix.Translation((p + q) / 2) @ d.to_track_quat("Z", "Y").to_matrix().to_4x4())
        self._take(b, m, bevel)

    def ball(self, c, r, m, s=(1, 1, 1)):
        b = bmesh.new()
        bmesh.ops.create_uvsphere(b, u_segments=20, v_segments=12, radius=r, matrix=Matrix.Translation(c) @ Matrix.Diagonal((*s, 1)))
        self._take(b, m)

    def tube(self, pts, r, m, seg=10):
        pts = [Vector(p) for p in pts]
        rings = []
        for i, p in enumerate(pts):
            d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            a = d.cross(Vector((0, 0, 1)) if abs(d.z) < .9 else Vector((1, 0, 0))).normalized()
            c = d.cross(a)
            rings.append([p + (a * math.cos(t) + c * math.sin(t)) * r for t in (2 * math.pi * k / seg for k in range(seg))])
        self.loft(rings, m)

    def lathe(self, prof, m, c=(0, 0, 0), seg=40):
        """Turned round the sideways axis: prof = [(y, radius)], a closed outline."""
        b = bmesh.new()
        v = [[b.verts.new((c[0] + r * math.cos(a), c[1] + y, c[2] + r * math.sin(a))) for y, r in prof] for a in (2 * math.pi * k / seg for k in range(seg))]
        n = len(prof)
        for k in range(seg):
            a, d = v[k], v[(k + 1) % seg]
            for i in range(n):
                b.faces.new((a[i], a[(i + 1) % n], d[(i + 1) % n], d[i]))
        self._take(b, m)

    def arch(self, cx, cz, r, a0, a1, y0, y1, t, m, n=14):
        """A mudguard: part of a ring round a wheel, angles in degrees."""
        a = [math.radians(a0 + (a1 - a0) * k / n) for k in range(n + 1)]
        P = [(cx + r * math.cos(q), cz + r * math.sin(q)) for q in a] + [(cx + (r + t) * math.cos(q), cz + (r + t) * math.sin(q)) for q in a[::-1]]
        self.prism(P, y0, y1, m, 0)

    def window(self, axis, at, t, u0, u1, v0, v1, hole, m):
        """A wall with a hole. axis 'x': the wall stands across (u = y); axis 'y': along (u = x); v is height. hole = (u0, u1, v0, v1)."""
        a, b, c, d = hole
        for p in ((u0, a, v0, v1), (b, u1, v0, v1), (a, b, v0, c), (a, b, d, v1)):
            if p[1] - p[0] > 1e-4 and p[3] - p[2] > 1e-4:
                if axis == "x":
                    self.box(at, at + t, p[0], p[1], p[2], p[3], m, 0)
                else:
                    self.box(p[0], p[1], at, at + t, p[2], p[3], m, 0)

    def write(self, me, origin=None):
        from .build import make_material
        if origin is not None:
            self.bm.transform(Matrix.Translation(-Vector(origin)))
        me.materials.clear()
        for n, c in self.mats:
            me.materials.append(make_material(n, c))
        self.bm.to_mesh(me)
        self.bm.free()
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(38))
        me.update()
        return me

    def object(self, scene, origin=(0, 0, 0), parent=None):
        o = bpy.data.objects.new(self.name, self.write(bpy.data.meshes.new(self.name), origin))
        scene.collection.objects.link(o)
        attach(o, parent, Matrix.Translation(origin))
        return o


def world_of(o):
    """World matrix without waiting for Blender to refresh (constraints aren't looked at)."""
    m = o.matrix_basis.copy()
    if o.parent is not None:
        m = world_of(o.parent) @ o.matrix_parent_inverse @ m
    return m


def attach(o, parent, world=None):
    """Hangs an object on another without moving it."""
    w = world if world is not None else o.matrix_world.copy()
    o.parent = parent
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = (world_of(parent).inverted() @ w) if parent is not None else w
