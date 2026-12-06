"""Data model and native FreeCAD .FCStd document persistence for ShowcaseStudio."""

from dataclasses import dataclass, field, asdict
from typing import List, Tuple, Optional, Dict, Any
import json


@dataclass
class CameraKeyframe:
    frame: int
    eye: List[float]        # [x, y, z] in mm
    target: List[float]     # [x, y, z] in mm
    fov_deg: float = 38.0
    label: str = ""
    easing: str = "smooth"  # "smooth", "linear", "ease_in", "ease_out"


@dataclass
class MotionTrack:
    name: str
    object_names: List[str]
    track_type: str         # "rotate", "translate", "fade", "visibility"
    start_frame: int
    end_frame: int
    # Rotate params
    axis: List[float] = field(default_factory=lambda: [0.0, 0.0, 1.0])
    pivot: Optional[List[float]] = None  # None -> auto object center
    angle_deg: float = 360.0
    # Translate / explode params
    delta: List[float] = field(default_factory=lambda: [0.0, 0.0, 100.0])
    return_back: bool = False  # If True, explodes out then smoothly returns
    # Fade params (transparency 0..100)
    start_transp: int = 0
    end_transp: int = 85
    # Visibility params
    visible_during: bool = True
    easing: str = "smooth"
    enabled: bool = True


@dataclass
class ParamTrack:
    name: str
    owner_name: str         # Spreadsheet or VarSet object Name
    prop_or_cell: str       # Cell address (e.g. "B5") or VarSet property name
    start_frame: int
    end_frame: int
    start_value: float
    end_value: float
    easing: str = "smooth"
    enabled: bool = True


@dataclass
class CalloutItem:
    badge: str
    title: str
    body: str
    start_frame: int
    end_frame: int
    anchor_3d: Optional[List[float]] = None  # [x, y, z] mm in world space
    anchor_object: str = ""                  # Optional dynamic tracking of moving object
    position: str = "top_left"               # top_left, top_right, bottom_left, bottom_right, top_center, bottom_center
    accent: str = "brass"                    # brass, cyan, violet, amber, emerald
    enabled: bool = True


@dataclass
class ShowcaseProject:
    title: str = "Assembly Showcase"
    subtitle: str = "Engineered in FreeCAD"
    total_frames: int = 240
    fps: int = 24
    width: int = 1280
    height: int = 720
    bg_theme: str = "dark_studio"     # dark_studio, light_studio, current
    hide_navicube: bool = True
    show_header: bool = True
    show_progress_bar: bool = True
    fade_in_frames: int = 8
    fade_out_frames: int = 10
    camera_keys: List[CameraKeyframe] = field(default_factory=list)
    motion_tracks: List[MotionTrack] = field(default_factory=list)
    param_tracks: List[ParamTrack] = field(default_factory=list)
    callouts: List[CalloutItem] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ShowcaseProject":
        proj = cls(
            title=d.get("title", "Assembly Showcase"),
            subtitle=d.get("subtitle", "Engineered in FreeCAD"),
            total_frames=int(d.get("total_frames", 240)),
            fps=int(d.get("fps", 24)),
            width=int(d.get("width", 1280)),
            height=int(d.get("height", 720)),
            bg_theme=d.get("bg_theme", "dark_studio"),
            hide_navicube=bool(d.get("hide_navicube", True)),
            show_header=bool(d.get("show_header", True)),
            show_progress_bar=bool(d.get("show_progress_bar", True)),
            fade_in_frames=int(d.get("fade_in_frames", 8)),
            fade_out_frames=int(d.get("fade_out_frames", 10)),
        )
        proj.camera_keys = [CameraKeyframe(**ck) for ck in d.get("camera_keys", [])]
        proj.motion_tracks = [MotionTrack(**mt) for mt in d.get("motion_tracks", [])]
        proj.param_tracks = [ParamTrack(**pt) for pt in d.get("param_tracks", [])]
        proj.callouts = [CalloutItem(**co) for co in d.get("callouts", [])]
        proj.sort_keys()
        return proj

    @classmethod
    def from_json(cls, s: str) -> "ShowcaseProject":
        return cls.from_dict(json.loads(s))

    def sort_keys(self):
        self.camera_keys.sort(key=lambda k: k.frame)


# ---------------- .FCStd DOCUMENT PERSISTENCE ----------------

STORAGE_OBJ_NAME = "ShowcaseStudioData"


class _ShowcaseStorageProxy:
    def execute(self, obj):
        pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


def save_to_document(doc, project: ShowcaseProject):
    """Persist the entire ShowcaseStudio storyboard inside the active FreeCAD .FCStd document."""
    if doc is None:
        return
    obj = doc.getObject(STORAGE_OBJ_NAME)
    if obj is None:
        obj = doc.addObject("App::FeaturePython", STORAGE_OBJ_NAME)
        obj.Proxy = _ShowcaseStorageProxy()
        obj.Label = "ShowcaseStudio Project"
        obj.addProperty("App::PropertyString", "StoryJSON", "ShowcaseStudio", "Serialized ShowcaseStudio timeline")
    elif not hasattr(obj, "StoryJSON"):
        obj.addProperty("App::PropertyString", "StoryJSON", "ShowcaseStudio", "Serialized ShowcaseStudio timeline")
    obj.StoryJSON = project.to_json()


def load_from_document(doc) -> ShowcaseProject:
    """Load persisted ShowcaseStudio project from the active FreeCAD document, or create a fresh one."""
    if doc is not None:
        obj = doc.getObject(STORAGE_OBJ_NAME)
        if obj is not None and hasattr(obj, "StoryJSON") and obj.StoryJSON:
            try:
                return ShowcaseProject.from_json(obj.StoryJSON)
            except Exception:
                pass
        return ShowcaseProject(title=doc.Label or doc.Name, subtitle="FreeCAD Assembly Showcase")
    return ShowcaseProject()
