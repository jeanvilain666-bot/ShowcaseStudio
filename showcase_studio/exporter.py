"""Direct MP4 (PyAV / FFmpeg), GIF, and PNG-sequence video exporter for FreeCAD."""

import os
import shutil
import subprocess
import tempfile
from typing import Callable, Optional

import FreeCAD
import FreeCADGui

try:
    from PySide6 import QtCore
except ImportError:
    from PySide2 import QtCore

try:
    from PIL import Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False

try:
    import av
    HAS_PYAV = True
except Exception:
    HAS_PYAV = False

from .model import ShowcaseProject
from .engine import ShowcaseEngine
from .overlay import composite_frame_overlay


def available_video_backends():
    backends = []
    if HAS_PYAV:
        backends.append("PyAV (Built-in H.264)")
    if shutil.which("ffmpeg"):
        backends.append("FFmpeg CLI")
    if HAS_PIL:
        backends.append("Pillow GIF")
    backends.append("PNG Sequence")
    return backends


def export_video(
    doc,
    view,
    project: ShowcaseProject,
    output_path: str,
    fmt: str = "mp4",
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> str:
    """Render every frame of `project` from FreeCAD's 3D viewport and encode to MP4/GIF/PNG."""
    if doc is None or view is None:
        raise RuntimeError("An active FreeCAD document and 3D view are required to record video.")

    fmt = fmt.lower().strip(".")
    w, h = int(project.width), int(project.height)
    fps = max(1, int(project.fps))
    total = max(2, int(project.total_frames))

    # Ensure even dimensions for H.264 yuv420p
    if fmt == "mp4":
        w = w - (w % 2)
        h = h - (h % 2)

    # Save & apply FreeCAD viewport theme settings (restored in finally!)
    vp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
    orig_grad = vp.GetBool("Gradient", True)
    orig_simp = vp.GetBool("Simple", False)
    orig_bg2  = vp.GetUnsigned("BackgroundColor2", 0x333366FF)
    orig_bg3  = vp.GetUnsigned("BackgroundColor3", 0x9999CCFF)
    orig_cube = vp.GetBool("ShowNaviCube", True)
    orig_cam  = view.getCamera()

    engine = ShowcaseEngine(doc, project)
    engine.capture_snapshot()

    tmp_dir = tempfile.mkdtemp(prefix="showcasestudio_")
    container = None
    stream = None
    gif_frames = []
    png_out_dir = output_path if fmt == "png" else tmp_dir
    if fmt == "png":
        os.makedirs(png_out_dir, exist_ok=True)

    use_pyav = (fmt == "mp4" and HAS_PYAV)
    use_ffmpeg = (fmt == "mp4" and not HAS_PYAV and shutil.which("ffmpeg") is not None)
    if fmt == "mp4" and not (use_pyav or use_ffmpeg):
        raise RuntimeError("Neither PyAV ('av') nor 'ffmpeg' CLI is available for MP4 encoding. Choose GIF or PNG Sequence.")

    cancelled = False
    try:
        if project.bg_theme == "dark_studio":
            vp.SetBool("Gradient", True)
            vp.SetBool("Simple", False)
            vp.SetUnsigned("BackgroundColor2", 0x101520FF)
            vp.SetUnsigned("BackgroundColor3", 0x1E2534FF)
        elif project.bg_theme == "light_studio":
            vp.SetBool("Gradient", True)
            vp.SetBool("Simple", False)
            vp.SetUnsigned("BackgroundColor2", 0xE2E8F0FF)
            vp.SetUnsigned("BackgroundColor3", 0xF8FAFCFF)
        if project.hide_navicube:
            vp.SetBool("ShowNaviCube", False)

        view.setCameraType("Perspective")

        if use_pyav:
            os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
            container = av.open(output_path, mode="w")
            stream = container.add_stream("libx264", rate=fps)
            stream.width = w
            stream.height = h
            stream.pix_fmt = "yuv420p"
            stream.options = {"crf": "18", "preset": "medium"}

        tmp_png = os.path.join(tmp_dir, "_frame.png")

        for f in range(1, total + 1):
            if cancel_check is not None and cancel_check():
                cancelled = True
                break

            cam_pose = engine.apply_frame(f, view=view)
            FreeCADGui.updateGui()
            QtCore.QCoreApplication.processEvents()

            cap_path = os.path.join(png_out_dir, f"frame_{f:04d}.png") if (fmt == "png" or use_ffmpeg) else tmp_png
            view.saveImage(cap_path, w, h, "Current")

            if HAS_PIL:
                img = Image.open(cap_path)
                img = composite_frame_overlay(img, f, project, cam_pose, engine=engine)
                if fmt == "png" or use_ffmpeg:
                    img.save(cap_path, "PNG")
                if use_pyav:
                    av_frame = av.VideoFrame.from_image(img)
                    for pkt in stream.encode(av_frame):
                        container.mux(pkt)
                elif fmt == "gif":
                    # Subsample to ~12 fps for crisp compact GIFs
                    if f % max(1, fps // 12) == 1 or f == total:
                        gif_frames.append(img.convert("P", palette=Image.ADAPTIVE, colors=256))

            if progress_cb is not None:
                progress_cb(f, total, f"Rendering frame {f}/{total}...")

        if not cancelled:
            if use_pyav and container is not None:
                for pkt in stream.encode():
                    container.mux(pkt)
                container.close()
                container = None
            elif use_ffmpeg:
                os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
                cmd = [
                    shutil.which("ffmpeg"), "-y",
                    "-framerate", str(fps),
                    "-i", os.path.join(tmp_dir, "frame_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                    output_path,
                ]
                subprocess.run(cmd, check=True, capture_output=True)
            elif fmt == "gif" and gif_frames:
                os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
                dur_ms = int(1000 / max(1, min(15, fps)))
                gif_frames[0].save(
                    output_path, save_all=True, append_images=gif_frames[1:],
                    duration=dur_ms, loop=0, optimize=True
                )

    finally:
        if container is not None:
            try:
                container.close()
            except Exception:
                pass
        # Always restore CAD document, camera & viewport preferences cleanly!
        engine.restore_snapshot()
        try:
            view.setCamera(orig_cam)
        except Exception:
            pass
        vp.SetBool("Gradient", orig_grad)
        vp.SetBool("Simple", orig_simp)
        vp.SetUnsigned("BackgroundColor2", orig_bg2)
        vp.SetUnsigned("BackgroundColor3", orig_bg3)
        vp.SetBool("ShowNaviCube", orig_cube)
        FreeCADGui.updateGui()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if cancelled:
        return "CANCELLED"
    return output_path
