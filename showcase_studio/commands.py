"""FreeCAD GUI Commands for the Showcase Studio workbench toolbar and menu."""

import os
import FreeCAD
import FreeCADGui


def _icon(name: str) -> str:
    return os.path.join(os.path.dirname(__file__), "..", "resources", "icons", name)


class _CmdOpenPanel:
    def GetResources(self):
        return {
            "Pixmap": _icon("showcase_workbench.svg"),
            "MenuText": "Open Showcase Studio",
            "ToolTip": "Open the Showcase Studio dock panel to animate and record assembly videos.",
        }

    def Activated(self):
        from . import panel
        panel.open_studio_dock()

    def IsActive(self):
        return True


class _CmdCaptureCamera:
    def GetResources(self):
        return {
            "Pixmap": _icon("cam_keyframe.svg"),
            "MenuText": "Capture Camera Keyframe",
            "ToolTip": "Record the current 3D view as a camera keyframe at the current timeline frame.",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.on_capture_camera()

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


class _CmdAddTurntable:
    def GetResources(self):
        return {
            "Pixmap": _icon("turntable.svg"),
            "MenuText": "360° Turntable Preset",
            "ToolTip": "Automatically frame the assembly and build a seamless 360-degree camera orbit.",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.on_add_turntable()

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


class _CmdAddMotionTrack:
    def GetResources(self):
        return {
            "Pixmap": _icon("motion_track.svg"),
            "MenuText": "Add Motion Track",
            "ToolTip": "Add a rotation, translation, fade, or visibility animation track for the selected object(s).",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.tabs.setCurrentIndex(1)

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


class _CmdAutoExplode:
    def GetResources(self):
        return {
            "Pixmap": _icon("explode.svg"),
            "MenuText": "Auto-Explode Assembly",
            "ToolTip": "Create smooth radial exploded-view animation tracks for selected (or all top-level) assembly parts.",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.on_auto_explode()

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


class _CmdAddCallout:
    def GetResources(self):
        return {
            "Pixmap": _icon("callout_add.svg"),
            "MenuText": "Add 3D Callout",
            "ToolTip": "Attach a 3D-tracked explanatory callout card to the selected part or geometry.",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.tabs.setCurrentIndex(2)
        dock.prefill_callout_from_selection()

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


class _CmdPlayPreview:
    def GetResources(self):
        return {
            "Pixmap": _icon("play_preview.svg"),
            "MenuText": "Play / Pause Preview",
            "ToolTip": "Play or pause real-time animation preview inside FreeCAD's 3D viewport.",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.on_toggle_play()

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


class _CmdRenderVideo:
    def GetResources(self):
        return {
            "Pixmap": _icon("render_video.svg"),
            "MenuText": "Record MP4 Video",
            "ToolTip": "Open the Export tab to render an HD MP4, GIF, or PNG sequence directly from FreeCAD.",
        }

    def Activated(self):
        from . import panel
        dock = panel.open_studio_dock()
        dock.tabs.setCurrentIndex(3)

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


def register_commands():
    cmds = {
        "Showcase_OpenPanel":      _CmdOpenPanel(),
        "Showcase_CaptureCamera":  _CmdCaptureCamera(),
        "Showcase_AddTurntable":   _CmdAddTurntable(),
        "Showcase_AddMotionTrack": _CmdAddMotionTrack(),
        "Showcase_AutoExplode":    _CmdAutoExplode(),
        "Showcase_AddCallout":     _CmdAddCallout(),
        "Showcase_PlayPreview":    _CmdPlayPreview(),
        "Showcase_RenderVideo":    _CmdRenderVideo(),
    }
    for name, cmd in cmds.items():
        if name not in FreeCADGui.listCommands():
            FreeCADGui.addCommand(name, cmd)
