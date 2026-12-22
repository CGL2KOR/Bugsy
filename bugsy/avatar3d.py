"""3D avatars that really turn: made from a picture, or loaded from a 3D model file.

Both kinds become a cloud of coloured, lit surface points. A z-buffered splat
renderer (numpy) draws the cloud from many angles once, at 3x resolution, and
averages down for smooth anti-aliased edges. The frames are cached on disk; the
pet then shows the frame closest to the angle it is facing.

  picture -> AI depth (Depth Anything V2, when downloaded) blended with a soft
             "balloon" shape, so faces, hair and clothes get real relief.
             Turns about +-35 degrees.
  .glb / .gltf / .obj / .ply -> a real model (via trimesh); turns all the way round.
"""
import hashlib
import json
import logging
import math
import os

import numpy as np

from . import depth
from .avatar import BASE_HEIGHT, dimmed, prepare, to_qimage

LIGHT = np.array([-0.45, -0.55, 0.70])        # camera space: from the upper left, in front
LIGHT = LIGHT / np.linalg.norm(LIGHT)
MODEL_EXTS = (".glb", ".gltf", ".obj", ".ply", ".stl", ".off")
CACHE_VERSION = 4


def available(model=False):
    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        if model:
            import trimesh  # noqa: F401
        return True
    except Exception:
        return False


def is_model_file(path):
    return str(path).lower().endswith(MODEL_EXTS)


# ---------------------------------------------------------------------------
# small numpy helpers
# ---------------------------------------------------------------------------
def _box(a, r, axis):
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
    n = c.shape[axis]
    hi = np.take(c, range(2 * r + 1, n), axis=axis)
    lo = np.take(c, range(0, n - 2 * r - 1), axis=axis)
    return (hi - lo) / (2 * r + 1)


def blur(a, r):
    """Approximate Gaussian blur: three box blurs in each direction."""
    a = a.astype(np.float32)
    if r < 1:
        return a
    for _ in range(3):
        a = _box(_box(a, r, 0), r, 1)
    return a


def downsample(rgba, f):
    """Average f x f blocks with premultiplied alpha: smooth, fringe-free edges."""
    h, w = rgba.shape[0] // f * f, rgba.shape[1] // f * f
    a = rgba[:h, :w].astype(np.float32)
    al = a[:, :, 3:4] / 255.0
    pre = np.concatenate([a[:, :, :3] * al, al * 255.0], axis=2)
    pre = pre.reshape(h // f, f, w // f, f, 4).mean(axis=(1, 3))
    alpha = pre[:, :, 3:4]
    rgb = np.where(alpha > 0, pre[:, :, :3] / np.maximum(alpha, 1e-6) * 255.0, 0)
    return np.clip(np.concatenate([rgb, alpha], axis=2), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Picture -> points
# ---------------------------------------------------------------------------
def inflate(mask):
    """Distance to the silhouette edge (pixels), via repeated erosion."""
    from PIL import Image, ImageFilter
    cur = Image.fromarray((mask * 255).astype(np.uint8))
    dist = np.zeros(mask.shape, np.float32)
    for _ in range(600):
        a = np.asarray(cur) > 0
        if not a.any():
            break
        dist += a
        cur = cur.filter(ImageFilter.MinFilter(3))
    return dist


def picture_depth(img, use_ai=True):
    """Height field (pixels toward the viewer) for a cleaned RGBA picture."""
    mask = np.asarray(img.getchannel("A")) >= 128
    dist = inflate(mask)
    r = float(dist.max()) or 1.0
    balloon = np.sqrt(np.clip(dist / r, 0, 1))
    z = balloon * 0.75
    if use_ai and depth.ready():
        try:
            ai = depth.estimate(img)
            vals = ai[mask]
            lo, hi = np.percentile(vals, 2), np.percentile(vals, 98)
            ai = np.clip((ai - lo) / max(1e-6, hi - lo), 0, 1)
            # AI depth gives the relief, the balloon keeps the edges rounded
            z = 0.45 * balloon + 0.75 * ai * np.clip(balloon * 3, 0, 1)
        except Exception:
            logging.exception("AI depth failed; using the balloon shape")
    z = blur(z * r, max(1, int(r * 0.03)))
    return z * mask, mask


def render_heightfield(img, z, mask, yaw_deg, width, height, shade=(0.84, 0.24), rim=0.18):
    """Render a picture + height field turned by yaw, as a continuous surface.

    Turning about the vertical axis keeps every image row on the same output row,
    so each row is drawn as spans between neighbouring pixels: no gaps, any angle.
    A thinner mirrored back layer gives the shape some thickness.
    """
    a = np.asarray(img)
    rows, cols = z.shape
    t = math.radians(yaw_deg)
    c, s = math.cos(t), math.sin(t)
    gy, gx = np.gradient(z)
    xs = (np.arange(cols, dtype=np.float32) - cols / 2)[None, :]
    base = a[:, :, :3].astype(np.float32)

    samples = []
    for layer, zl, sign, tint in ((0, z, 1.0, 1.0), (1, -0.35 * z, -1.0, 0.7)):
        X = xs * c + zl * s + width / 2
        Z = -xs * s + zl * c
        nx, ny, nz = -gx * sign, -gy * sign, np.full_like(z, sign)
        norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
        rnx, rnz = (nx * c + nz * s) / norm, (-nx * s + nz * c) / norm
        rny = ny / norm
        lam = np.clip(rnx * LIGHT[0] + rny * LIGHT[1] + rnz * LIGHT[2], 0, 1)
        light = (shade[0] + shade[1] * lam) * tint
        spec = lam ** 24 * 0.16
        rim_l = (1 - np.clip(np.abs(rnz), 0, 1)) ** 3 * rim
        shaded = (base * light[:, :, None] + 255 * spec[:, :, None]
                  + np.array([150, 190, 255], np.float32) * rim_l[:, :, None])

        seg = mask[:, :-1] & mask[:, 1:]
        r, i = np.nonzero(seg)
        u0, u1 = X[r, i], X[r, i + 1]
        z0, z1 = Z[r, i], Z[r, i + 1]
        lo = np.floor(np.minimum(u0, u1) + 0.5).astype(np.int64)
        hi = np.floor(np.maximum(u0, u1) + 0.5).astype(np.int64)
        n = hi - lo + 1
        sid = np.repeat(np.arange(len(lo)), n)
        off = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
        u = lo[sid] + off
        du = (u1 - u0)[sid]
        tt = np.clip(np.where(np.abs(du) > 1e-6, (u - u0[sid]) / np.where(np.abs(du) > 1e-6, du, 1), 0), 0, 1)
        zz = z0[sid] + (z1 - z0)[sid] * tt
        c0, c1 = shaded[r, i], shaded[r, i + 1]
        rgb = c0[sid] + (c1 - c0)[sid] * tt[:, None]
        samples.append((r[sid], u, zz, rgb))

    row = np.concatenate([x[0] for x in samples])
    u = np.concatenate([x[1] for x in samples])
    zz = np.concatenate([x[2] for x in samples])
    rgb = np.concatenate([x[3] for x in samples])
    ok = (u >= 0) & (u < width) & (row < height)
    lin = row[ok] * width + u[ok]
    order = np.lexsort((zz[ok], lin))
    ls = lin[order]
    last = np.r_[ls[1:] != ls[:-1], True]
    out = np.zeros((height, width, 4), np.uint8)
    flat = out.reshape(-1, 4)
    flat[ls[last], :3] = np.clip(rgb[ok][order[last]], 0, 255).astype(np.uint8)
    flat[ls[last], 3] = 255
    return out


def picture_points(img, use_ai=True):
    """Points (x right, y down, z toward viewer), colours 0..255, normals."""
    a = np.asarray(img)
    z, mask = picture_depth(img, use_ai)
    gy, gx = np.gradient(z)
    ys, xs = np.nonzero(mask)
    cx = img.width / 2
    front = np.stack([xs - cx, ys, z[ys, xs]], 1).astype(np.float32)
    back = front * np.array([1, 1, -0.35], np.float32)   # so turning never shows a hollow
    nf = np.stack([-gx[ys, xs], -gy[ys, xs], np.ones(len(xs))], 1)
    nb = nf * np.array([1, 1, -1])
    pts = np.concatenate([front, back])
    nrm = np.concatenate([nf, nb]).astype(np.float32)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-6
    col = a[ys, xs, :3].astype(np.float32)
    return pts, np.concatenate([col, col * 0.75]), nrm


# ---------------------------------------------------------------------------
# Model file -> points
# ---------------------------------------------------------------------------
def _surface_colors(mesh, points, faces):
    import trimesh
    vis = mesh.visual
    kind = getattr(vis, "kind", None)
    try:
        if kind == "texture" and getattr(vis, "uv", None) is not None:
            mat = vis.material
            tex = getattr(mat, "baseColorTexture", None) or getattr(mat, "image", None)
            factor = getattr(mat, "baseColorFactor", None)
            f = np.ones(3, np.float32)
            if factor is not None:
                f = np.asarray(factor, np.float32)[:3]
                f = f / 255.0 if f.max() > 1.0 else f
            if tex is not None:
                bary = trimesh.triangles.points_to_barycentric(mesh.triangles[faces], points)
                uv = (vis.uv[mesh.faces[faces]] * bary[:, :, None]).sum(1)
                arr = np.asarray(tex.convert("RGB"))
                h, w = arr.shape[:2]
                px = ((uv[:, 0] % 1.0) * (w - 1)).astype(int)
                py = ((1.0 - (uv[:, 1] % 1.0)) * (h - 1)).astype(int)
                return arr[py, px].astype(np.float32) * f
            return np.tile(f * 255.0, (len(points), 1))
        if kind == "vertex":
            bary = trimesh.triangles.points_to_barycentric(mesh.triangles[faces], points)
            vc = np.asarray(vis.vertex_colors, np.float32)[:, :3]
            return (vc[mesh.faces[faces]] * bary[:, :, None]).sum(1)
        if kind == "face":
            return np.asarray(vis.face_colors, np.float32)[faces][:, :3]
    except Exception:
        logging.exception("Could not read model colours")
    return np.full((len(points), 3), 200.0, np.float32)


def model_points(path, height_px, front_yaw=0, density=4.0, max_points=700000):
    """Sample a model's surface, `height_px` tall. glTF: +Y up, front looks along +Z."""
    import trimesh
    loaded = trimesh.load(path, force="scene")
    meshes = [m for m in loaded.dump() if hasattr(m, "faces") and len(m.faces)]
    if not meshes:
        raise ValueError("No surfaces found in that model")
    lo = np.min([m.bounds[0] for m in meshes], axis=0)
    hi = np.max([m.bounds[1] for m in meshes], axis=0)
    k = height_px / max(1e-9, float(hi[1] - lo[1]))
    total = sum(m.area for m in meshes) or 1.0
    count = int(min(max_points, total * k * k * density))
    pts, cols, nrms = [], [], []
    for m in meshes:
        p, fi = trimesh.sample.sample_surface(m, max(300, int(count * m.area / total)))
        pts.append(p)
        nrms.append(m.face_normals[fi])
        cols.append(_surface_colors(m, p, fi))
    p = np.concatenate(pts).astype(np.float32)
    n = np.concatenate(nrms).astype(np.float32)
    c = np.concatenate(cols).astype(np.float32)
    if front_yaw:
        t = math.radians(front_yaw)
        rot = np.array([[math.cos(t), 0, math.sin(t)], [0, 1, 0],
                        [-math.sin(t), 0, math.cos(t)]], np.float32)
        p, n = p @ rot.T, n @ rot.T
    p[:, 1] *= -1           # to picture convention: y down
    n[:, 1] *= -1
    lo, hi = p.min(0), p.max(0)
    p[:, 0] -= (lo[0] + hi[0]) / 2
    p[:, 2] -= (lo[2] + hi[2]) / 2
    p[:, 1] -= lo[1]
    return p * k, c, n


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------
def _fill_holes(rgba, passes=3):
    for _ in range(passes):
        a = rgba[:, :, 3] > 0
        h, w = a.shape
        pad = np.pad(a, 1)
        cpad = np.pad(rgba[:, :, :3].astype(np.float32), ((1, 1), (1, 1), (0, 0)))
        cnt = np.zeros(a.shape, np.int32)
        acc = np.zeros(a.shape + (3,), np.float32)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                if dy == 1 and dx == 1:
                    continue
                n = pad[dy:dy + h, dx:dx + w]
                cnt += n
                acc += cpad[dy:dy + h, dx:dx + w] * n[:, :, None]
        hole = (~a) & (cnt >= 4)
        if not hole.any():
            break
        rgba[hole, :3] = (acc[hole] / cnt[hole][:, None]).astype(np.uint8)
        rgba[hole, 3] = 255
    return rgba


def render(points, colors, normals, yaw_deg, scale, width, height, shade=(0.78, 0.30),
           rim=0.0):
    """Orthographic view turned by yaw (positive = the front turns to the right)."""
    t = math.radians(yaw_deg)
    c, s = math.cos(t), math.sin(t)
    x = points[:, 0] * c + points[:, 2] * s
    z = -points[:, 0] * s + points[:, 2] * c
    u = np.round(x * scale + width / 2).astype(np.int64)
    v = np.round(points[:, 1] * scale).astype(np.int64)
    ok = (u >= 0) & (u < width) & (v >= 0) & (v < height)
    idx = np.nonzero(ok)[0]
    lin = v[ok] * width + u[ok]
    order = np.lexsort((z[ok], lin))            # per pixel, nearest point last
    ls = lin[order]
    last = np.r_[ls[1:] != ls[:-1], True]
    src = idx[order[last]]

    nx = normals[src, 0] * c + normals[src, 2] * s
    nz = -normals[src, 0] * s + normals[src, 2] * c
    ny = normals[src, 1]
    lam = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0, 1)
    light = shade[0] + shade[1] * lam
    # a little specular and a cool rim light make it read as 3D
    spec = np.clip(lam, 0, 1) ** 24 * 0.18
    rim_l = (1 - np.clip(np.abs(nz), 0, 1)) ** 3 * rim
    rgb = colors[src] * light[:, None] + 255 * spec[:, None] + np.array([150, 190, 255]) * rim_l[:, None]

    out = np.zeros((height, width, 4), np.uint8)
    flat = out.reshape(-1, 4)
    flat[ls[last], :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    flat[ls[last], 3] = 255
    return _fill_holes(out)


# ---------------------------------------------------------------------------
# Sprite
# ---------------------------------------------------------------------------
def _cache_dir(path, scale, remove_bg, front_yaw, ai):
    from .config import data_dir
    st = os.stat(path)
    raw = (f"{CACHE_VERSION}|{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}|"
           f"{scale}|{remove_bg}|{front_yaw}|{ai}")
    return os.path.join(data_dir(), "cache", hashlib.sha1(raw.encode()).hexdigest()[:16])


class TurningSprite:
    """Pre-rendered turn-table frames. Build it in a worker thread; pixmap() in the UI thread."""
    turns = True
    SS = 3          # supersampling factor

    def __init__(self, path, scale=1.0, remove_bg=True, front_yaw=0, use_ai=True):
        self.scale = scale
        self.is_model = is_model_file(path)
        ai = bool(use_ai and not self.is_model and depth.ready())
        cache = None
        try:
            cache = _cache_dir(path, scale, remove_bg, front_yaw, ai)
            if self._load_cache(cache):
                self._finish()
                return
        except Exception:
            logging.exception("Avatar cache unreadable; rebuilding")
        self._build(path, scale, remove_bg, front_yaw, ai)
        self._finish()
        if cache:
            try:
                self._save_cache(cache)
            except Exception:
                logging.exception("Could not write avatar cache")

    def _build(self, path, scale, remove_bg, front_yaw, ai):
        from PIL import Image
        target_h = int(BASE_HEIGHT * scale * (1.1 if self.is_model else 1.0))
        ss = self.SS if not self.is_model else 2
        if self.is_model:
            pts, cols, nrm = model_points(path, target_h * ss - 2, front_yaw=front_yaw)
            self.angles = list(range(-180, 180, 10))
            self.walk_yaw, self.look_yaw = 70, 35
            shade, rim = (0.50, 0.62), 0.25
        else:
            img = prepare(path, target_h * ss, remove_bg, soft=False)
            z, mask = picture_depth(img, ai)
            self.angles = list(range(-35, 36, 5))
            self.walk_yaw, self.look_yaw = 32, 22
            t = math.radians(max(self.angles))
            xs = np.abs(np.arange(img.width) - img.width / 2)[None, :]
            radius = float((xs * math.cos(t) + z * math.sin(t))[mask].max())
            fw = (int(math.ceil(radius * 2)) + 4 * ss) // ss * ss + ss
            fh = (img.height + 2 * ss) // ss * ss + ss
            self.frames = {}
            for a in self.angles:
                big = render_heightfield(img, z, mask, a, fw, fh)
                self.frames[a] = Image.fromarray(downsample(big, ss), "RGBA")
            self.iw, self.ih = fw // ss, fh // ss
            return

        radius = float(np.sqrt(pts[:, 0] ** 2 + pts[:, 2] ** 2).max())
        fw = (int(math.ceil(radius * 2)) + 4 * ss) // ss * ss + ss
        fh = (int(math.ceil(float(pts[:, 1].max()))) + 2 * ss) // ss * ss + ss
        self.frames = {}
        for a in self.angles:
            big = render(pts, cols, nrm, a, 1.0, fw, fh, shade, rim)
            self.frames[a] = Image.fromarray(downsample(big, ss), "RGBA")
        self.iw, self.ih = fw // ss, fh // ss

    def _finish(self):
        s = self.scale
        self.foot = int(10 * s)
        self.W = int(self.iw * 1.3) + int(24 * s)
        self.H = self.ih + int(46 * s) + self.foot
        self._pix = {}

    def _save_cache(self, folder):
        os.makedirs(folder, exist_ok=True)
        for a, im in self.frames.items():
            im.save(os.path.join(folder, f"{a}.png"))
        meta = {"angles": self.angles, "iw": self.iw, "ih": self.ih, "walk_yaw": self.walk_yaw,
                "look_yaw": self.look_yaw, "is_model": self.is_model}
        with open(os.path.join(folder, "meta.json"), "w") as f:
            json.dump(meta, f)

    def _load_cache(self, folder):
        meta_path = os.path.join(folder, "meta.json")
        if not os.path.exists(meta_path):
            return False
        from PIL import Image
        with open(meta_path) as f:
            meta = json.load(f)
        self.angles = meta["angles"]
        self.iw, self.ih = meta["iw"], meta["ih"]
        self.walk_yaw, self.look_yaw = meta["walk_yaw"], meta["look_yaw"]
        self.is_model = meta["is_model"]
        self.frames = {}
        for a in self.angles:
            with Image.open(os.path.join(folder, f"{a}.png")) as im:
                self.frames[a] = im.convert("RGBA")
        return True

    def nearest(self, yaw):
        if self.is_model:
            yaw = (yaw + 180) % 360 - 180
            return min(self.angles, key=lambda a: min(abs(a - yaw), 360 - abs(a - yaw)))
        yaw = max(self.angles[0], min(self.angles[-1], yaw))
        return min(self.angles, key=lambda a: abs(a - yaw))

    def pixmap(self, yaw=0.0, dim=False, flip=False):
        a = self.nearest(yaw)
        key = (a, dim)
        if key not in self._pix:
            from PySide6.QtGui import QPixmap
            im = dimmed(self.frames[a]) if dim else self.frames[a]
            self._pix[key] = QPixmap.fromImage(to_qimage(im))
        return self._pix[key]

    def preview_frames(self):
        """Frames for a turn-table preview: there and back again."""
        order = self.angles if self.is_model else self.angles + self.angles[-2:0:-1]
        return [self.frames[a] for a in order]


def default_pack_folder():
    """The robot that ships with Bugsy: pre-rendered turn-table frames."""
    import sys
    folders = []
    if getattr(sys, "_MEIPASS", None):
        folders.append(os.path.join(sys._MEIPASS, "models", "default_avatar"))
    folders.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "models", "default_avatar"))
    for f in folders:
        if os.path.exists(os.path.join(f, "meta.json")):
            return f
    return None


def load_pack(folder, scale=1.0):
    """A TurningSprite from pre-rendered frames, resized for this scale. Fast: no 3D work."""
    from PIL import Image
    with open(os.path.join(folder, "meta.json")) as f:
        meta = json.load(f)
    sp = TurningSprite.__new__(TurningSprite)
    sp.scale = scale
    sp.is_model = meta["is_model"]
    sp.angles = meta["angles"]
    sp.walk_yaw, sp.look_yaw = meta["walk_yaw"], meta["look_yaw"]
    target_h = max(20, int(BASE_HEIGHT * scale * 1.1))
    k = target_h / meta["ih"]
    sp.iw, sp.ih = max(1, int(round(meta["iw"] * k))), target_h
    sp.frames = {}
    for a in sp.angles:
        with Image.open(os.path.join(folder, f"{a}.png")) as im:
            sp.frames[a] = im.convert("RGBA").resize((sp.iw, sp.ih), Image.LANCZOS)
    sp._finish()
    return sp


def icon_pixmap(size=64):
    """App icon: the default robot's front view (falls back to the bug)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    folder = default_pack_folder()
    if folder:
        pm = QPixmap(os.path.join(folder, "0.png"))
        if not pm.isNull():
            return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    from .renderer import bug_icon
    return bug_icon(size)
