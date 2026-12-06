"""Non-destructive frame evaluation engine for ShowcaseStudio.

Snapshots original Placements, ViewObject properties, and Spreadsheet/VarSet values
before animation playback or rendering, applies any frame cleanly, and restores
the document back to its exact engineering state afterwards.
"""

import math
from typing import Dict, Any, List, Optional, Tuple
import FreeCAD

from .model import ShowcaseProject, MotionTrack
from .camera_utils import apply_easing, interpolate_camera, set_view_camera, compute_document_bbox

V = FreeCAD.Vector


class ShowcaseEngine:
    def __init__(self, doc, project: ShowcaseProject):
        self.doc = doc
        self.project = project
        self._orig_placements: Dict[str, FreeCAD.Placement] = {}
        self._orig_vis: Dict[str, bool] = {}
        self._orig_transp: Dict[str, int] = {}
        self._orig_params: Dict[Tuple[str, str], Any] = {}
        self._obj_centers: Dict[str, FreeCAD.Vector] = {}
        self._snapshotted = False

    def _collect_animated_objects(self) -> List[str]:
        names = set()
        for mt in self.project.motion_tracks:
            for n in mt.object_names:
                names.add(n)
        for co in self.project.callouts:
            if co.anchor_object:
                names.add(co.anchor_object)
        return sorted(names)

    def capture_snapshot(self):
        """Record untouched Placements, Visibility, Transparency & Parameter values."""
        if self._snapshotted or self.doc is None:
            return
        for name in self._collect_animated_objects():
            obj = self.doc.getObject(name)
            if obj is None:
                continue
            if hasattr(obj, "Placement"):
                self._orig_placements[name] = FreeCAD.Placement(obj.Placement)
            if hasattr(obj, "ViewObject") and obj.ViewObject is not None:
                self._orig_vis[name] = bool(obj.ViewObject.Visibility)
                if hasattr(obj.ViewObject, "Transparency"):
                    self._orig_transp[name] = int(obj.ViewObject.Transparency)
            # Cache world center for auto-pivot rotation & dynamic callout tracking
            bb = self._get_obj_bbox(obj)
            self._obj_centers[name] = bb.Center if bb.isValid() else V(0, 0, 0)

        for pt in self.project.param_tracks:
            owner = self.doc.getObject(pt.owner_name)
            if owner is None:
                continue
            key = (pt.owner_name, pt.prop_or_cell)
            if owner.TypeId == "Spreadsheet::Sheet":
                try:
                    self._orig_params[key] = owner.getContents(pt.prop_or_cell)
                except Exception:
                    pass
            elif hasattr(owner, pt.prop_or_cell):
                try:
                    self._orig_params[key] = getattr(owner, pt.prop_or_cell)
                except Exception:
                    pass

        self._snapshotted = True

    def _get_obj_bbox(self, obj, parent_pl=None) -> FreeCAD.BoundBox:
        bb = FreeCAD.BoundBox()
        local_pl = FreeCAD.Placement(obj.Placement) if hasattr(obj, "Placement") else FreeCAD.Placement()
        world_pl = parent_pl.multiply(local_pl) if parent_pl is not None else local_pl
        if hasattr(obj, "Shape") and not obj.Shape.isNull():
            # Transform shape bounding box corners by parent placement if inside an App::Part
            sbb = obj.Shape.BoundBox
            if parent_pl is not None and not parent_pl.isIdentity():
                for x in (sbb.XMin, sbb.XMax):
                    for y in (sbb.YMin, sbb.YMax):
                        for z in (sbb.ZMin, sbb.ZMax):
                            bb.add(parent_pl.multVec(V(x, y, z)))
            else:
                bb.add(sbb)
        elif hasattr(obj, "Group"):
            for ch in obj.Group:
                bb.add(self._get_obj_bbox(ch, parent_pl=world_pl))
        return bb

    def restore_snapshot(self):
        """Restore every animated CAD object and parameter back to its exact original state."""
        if not self._snapshotted or self.doc is None:
            return
        for name, pl in self._orig_placements.items():
            obj = self.doc.getObject(name)
            if obj is not None and hasattr(obj, "Placement"):
                obj.Placement = FreeCAD.Placement(pl)
        for name, vis in self._orig_vis.items():
            obj = self.doc.getObject(name)
            if obj is not None and getattr(obj, "ViewObject", None) is not None:
                obj.ViewObject.Visibility = vis
        for name, tr in self._orig_transp.items():
            obj = self.doc.getObject(name)
            if obj is not None and getattr(obj, "ViewObject", None) is not None:
                if hasattr(obj.ViewObject, "Transparency"):
                    obj.ViewObject.Transparency = tr

        recompute_needed = False
        for (oname, prop), orig_val in self._orig_params.items():
            owner = self.doc.getObject(oname)
            if owner is None:
                continue
            try:
                if owner.TypeId == "Spreadsheet::Sheet":
                    owner.set(prop, str(orig_val))
                    recompute_needed = True
                elif hasattr(owner, prop):
                    setattr(owner, prop, orig_val)
                    recompute_needed = True
            except Exception:
                pass
        if recompute_needed:
            self.doc.recompute()

        self._orig_placements.clear()
        self._orig_vis.clear()
        self._orig_transp.clear()
        self._orig_params.clear()
        self._obj_centers.clear()
        self._snapshotted = False

    def _track_progress(self, frame: int, start_f: int, end_f: int, easing: str, return_back: bool = False) -> float:
        if frame <= start_f:
            return 0.0
        if frame >= end_f:
            return 0.0 if return_back else 1.0
        span = max(1, end_f - start_f)
        raw = (frame - start_f) / float(span)
        if return_back:
            # Smooth out-hold-return curve: 0->1 over first 40%, hold 20%, 1->0 over last 40%
            if raw < 0.40:
                return apply_easing(raw / 0.40, easing)
            elif raw <= 0.60:
                return 1.0
            else:
                return apply_easing((1.0 - raw) / 0.40, easing)
        return apply_easing(raw, easing)

    def apply_frame(self, frame: int, view=None) -> Optional[Tuple[List[float], List[float], float]]:
        """Evaluate all motion tracks, parameter drivers, and camera keyframes at `frame`."""
        if not self._snapshotted:
            self.capture_snapshot()

        # Reset placements/vis/transp to snapshot base before composing active tracks
        cur_pl = {n: FreeCAD.Placement(pl) for n, pl in self._orig_placements.items()}
        cur_vis = dict(self._orig_vis)
        cur_tr = dict(self._orig_transp)

        for mt in self.project.motion_tracks:
            if not mt.enabled:
                continue
            u = self._track_progress(frame, mt.start_frame, mt.end_frame, mt.easing, mt.return_back)

            for name in mt.object_names:
                if name not in cur_pl and self.doc.getObject(name) is None:
                    continue
                if mt.track_type == "rotate" and abs(u) > 1e-6:
                    ax = V(*mt.axis)
                    if ax.Length < 1e-6:
                        ax = V(0, 0, 1)
                    piv = V(*mt.pivot) if mt.pivot is not None else self._obj_centers.get(name, V(0, 0, 0))
                    rot = FreeCAD.Rotation(ax, mt.angle_deg * u)
                    delta_pl = FreeCAD.Placement(piv - rot.multVec(piv), rot)
                    cur_pl[name] = delta_pl.multiply(cur_pl[name])
                elif mt.track_type == "translate" and abs(u) > 1e-6:
                    d = V(*mt.delta) * u
                    delta_pl = FreeCAD.Placement(d, FreeCAD.Rotation())
                    cur_pl[name] = delta_pl.multiply(cur_pl[name])
                elif mt.track_type == "fade":
                    if frame >= mt.start_frame:
                        tr_val = int(round(mt.start_transp + (mt.end_transp - mt.start_transp) * u))
                        cur_tr[name] = max(0, min(98, tr_val))
                elif mt.track_type == "visibility":
                    in_win = (mt.start_frame <= frame <= mt.end_frame)
                    cur_vis[name] = mt.visible_during if in_win else (not mt.visible_during)

        # Write composed placements & view properties
        for name, pl in cur_pl.items():
            obj = self.doc.getObject(name)
            if obj is not None and hasattr(obj, "Placement"):
                obj.Placement = pl
        for name, vis in cur_vis.items():
            obj = self.doc.getObject(name)
            if obj is not None and getattr(obj, "ViewObject", None) is not None:
                obj.ViewObject.Visibility = vis
        for name, tr in cur_tr.items():
            obj = self.doc.getObject(name)
            if obj is not None and getattr(obj, "ViewObject", None) is not None:
                if hasattr(obj.ViewObject, "Transparency"):
                    obj.ViewObject.Transparency = tr

        # Apply Spreadsheet / VarSet parameter driver tracks
        need_recompute = False
        for pt in self.project.param_tracks:
            if not pt.enabled:
                continue
            owner = self.doc.getObject(pt.owner_name)
            if owner is None:
                continue
            u = self._track_progress(frame, pt.start_frame, pt.end_frame, pt.easing, False)
            val = pt.start_value + (pt.end_value - pt.start_value) * u
            try:
                if owner.TypeId == "Spreadsheet::Sheet":
                    owner.set(pt.prop_or_cell, f"{val:.4f}")
                    need_recompute = True
                elif hasattr(owner, pt.prop_or_cell):
                    setattr(owner, pt.prop_or_cell, val)
                    need_recompute = True
            except Exception:
                pass
        if need_recompute:
            self.doc.recompute()

        # Apply interpolated camera pose if keyframes exist
        cam_pose = interpolate_camera(self.project.camera_keys, frame)
        if cam_pose is not None and view is not None:
            set_view_camera(view, cam_pose[0], cam_pose[1], cam_pose[2])
        return cam_pose

    def get_dynamic_anchor(self, obj_name: str) -> Optional[List[float]]:
        """Get current live 3D center of a moving object for 3D-tracked callouts."""
        obj = self.doc.getObject(obj_name)
        if obj is None:
            return None
        bb = self._get_obj_bbox(obj)
        if bb.isValid():
            c = bb.Center
            return [c.x, c.y, c.z]
        return None


def build_auto_explode_tracks(doc, objects, start_frame: int, end_frame: int, scale: float = 0.65, return_back: bool = True) -> List[MotionTrack]:
    """Generate radial exploded-view translation tracks outward from the assembly centroid."""
    bb_all = compute_document_bbox(doc, objects)
    center = bb_all.Center if bb_all.isValid() else V(0, 0, 0)
    tracks = []
    for obj in objects:
        if obj.TypeId in ("App::Origin", "App::Plane", "App::Line"):
            continue
        bb = FreeCAD.BoundBox()
        if hasattr(obj, "Shape") and not obj.Shape.isNull():
            bb.add(obj.Shape.BoundBox)
        elif hasattr(obj, "Group"):
            for ch in obj.Group:
                if hasattr(ch, "Shape") and not ch.Shape.isNull():
                    bb.add(ch.Shape.BoundBox)
        if not bb.isValid():
            continue
        vec = bb.Center - center
        if vec.Length < 1.0:
            vec = V(0, 0, 80.0)
        # Add subtle vertical lift so exploded parts separate cleanly above a tabletop
        delta = vec * scale + V(0, 0, max(0.0, vec.z * 0.25))
        tracks.append(MotionTrack(
            name=f"Explode: {obj.Label}",
            object_names=[obj.Name],
            track_type="translate",
            start_frame=start_frame,
            end_frame=end_frame,
            delta=[round(delta.x, 1), round(delta.y, 1), round(delta.z, 1)],
            return_back=return_back,
            easing="smooth",
        ))
    return tracks
