# FreeCAD ShowcaseStudio — GUI Workbench registration
import os
import sys
import FreeCADGui


class ShowcaseStudioWorkbench(FreeCADGui.Workbench):
    MenuText = "Showcase Studio"
    ToolTip = "Animate assemblies, attach 3D-tracked callouts, and record HD MP4/GIF showcase videos directly inside FreeCAD."

    def __init__(self):
        import showcase_studio
        self.Icon = os.path.join(
            os.path.dirname(showcase_studio.__file__),
            "..", "resources", "icons", "showcase_workbench.svg"
        )

    def Initialize(self):
        from showcase_studio import commands
        commands.register_commands()
        self.cmd_list = [
            "Showcase_OpenPanel",
            "Showcase_CaptureCamera",
            "Showcase_AddTurntable",
            "Showcase_AddMotionTrack",
            "Showcase_AutoExplode",
            "Showcase_AddCallout",
            "Showcase_PlayPreview",
            "Showcase_RenderVideo",
        ]
        self.appendToolbar("Showcase Studio", self.cmd_list)
        self.appendMenu("Showcase Studio", self.cmd_list)

    def Activated(self):
        from showcase_studio import panel
        panel.open_studio_dock()

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(ShowcaseStudioWorkbench())
