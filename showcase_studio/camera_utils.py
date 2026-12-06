"""Pure OpenInventor camera utilities (zero pivy SWIG dependency) + 3D->2D projection."""

import math
import re
from typing import List, Tuple, Optional
import FreeCAD

V = FreeCAD.Vector


def apply_easing(t: float, mode: str = "smooth") -> float:
    t = max(0.0, min(1.0, t))
    if mode == "linear":
        return t
    if mode == "ease_in":
        return t * t * t
    if mode == "ease_out":
        u = 1.0 - t
        return 1.0 - u * u * u
    # Default: quintic smootherstep (zero velocity & acceleration at keyframes!)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def camera_basis(eye: FreeCAD.Vector, target: FreeCAD.Vector, up: FreeCAD.Vector = None):
    if up is None:
        up = V(0, 0, 1)
    diff = eye - target
    if diff.Length < 1e-6:
        diff = V(0, -100, 50)
    z_ax = diff.normalize()
    if abs(z_ax.dot(up)) > 0.995:
        up = V(0, 1, 0)
    x_ax = up.cross(z_ax).normalize()
    y_ax = z_ax.cross(x_ax).normalize()
    return x_ax, y_ax, z_ax


def read_view_camera(view) -> Tuple[List[float], List[float], float]:
    """Read current FreeCAD 3D viewport camera as (eye, target, fov_deg) from OpenInventor string."""
    cam_str = view.getCamera()
    pos_m = re.search(r"position\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", cam_str)
    ori_m = re.search(r"orientation\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", cam_str)
    foc_m = re.search(r"focalDistance\s+([-+0-9.eE]+)", cam_str)
    ang_m = re.search(r"heightAngle\s+([-+0-9.eE]+)", cam_str)

    if pos_m:
        eye = V(float(pos_m.group(1)), float(pos_m.group(2)), float(pos_m.group(3)))
    else:
        eye = V(0, -1000, 500)

    focal = float(foc_m.group(1)) if foc_m else 1000.0
    if focal < 1.0:
        focal = 500.0

    if ori_m:
        ax = V(float(ori_m.group(1)), float(ori_m.group(2)), float(ori_m.group(3)))
        ang_rad = float(ori_m.group(4))
        rot = FreeCAD.Rotation(ax, math.degrees(ang_rad))
        # OpenInventor camera looks down local -Z
        view_dir = rot.multVec(V(0, 0, -1))
    else:
        view_dir = (V(0, 0, 0) - eye).normalize()

    target = eye + view_dir * focal
    fov_deg = math.degrees(float(ang_m.group(1))) if ang_m else 38.0
    fov_deg = max(10.0, min(90.0, fov_deg))
    return (
        [round(eye.x, 2), round(eye.y, 2), round(eye.z, 2)],
        [round(target.x, 2), round(target.y, 2), round(target.z, 2)],
        round(fov_deg, 2),
    )


def set_view_camera(view, eye_xyz, target_xyz, fov_deg: float = 38.0, up=None):
    """Apply an exact perspective camera pose to FreeCAD's 3D view via OpenInventor syntax."""
    eye = V(*eye_xyz)
    tgt = V(*target_xyz)
    x_ax, y_ax, z_ax = camera_basis(eye, tgt, up)
    m = FreeCAD.Matrix(
        x_ax.x, y_ax.x, z_ax.x, 0,
        x_ax.y, y_ax.y, z_ax.y, 0,
        x_ax.z, y_ax.z, z_ax.z, 0,
        0, 0, 0, 1,
    )
    rot = FreeCAD.Rotation(m)
    ax, ang = rot.Axis, rot.Angle
    dist = max(5.0, (eye - tgt).Length)
    fov_rad = math.radians(max(10.0, min(90.0, fov_deg)))
    cam_str = (
        "#Inventor V2.1 ascii\n"
        "PerspectiveCamera {\n"
        f"  position {eye.x:.3f} {eye.y:.3f} {eye.z:.3f}\n"
        f"  orientation {ax.x:.6f} {ax.y:.6f} {ax.z:.6f} {ang:.6f}\n"
        f"  nearDistance {max(2.0, dist * 0.03):.3f}\n"
        f"  farDistance {dist * 12.0:.3f}\n"
        f"  focalDistance {dist:.3f}\n"
        f"  heightAngle {fov_rad:.5f}\n"
        "}\n"
    )
    view.setCamera(cam_str)


def interpolate_camera(keys, frame: int) -> Optional[Tuple[List[float], List[float], float]]:
    """Interpolate (eye, target, fov_deg) smoothly across sorted CameraKeyframes."""
    if not keys:
        return None
    if frame <= keys[0].frame:
        return (list(keys[0].eye), list(keys[0].target), keys[0].fov_deg)
    if frame >= keys[-1].frame:
        return (list(keys[-1].eye), list(keys[-1].target), keys[-1].fov_deg)

    for i in range(len(keys) - 1):
        k0, k1 = keys[i], keys[i + 1]
        if k0.frame <= frame <= k1.frame:
            span = max(1, k1.frame - k0.frame)
            u = apply_easing((frame - k0.frame) / float(span), k1.easing)
            e0, e1 = V(*k0.eye), V(*k1.eye)
            t0, t1 = V(*k0.target), V(*k1.target)
            e = e0 + (e1 - e0) * u
            t = t0 + (t1 - t0) * u
            fov = k0.fov_deg + (k1.fov_deg - k0.fov_deg) * u
            return ([e.x, e.y, e.z], [t.x, t.y, t.z], fov)
    return (list(keys[-1].eye), list(keys[-1].target), keys[-1].fov_deg)


def project_3d_to_2d(pt_xyz, eye_xyz, target_xyz, fov_deg: float, width: int, height: int) -> Tuple[float, float]:
    """Project a 3D world point (mm) to 2D pixel coordinates matching Coin3D PerspectiveCamera."""
    pt = V(*pt_xyz)
    eye = V(*eye_xyz)
    tgt = V(*target_xyz)
    x_ax, y_ax, z_ax = camera_basis(eye, tgt)
    rel = pt - eye
    xc = rel.dot(x_ax)
    yc = rel.dot(y_ax)
    zc = -rel.dot(z_ax)
    if zc <= 1.0:
        return (-1000.0, -1000.0)
    fy = (height * 0.5) / math.tan(math.radians(fov_deg * 0.5))
    px = (width * 0.5) + (xc / zc) * fy
    py = (height * 0.5) - (yc / zc) * fy
    return (px, py)


def compute_document_bbox(doc, objects=None) -> FreeCAD.BoundBox:
    """Compute aggregate bounding box of visible solid/mesh objects in document."""
    bb = FreeCAD.BoundBox()
    targets = objects if objects else doc.Objects
    for obj in targets:
        if obj.TypeId in ("App::Origin", "App::Plane", "App::Line"):
            continue
        if hasattr(obj, "ViewObject") and obj.ViewObject is not None:
            if not obj.ViewObject.Visibility:
                continue
        if hasattr(obj, "Shape") and not obj.Shape.isNull():
            bb.add(obj.Shape.BoundBox)
        elif hasattr(obj, "Mesh") and obj.Mesh.CountPoints > 0:
            bb.add(obj.Mesh.BoundBox)
    return bb


def generate_turntable_keyframes(doc, start_frame: int, end_frame: int, steps: int = 8, elev_deg: float = 24.0, fov_deg: float = 38.0):
    """Auto-frame the visible assembly and create a seamless 360-degree orbit camera path."""
    from .model import CameraKeyframe
    bb = compute_document_bbox(doc)
    if not bb.isValid():
        center = V(0, 0, 0)
        radius = 800.0
    else:
        center = bb.Center
        diag = max(50.0, bb.DiagonalLength)
        radius = (diag * 0.58) / math.tan(math.radians(fov_deg * 0.5))

    elev_rad = math.radians(elev_deg)
    horiz_r = radius * math.cos(elev_rad)
    z_off = radius * math.sin(elev_rad)

    keys = []
    for i in range(steps + 1):
        frac = i / float(steps)
        frame = int(round(start_frame + frac * (end_frame - start_frame)))
        # Start from front (-Y = -90 deg) and orbit smoothly 360 deg
        ang = math.radians(-90.0 + frac * 360.0)
        eye = [
            round(center.x + horiz_r * math.cos(ang), 2),
            round(center.y + horiz_r * math.sin(ang), 2),
            round(center.z + z_off, 2),
        ]
        tgt = [round(center.x, 2), round(center.y, 2), round(center.z, 2)]
        keys.append(CameraKeyframe(
            frame=frame, eye=eye, target=tgt, fov_deg=fov_deg,
            label=f"Orbit {int(frac * 360)}°", easing="linear"
        ))
    return keys
