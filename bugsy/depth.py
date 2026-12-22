"""AI depth for 3D avatars: Depth Anything V2 (small, Apache-2.0), fully offline.

Two engines, picked automatically:
  * onnxruntime, if installed: runs the original .onnx file (about 1.5 s).
  * Bugsy's own numpy engine (bugsy/tinyonnx.py): runs the converted .npz that
    ships in the `models` folder (about 3-4 s). Works on any Python version,
    including ones onnxruntime does not support yet.

Either way it runs once per picture; the 3D frames are cached afterwards.
"""
import logging
import os
import sys
import threading
import urllib.request

from .config import data_dir

ONNX_URL = ("https://github.com/fabio-sim/Depth-Anything-ONNX/releases/download/"
            "v2.0.0/depth_anything_v2_vits.onnx")
ONNX_NAME = "depth_anything_v2_vits.onnx"
NPZ_NAME = "depth_anything_v2_vits.npz"
SIZE = 518

_model = None
_lock = threading.Lock()
status = {"state": "idle", "progress": 0.0, "error": ""}


def _folders():
    """Where model files may be: the app's own models folder, then %APPDATA%\\Bugsy\\models."""
    out = []
    if getattr(sys, "_MEIPASS", None):                       # inside the PyInstaller .exe
        out.append(os.path.join(sys._MEIPASS, "models"))
    if getattr(sys, "frozen", False):
        out.append(os.path.join(os.path.dirname(sys.executable), "models"))
    out.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models"))
    out.append(os.path.join(data_dir(), "models"))
    return out


def _find(name):
    for folder in _folders():
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path
    return None


def runtime_available():
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def engine():
    """'onnxruntime', 'numpy' or None (no usable model)."""
    if runtime_available() and _find(ONNX_NAME):
        return "onnxruntime"
    if _find(NPZ_NAME):
        return "numpy"
    return None


def ready():
    return engine() is not None


def can_download():
    """Downloading only helps when onnxruntime can run the downloaded .onnx file."""
    return runtime_available() and not _find(ONNX_NAME)


def download(on_done=None):
    """Fetch the .onnx model in a background thread (for onnxruntime). Progress in `status`."""
    if status["state"] == "downloading":
        return

    def run():
        target = os.path.join(data_dir(), "models", ONNX_NAME)
        tmp = target + ".part"
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            status.update(state="downloading", progress=0.0, error="")
            with urllib.request.urlopen(ONNX_URL, timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        status["progress"] = done / total
            os.replace(tmp, target)
            status.update(state="done", progress=1.0)
        except Exception as e:
            logging.exception("Depth model download failed")
            status.update(state="error", error=str(e))
            try:
                os.remove(tmp)
            except OSError:
                pass
        if on_done:
            on_done()

    threading.Thread(target=run, name="depth-download", daemon=True).start()


class _OrtModel:
    def __init__(self, path):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        self.sess = ort.InferenceSession(path, opts, providers=["CPUExecutionProvider"])

    def __call__(self, x):
        return self.sess.run(None, {self.sess.get_inputs()[0].name: x})[0]


class _NumpyModel:
    def __init__(self, path):
        from . import tinyonnx
        self.model = tinyonnx.Model(path)

    def __call__(self, x):
        return self.model.run({self.model.inputs[0]: x})[0]


def _get_model():
    global _model
    with _lock:
        if _model is None:
            kind = engine()
            if kind == "onnxruntime":
                _model = _OrtModel(_find(ONNX_NAME))
            elif kind == "numpy":
                _model = _NumpyModel(_find(NPZ_NAME))
            else:
                raise RuntimeError("No depth model found")
            logging.info("Depth engine: %s", kind)
        return _model


def estimate(img):
    """Relative depth (0 far .. 1 near) for a PIL image, same size as the image."""
    import numpy as np
    from PIL import Image
    model = _get_model()
    rgb = img.convert("RGB").resize((SIZE, SIZE), Image.BICUBIC)
    x = (np.asarray(rgb, np.float32) / 255.0 - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    with _lock:
        out = np.asarray(model(x)).squeeze().astype(np.float32)
    out = (out - out.min()) / max(1e-6, float(out.max() - out.min()))
    d = Image.fromarray(out).resize(img.size, Image.BILINEAR)
    return np.asarray(d, np.float32)
