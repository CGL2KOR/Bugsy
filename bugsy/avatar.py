"""Turn any picture into a desktop avatar (needs Pillow).

The plain background is removed by flood-filling from the corners, then the edge
is feathered by a pixel so the avatar blends smoothly into the desktop.
"""
BASE_HEIGHT = 120


def available():
    try:
        import PIL  # noqa: F401
        return True
    except Exception:
        return False


def remove_background(img, threshold=48):
    """Clear the background colour connected to the corners. img: RGBA, changed in place."""
    from PIL import ImageDraw
    w, h = img.size
    for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if img.getpixel(corner)[3] > 0:
            ImageDraw.floodfill(img, corner, (0, 0, 0, 0), thresh=threshold)
    return img


def soften_edges(img):
    """Shave the 1-px fringe left by background removal and feather the edge."""
    from PIL import ImageFilter
    a = img.getchannel("A")
    a = a.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    img.putalpha(a)
    return img


def harden_alpha(img, cutoff=128):
    a = img.getchannel("A").point(lambda v: 255 if v >= cutoff else 0)
    img.putalpha(a)
    return img


def prepare(path, height, remove_bg=True, soft=True):
    """Load, clean, trim and resize. Returns an RGBA image `height` pixels tall."""
    from PIL import Image, ImageOps
    img = Image.open(path)
    img = ImageOps.exif_transpose(img).convert("RGBA")
    img.thumbnail((1600, 1600))
    if remove_bg:
        remove_background(img)
        if soft:
            soften_edges(img)
    box = img.getchannel("A").getbbox()
    if box:
        img = img.crop(box)
    width = max(1, min(int(img.width * height / img.height), height * 2))
    return img.resize((width, height), Image.LANCZOS)


def to_qimage(img):
    from PySide6.QtGui import QImage
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    return QImage(data, img.width, img.height, img.width * 4, QImage.Format_RGBA8888).copy()


def dimmed(img, factor=0.6):
    from PIL import Image
    r, g, b, a = img.split()
    r, g, b = (ch.point(lambda v: int(v * factor)) for ch in (r, g, b))
    return Image.merge("RGBA", (r, g, b, a))


class FlatSprite:
    """A picture avatar. It mirrors to face its walking direction."""
    turns = False

    def __init__(self, path, scale=1.0, remove_bg=True):
        self.scale = scale
        # keep 2x the pixels so it stays sharp when squashed and rotated
        self.img = prepare(path, int(BASE_HEIGHT * scale * 2), remove_bg)
        self.iw, self.ih = self.img.width // 2, self.img.height // 2
        self._finish()

    def _finish(self):
        s = self.scale
        self.foot = int(10 * s)
        self.W = int(self.iw * 1.35) + int(24 * s)
        self.H = self.ih + int(46 * s) + self.foot
        self._pix = {}

    def pixmap(self, yaw=0.0, dim=False, flip=False):
        key = (flip, dim)
        if key not in self._pix:
            from PIL import ImageOps
            from PySide6.QtGui import QPixmap
            im = ImageOps.mirror(self.img) if flip else self.img
            if dim:
                im = dimmed(im)
            self._pix[key] = QPixmap.fromImage(to_qimage(im))
        return self._pix[key]

    def preview_frames(self):
        return [self.img]
