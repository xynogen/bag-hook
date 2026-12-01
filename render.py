"""Render the exported STL to PNG with a flat-shaded software rasteriser.

No third-party packages: binary STL in, PNG out.
Run `python3 render.py [file.stl] [elevation_degrees]`; the PNG lands next to the STL.
"""

import math
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H = 1400, 1050
SS = 2  # Supersampling factor for antialiasing.
YAW = math.radians(38)
ELEVATION = math.radians(float(sys.argv[2]) if len(sys.argv) > 2 else 19)
COLOR = (0.36, 0.55, 0.78)  # Filament blue.
EDGE = (0.08, 0.10, 0.14)
BACKGROUND = (0.97, 0.97, 0.98)
CREASE = math.radians(20)  # Face angle that draws an edge.
SHADOW = 0.45  # Darkening inside cast shadows.
SHADOW_STEPS = (0.5, 1.0, 1.6, 2.4, 3.4, 4.6, 6.0, 8.0, 10.0)  # Millimetres toward the light.
LIGHT = (-0.45, -0.72, 0.53)  # Camera space: upper left, towards viewer.


def read_stl(path):
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 80)[0]
    tris = []
    for i in range(count):
        v = struct.unpack_from("<12f", data, 84 + 50 * i)
        tris.append((v[3:6], v[6:9], v[9:12]))
    return tris


def _normal(t):
    u = [t[1][k] - t[0][k] for k in range(3)]
    v = [t[2][k] - t[0][k] for k in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    m = math.sqrt(sum(c * c for c in n)) or 1.0
    return tuple(c / m for c in n)


def creases(tris):
    """Edges between faces that meet at more than CREASE, plus open boundaries."""
    faces = {}
    for t in tris:
        n = _normal(t)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            key = tuple(sorted((tuple(round(c, 4) for c in t[a]), tuple(round(c, 4) for c in t[b]))))
            faces.setdefault(key, []).append(n)
    out = []
    for (p, q), normals in faces.items():
        if len(normals) != 2 or normals[0][0] * normals[1][0] + normals[0][1] * normals[1][1] + normals[0][2] * normals[1][2] < math.cos(CREASE):
            out.append((p, q))
    return out


def render(tris):
    cy, sy = math.cos(YAW), math.sin(YAW)
    a = math.pi / 2 - ELEVATION
    ca, sa = math.cos(a), math.sin(a)

    def project(p):
        x1 = cy * p[0] - sy * p[1]
        y1 = sy * p[0] + cy * p[1]
        return x1, y1 * ca - p[2] * sa, y1 * sa + p[2] * ca

    def rotate(n):
        x1 = cy * n[0] - sy * n[1]
        y1 = sy * n[0] + cy * n[1]
        return x1, y1 * ca - n[2] * sa, y1 * sa + n[2] * ca

    pts = [project(v) for t in tris for v in t]
    xs = [p[0] for p in pts]
    ups = [p[2] for p in pts]
    scale = 0.86 * min(W * SS / (max(xs) - min(xs)), H * SS / (max(ups) - min(ups)))
    cx, cu = (max(xs) + min(xs)) / 2, (max(ups) + min(ups)) / 2
    w, h = W * SS, H * SS

    def to_screen(p):
        return (p[0] - cx) * scale + w / 2, (cu - p[2]) * scale + h / 2

    zbuf = [float("inf")] * (w * h)
    bg = bytes(int(255 * c) for c in BACKGROUND)
    img = bytearray(bg * (w * h))

    light = (-0.45, -0.72, 0.53)  # Camera space: upper left, towards viewer.
    for t in tris:
        a2, b2, c2 = (project(v) for v in t)
        n = rotate(_normal(t))
        if n[1] > 0:
            n = (-n[0], -n[1], -n[2])
        lambert = max(0.0, n[0] * light[0] + n[1] * light[1] + n[2] * light[2])
        rgb = bytes(min(255, int(255 * ch * (0.34 + 0.66 * lambert))) for ch in COLOR)

        sx = [to_screen(p)[0] for p in (a2, b2, c2)]
        sy2 = [to_screen(p)[1] for p in (a2, b2, c2)]
        zs = [p[1] for p in (a2, b2, c2)]
        x0, x1 = max(0, int(min(sx))), min(w - 1, int(max(sx)) + 1)
        y0, y1 = max(0, int(min(sy2))), min(h - 1, int(max(sy2)) + 1)
        area = (sx[1] - sx[0]) * (sy2[2] - sy2[0]) - (sx[2] - sx[0]) * (sy2[1] - sy2[0])
        if abs(area) < 1e-12:
            continue
        inv = 1.0 / area
        for y in range(y0, y1 + 1):
            py = y + 0.5
            row = y * w
            for x in range(x0, x1 + 1):
                px = x + 0.5
                w0 = ((sx[1] - px) * (sy2[2] - py) - (sx[2] - px) * (sy2[1] - py)) * inv
                if w0 < 0:
                    continue
                w1 = ((sx[2] - px) * (sy2[0] - py) - (sx[0] - px) * (sy2[2] - py)) * inv
                if w1 < 0:
                    continue
                w2 = 1.0 - w0 - w1
                if w2 < 0:
                    continue
                z = w0 * zs[0] + w1 * zs[1] + w2 * zs[2]
                i = row + x
                if z < zbuf[i]:
                    zbuf[i] = z
                    img[3 * i:3 * i + 3] = rgb

    edge = bytes(int(255 * c) for c in EDGE)
    for p, q in creases(tris):
        p0, p1 = project(p), project(q)
        (x0, y0), (x1, y1) = to_screen(p0), to_screen(p1)
        steps = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for s in range(steps + 1):
            f = s / steps
            x, y = int(x0 + (x1 - x0) * f), int(y0 + (y1 - y0) * f)
            if not (0 <= x < w and 0 <= y < h):
                continue
            i = y * w + x
            if p0[1] + (p1[1] - p0[1]) * f < zbuf[i] + 0.25:  # Depth bias keeps hidden edges out.
                img[3 * i:3 * i + 3] = edge
    return img, zbuf, 1.0 / scale


def downscale(img, zbuf, mm_per_px):
    """Box filter to final size, then darken crevices from the depth buffer."""
    w = W * SS
    out = bytearray(W * H * 3)
    depth = [float("inf")] * (W * H)
    n = SS * SS
    for y in range(H):
        for x in range(W):
            r = g = b = 0
            d = float("inf")
            for dy in range(SS):
                for dx in range(SS):
                    si = (y * SS + dy) * w + x * SS + dx
                    i = 3 * si
                    r += img[i]
                    g += img[i + 1]
                    b += img[i + 2]
                    d = min(d, zbuf[si])
            o = y * W + x
            depth[o] = d
            out[3 * o], out[3 * o + 1], out[3 * o + 2] = r // n, g // n, b // n

    # Shadow rays: march toward the light in screen space; anything closer occludes.
    px_per_mm = 1.0 / mm_per_px
    for y in range(H):
        for x in range(W):
            o = y * W + x
            d = depth[o]
            if d == float("inf"):
                continue
            for t in SHADOW_STEPS:
                nx = int(x - LIGHT[0] * px_per_mm * t)
                ny = int(y - LIGHT[2] * px_per_mm * t)
                if not (0 <= nx < W and 0 <= ny < H):
                    break
                if depth[ny * W + nx] < d + LIGHT[1] * px_per_mm * t - 0.1:
                    i = 3 * o
                    out[i] = int(out[i] * SHADOW)
                    out[i + 1] = int(out[i + 1] * SHADOW)
                    out[i + 2] = int(out[i + 2] * SHADOW)
                    break
    return out


def write_png(path, pixels):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\x00" + pixels[3 * y * W:3 * (y + 1) * W] for y in range(H))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 6))
        + chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "out" / "bag-hook-S-assembly.stl"
    dst = src.with_suffix(".png")
    tris = read_stl(src)
    assert tris, "empty STL"
    img, zbuf, mm_per_px = render(tris)
    write_png(dst, downscale(img, zbuf, mm_per_px))
    print(f"{dst.name}: {W}x{H}, {len(tris)} triangles")
