r"""
End-to-end live verification of the installed ShowcaseStudio FreeCAD Workbench:
  1. Verifies FreeCAD 26.3 auto-loads ShowcaseStudioWorkbench from %APPDATA%\FreeCAD\Mod\ShowcaseStudio.
  2. Opens US454622A_RealWorld_Assembly.FCStd, activates ShowcaseStudioWorkbench,
     opens the Showcase Studio dock panel, and captures a live FreeCAD GUI screenshot.
  3. Builds a multi-track storyboard (camera glide + spinning dynamo rotor + radial
     explode/reassemble + 3D-tracked dynamic callout cards) using showcase_studio API.
  4. Saves & reloads the storyboard from inside the .FCStd document to verify persistence.
  5. Exports a real 96-frame (4.0s @ 24fps, 1280x720) H.264 MP4 via showcase_studio.exporter
     and asserts non-destructive CAD pose restoration afterwards!
"""

import os
import threading
import traceback
import FreeCAD
import FreeCADGui
from PySide6 import QtCore, QtWidgets

threading.Timer(120.0, lambda: os._exit(2)).start()

TEST_DIR = r"d:\Patented Work\ShowcaseStudio\test_output"
os.makedirs(TEST_DIR, exist_ok=True)
FCSTD_PATH = r"d:\Patented Work\US454622A_freecad\US454622A_RealWorld_Assembly.FCStd"
UI_SHOT = os.path.join(TEST_DIR, "showcasestudio_workbench_ui.png")
TEST_MP4 = os.path.join(TEST_DIR, "ShowcaseStudio_US454622A_ExplodeDemo.mp4")


def run_test():
    try:
        for w in QtWidgets.QApplication.topLevelWidgets():
            if isinstance(w, QtWidgets.QDialog) and w.isVisible():
                w.reject()
        QtCore.QCoreApplication.processEvents()

        # 1. Verify workbench discovery!
        wbs = FreeCADGui.listWorkbenches()
        assert "ShowcaseStudioWorkbench" in wbs, f"ShowcaseStudioWorkbench not found! Got: {list(wbs.keys())}"
        print("[PASS] ShowcaseStudioWorkbench auto-discovered by FreeCAD 26.3!", flush=True)

        mw = FreeCADGui.getMainWindow()
        if mw:
            mw.resize(1600, 960)

        doc = FreeCAD.openDocument(FCSTD_PATH)
        FreeCAD.setActiveDocument(doc.Name)
        FreeCADGui.ActiveDocument = FreeCADGui.getDocument(doc.Name)
        view = FreeCADGui.ActiveDocument.ActiveView

        # 2. Activate ShowcaseStudio Workbench (initializes toolbar, menu & dock panel!)
        FreeCADGui.activateWorkbench("ShowcaseStudioWorkbench")
        for _ in range(5):
            FreeCADGui.updateGui()
            QtCore.QCoreApplication.processEvents()

        from showcase_studio import panel, model, exporter, camera_utils
        dock = panel.open_studio_dock()
        assert dock is not None and dock.isVisible(), "ShowcaseStudioDock failed to open!"
        print("[PASS] ShowcaseStudio Workbench & Dock Panel activated cleanly!", flush=True)

        # 3. Build a real ShowcaseProject showcasing camera motion + spin + explode + 3D-tracked callouts
        proj = model.ShowcaseProject(
            title="US454622A — Exploded & Working Demo",
            subtitle="Recorded with FreeCAD ShowcaseStudio Addon v1.0",
            total_frames=96,
            fps=24,
            width=1280,
            height=720,
            bg_theme="dark_studio",
            hide_navicube=True,
        )
        proj.camera_keys = [
            model.CameraKeyframe(1,  [-120, -2380, 1120], [40, 80, 180], 37.0, "Hero Start", "smooth"),
            model.CameraKeyframe(48, [ 240, -1950, 1280], [80, 90, 240], 38.0, "Exploded Peak", "smooth"),
            model.CameraKeyframe(96, [  60, -2320, 1080], [40, 80, 180], 37.0, "Reassembled End", "smooth"),
        ]
        # Spin the generator G rotor & flywheel continuously
        proj.motion_tracks.append(model.MotionTrack(
            name="Generator G Rotor Spin",
            object_names=["G_Rotor_Shaft_Core", "G_Rotor_Copper_Windings", "G_Flywheel_180mm"],
            track_type="rotate",
            start_frame=1, end_frame=96,
            axis=[0.0, 1.0, 0.0], pivot=[-860.0, 160.0, 155.0],
            angle_deg=720.0, easing="linear",
        ))
        # Explode & smoothly reassemble the key sub-assemblies vertically/radially!
        for part_name, delta in [
            ("_02_G_AC_Generator_120V_60Hz",       [-140,   0, 120]),
            ("_03_PS_Charging_Transformer_7p5kV",  [ -60,   0, 190]),
            ("_04_C_Glass_Plate_Condenser_6p45nF", [   0,  40, 240]),
            ("_05_a_Adjustable_Spark_Gap_3p5mm",   [  30, -90, 140]),
            ("_06_Pprime_Sprime_HF_Coil_340kHz",   [  80,  40, 220]),
            ("_07_W_Conducting_Chamber_And_Lamps", [ 160,   0, 120]),
        ]:
            if doc.getObject(part_name) is not None:
                proj.motion_tracks.append(model.MotionTrack(
                    name=f"Explode {part_name}",
                    object_names=[part_name],
                    track_type="translate",
                    start_frame=12, end_frame=88,
                    delta=delta, return_back=True, easing="smooth",
                ))

        # Dynamic 3D-tracked callouts (following moving sub-assemblies as they explode!)
        proj.callouts = [
            model.CalloutItem(
                badge="6.45 nF", title="Borosilicate Tank Condenser C",
                body="15 glass plates (3.2 mm) + 14 foils — tracks dynamically during exploded view!",
                start_frame=10, end_frame=88, anchor_object="_04_C_Glass_Plate_Condenser_6p45nF",
                position="top_left", accent="cyan",
            ),
            model.CalloutItem(
                badge="340 kHz", title="Matched Resonant Coil P' / S'",
                body="14T Ø6.35 Cu primary around 700T secondary with 46.3 mm air clearance.",
                start_frame=18, end_frame=90, anchor_object="_06_Pprime_Sprime_HF_Coil_340kHz",
                position="bottom_right", accent="violet",
            ),
        ]

        # 4. Verify document persistence (save & reload JSON inside doc)
        model.save_to_document(doc, proj)
        reloaded = model.load_from_document(doc)
        assert len(reloaded.camera_keys) == 3 and len(reloaded.callouts) == 2
        print("[PASS] Storyboard persisted & reloaded cleanly inside FreeCAD document!", flush=True)

        dock.project = reloaded
        dock._refresh_all_ui()

        # Frame the assembly nicely and capture live FreeCAD UI screenshot showing our Workbench & Dock Panel!
        camera_utils.set_view_camera(view, [-120, -2380, 1120], [40, 80, 180], 37.0)
        for _ in range(5):
            FreeCADGui.updateGui()
            QtCore.QCoreApplication.processEvents()
        if mw:
            mw.grab().save(UI_SHOT, "PNG")
            print(f"[PASS] Saved ShowcaseStudio Workbench UI screenshot: {UI_SHOT}", flush=True)

        # Record original placement before export to verify exact restoration
        orig_hf_pl = FreeCAD.Placement(doc.getObject("_06_Pprime_Sprime_HF_Coil_340kHz").Placement)

        # 5. Export real H.264 MP4 through showcase_studio.exporter!
        res = exporter.export_video(
            doc, view, reloaded, TEST_MP4, fmt="mp4",
            progress_cb=lambda f, t, m: print(f"  [Export] {f}/{t}", flush=True) if (f % 24 == 0 or f == t) else None
        )
        assert os.path.exists(TEST_MP4) and os.path.getsize(TEST_MP4) > 50000, f"Invalid MP4 output: {res}"
        after_hf_pl = doc.getObject("_06_Pprime_Sprime_HF_Coil_340kHz").Placement
        assert (after_hf_pl.Base - orig_hf_pl.Base).Length < 1e-4, "CAD placement was not cleanly restored!"
        print(f"[PASS] Exported {TEST_MP4} ({os.path.getsize(TEST_MP4)} bytes) & verified exact CAD pose restore!", flush=True)

        os._exit(0)
    except Exception:
        traceback.print_exc()
        os._exit(1)


app = QtWidgets.QApplication.instance()
if app is None:
    app = QtWidgets.QApplication([])
QtCore.QTimer.singleShot(1200, run_test)
FreeCADGui.showMainWindow()
QtCore.QTimer.singleShot(100, run_test)
app.exec()
