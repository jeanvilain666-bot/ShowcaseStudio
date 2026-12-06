"""Dockable Qt Studio Panel for ShowcaseStudio inside FreeCAD."""

import os
import FreeCAD
import FreeCADGui

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    AlignRight = QtCore.Qt.DockWidgetArea.RightDockWidgetArea
    Horizontal = QtCore.Qt.Orientation.Horizontal
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
    AlignRight = QtCore.Qt.RightDockWidgetArea
    Horizontal = QtCore.Qt.Horizontal

from .model import (
    ShowcaseProject, CameraKeyframe, MotionTrack, ParamTrack, CalloutItem,
    save_to_document, load_from_document
)
from .camera_utils import read_view_camera, set_view_camera, generate_turntable_keyframes
from .engine import ShowcaseEngine, build_auto_explode_tracks
from .exporter import export_video, available_video_backends

_DOCK_INSTANCE = None


class ShowcaseStudioDock(QtWidgets.QDockWidget):
    def __init__(self, parent=None):
        super().__init__("Showcase Studio", parent)
        self.setObjectName("ShowcaseStudioDock")
        self.setMinimumWidth(365)

        self.project = ShowcaseProject()
        self.engine = None
        self._playing = False
        self._cancel_export = False
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._on_playback_tick)

        self._build_ui()
        self.sync_with_active_document()

    def _active_doc_and_view(self):
        doc = FreeCAD.ActiveDocument
        view = None
        if doc is not None and FreeCADGui.ActiveDocument is not None:
            view = FreeCADGui.ActiveDocument.ActiveView
        return doc, view

    def _persist(self):
        doc, _ = self._active_doc_and_view()
        if doc is not None:
            save_to_document(doc, self.project)

    def sync_with_active_document(self):
        doc, _ = self._active_doc_and_view()
        self._stop_playback(restore=True)
        self.project = load_from_document(doc)
        self._refresh_all_ui()

    # ---------------- UI CONSTRUCTION ----------------

    def _build_ui(self):
        container = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(container)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # ---- Top Timeline Transport Bar ----
        tl_box = QtWidgets.QGroupBox("Timeline")
        tl_lay = QtWidgets.QVBoxLayout(tl_box)
        tl_lay.setSpacing(4)

        row1 = QtWidgets.QHBoxLayout()
        self.btn_play = QtWidgets.QPushButton("▶ Play")
        self.btn_play.setFixedWidth(78)
        self.btn_play.clicked.connect(self.on_toggle_play)

        self.btn_restore = QtWidgets.QPushButton("↺ Restore Pose")
        self.btn_restore.setToolTip("Restore all animated parts & parameters to their original CAD positions")
        self.btn_restore.clicked.connect(self.on_restore_pose)

        self.btn_sync = QtWidgets.QPushButton("Reload Doc")
        self.btn_sync.setToolTip("Reload Showcase Studio project from the active FreeCAD document")
        self.btn_sync.clicked.connect(self.sync_with_active_document)

        row1.addWidget(self.btn_play)
        row1.addWidget(self.btn_restore)
        row1.addWidget(self.btn_sync)
        tl_lay.addLayout(row1)

        row2 = QtWidgets.QHBoxLayout()
        self.slider_frame = QtWidgets.QSlider(Horizontal)
        self.slider_frame.setMinimum(1)
        self.slider_frame.setMaximum(240)
        self.slider_frame.setValue(1)
        self.slider_frame.valueChanged.connect(self._on_frame_scrub)

        self.spin_frame = QtWidgets.QSpinBox()
        self.spin_frame.setMinimum(1)
        self.spin_frame.setMaximum(9999)
        self.spin_frame.setValue(1)
        self.spin_frame.setFixedWidth(64)
        self.spin_frame.valueChanged.connect(self.slider_frame.setValue)

        self.lbl_time = QtWidgets.QLabel("0.0s / 10.0s")
        self.lbl_time.setFixedWidth(84)
        row2.addWidget(self.slider_frame)
        row2.addWidget(self.spin_frame)
        row2.addWidget(self.lbl_time)
        tl_lay.addLayout(row2)

        row3 = QtWidgets.QHBoxLayout()
        row3.addWidget(QtWidgets.QLabel("Frames:"))
        self.spin_total = QtWidgets.QSpinBox()
        self.spin_total.setRange(24, 6000)
        self.spin_total.setValue(240)
        self.spin_total.valueChanged.connect(self._on_timeline_meta_changed)
        row3.addWidget(self.spin_total)

        row3.addWidget(QtWidgets.QLabel("FPS:"))
        self.combo_fps = QtWidgets.QComboBox()
        self.combo_fps.addItems(["24", "30", "60"])
        self.combo_fps.currentTextChanged.connect(self._on_timeline_meta_changed)
        row3.addWidget(self.combo_fps)
        tl_lay.addLayout(row3)

        root.addWidget(tl_box)

        # ---- Main 4 Tabs ----
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_camera_tab(), "Camera")
        self.tabs.addTab(self._build_motion_tab(), "Motion")
        self.tabs.addTab(self._build_callout_tab(), "Callouts")
        self.tabs.addTab(self._build_export_tab(), "Export")
        root.addWidget(self.tabs)

        self.lbl_status = QtWidgets.QLabel("Ready — select a document & capture keyframes.")
        self.lbl_status.setWordWrap(True)
        root.addWidget(self.lbl_status)

        self.setWidget(container)

    def _build_camera_tab(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        self.list_cam = QtWidgets.QListWidget()
        self.list_cam.itemDoubleClicked.connect(self.on_jump_camera)
        lay.addWidget(self.list_cam)

        r1 = QtWidgets.QHBoxLayout()
        self.edit_cam_lbl = QtWidgets.QLineEdit()
        self.edit_cam_lbl.setPlaceholderText("Keyframe label (e.g. Hero View)")
        self.combo_cam_ease = QtWidgets.QComboBox()
        self.combo_cam_ease.addItems(["smooth", "linear", "ease_in", "ease_out"])
        r1.addWidget(self.edit_cam_lbl)
        r1.addWidget(self.combo_cam_ease)
        lay.addLayout(r1)

        r2 = QtWidgets.QHBoxLayout()
        b_cap = QtWidgets.QPushButton("+ Capture View @ Frame")
        b_cap.clicked.connect(self.on_capture_camera)
        b_jmp = QtWidgets.QPushButton("Jump")
        b_jmp.clicked.connect(self.on_jump_camera)
        b_del = QtWidgets.QPushButton("Delete")
        b_del.clicked.connect(self.on_delete_camera)
        r2.addWidget(b_cap)
        r2.addWidget(b_jmp)
        r2.addWidget(b_del)
        lay.addLayout(r2)

        # 1-Click 360 Turntable preset
        gb = QtWidgets.QGroupBox("Quick Preset: 360° Orbit Turntable")
        gl = QtWidgets.QHBoxLayout(gb)
        gl.addWidget(QtWidgets.QLabel("Elev°:"))
        self.spin_orbit_elev = QtWidgets.QDoubleSpinBox()
        self.spin_orbit_elev.setRange(-60.0, 80.0)
        self.spin_orbit_elev.setValue(24.0)
        gl.addWidget(self.spin_orbit_elev)
        b_tt = QtWidgets.QPushButton("Build 360° Turntable")
        b_tt.clicked.connect(self.on_add_turntable)
        gl.addWidget(b_tt)
        lay.addWidget(gb)

        return w

    def _build_motion_tab(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        self.list_motion = QtWidgets.QListWidget()
        lay.addWidget(self.list_motion)

        # Add Motion Track for currently selected object(s)
        gb = QtWidgets.QGroupBox("Add Track for Selected Object(s)")
        form = QtWidgets.QFormLayout(gb)

        self.combo_mtype = QtWidgets.QComboBox()
        self.combo_mtype.addItems(["rotate", "translate", "fade", "visibility"])
        form.addRow("Type:", self.combo_mtype)

        fr_row = QtWidgets.QHBoxLayout()
        self.spin_m_start = QtWidgets.QSpinBox()
        self.spin_m_start.setRange(1, 6000)
        self.spin_m_start.setValue(1)
        self.spin_m_end = QtWidgets.QSpinBox()
        self.spin_m_end.setRange(1, 6000)
        self.spin_m_end.setValue(120)
        fr_row.addWidget(QtWidgets.QLabel("Start:"))
        fr_row.addWidget(self.spin_m_start)
        fr_row.addWidget(QtWidgets.QLabel("End:"))
        fr_row.addWidget(self.spin_m_end)
        form.addRow("Frames:", fr_row)

        vec_row = QtWidgets.QHBoxLayout()
        self.spin_mx = QtWidgets.QDoubleSpinBox(); self.spin_mx.setRange(-5000, 5000); self.spin_mx.setValue(0.0)
        self.spin_my = QtWidgets.QDoubleSpinBox(); self.spin_my.setRange(-5000, 5000); self.spin_my.setValue(0.0)
        self.spin_mz = QtWidgets.QDoubleSpinBox(); self.spin_mz.setRange(-5000, 5000); self.spin_mz.setValue(1.0)
        vec_row.addWidget(self.spin_mx)
        vec_row.addWidget(self.spin_my)
        vec_row.addWidget(self.spin_mz)
        form.addRow("Axis / ΔXYZ:", vec_row)

        ang_row = QtWidgets.QHBoxLayout()
        self.spin_m_angle = QtWidgets.QDoubleSpinBox()
        self.spin_m_angle.setRange(-36000, 36000)
        self.spin_m_angle.setValue(360.0)
        self.chk_m_return = QtWidgets.QCheckBox("Return back")
        ang_row.addWidget(self.spin_m_angle)
        ang_row.addWidget(self.chk_m_return)
        form.addRow("Angle° / Fade%:", ang_row)

        btn_row = QtWidgets.QHBoxLayout()
        b_add_m = QtWidgets.QPushButton("+ Add Motion")
        b_add_m.clicked.connect(self.on_add_motion)
        b_exp = QtWidgets.QPushButton("Auto-Explode")
        b_exp.clicked.connect(self.on_auto_explode)
        b_del_m = QtWidgets.QPushButton("Delete")
        b_del_m.clicked.connect(self.on_delete_motion)
        btn_row.addWidget(b_add_m)
        btn_row.addWidget(b_exp)
        btn_row.addWidget(b_del_m)
        form.addRow(btn_row)
        lay.addWidget(gb)

        # Spreadsheet / VarSet Parameter Driver
        pgb = QtWidgets.QGroupBox("Parametric Driver (Spreadsheet / VarSet)")
        pf = QtWidgets.QHBoxLayout(pgb)
        self.edit_param_owner = QtWidgets.QLineEdit("Parameters")
        self.edit_param_owner.setFixedWidth(82)
        self.edit_param_cell = QtWidgets.QLineEdit("B2")
        self.edit_param_cell.setFixedWidth(48)
        self.spin_p_v0 = QtWidgets.QDoubleSpinBox(); self.spin_p_v0.setRange(-1e5, 1e5); self.spin_p_v0.setValue(0.0)
        self.spin_p_v1 = QtWidgets.QDoubleSpinBox(); self.spin_p_v1.setRange(-1e5, 1e5); self.spin_p_v1.setValue(90.0)
        b_add_p = QtWidgets.QPushButton("+ Drive")
        b_add_p.clicked.connect(self.on_add_param_track)
        pf.addWidget(self.edit_param_owner)
        pf.addWidget(self.edit_param_cell)
        pf.addWidget(self.spin_p_v0)
        pf.addWidget(self.spin_p_v1)
        pf.addWidget(b_add_p)
        lay.addWidget(pgb)

        return w

    def _build_callout_tab(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        self.list_callouts = QtWidgets.QListWidget()
        lay.addWidget(self.list_callouts)

        gb = QtWidgets.QGroupBox("New 3D-Tracked Callout Card")
        form = QtWidgets.QFormLayout(gb)

        r_bt = QtWidgets.QHBoxLayout()
        self.edit_co_badge = QtWidgets.QLineEdit()
        self.edit_co_badge.setPlaceholderText("Badge (e.g. STEP 1)")
        self.edit_co_badge.setFixedWidth(96)
        self.edit_co_title = QtWidgets.QLineEdit()
        self.edit_co_title.setPlaceholderText("Callout Title")
        r_bt.addWidget(self.edit_co_badge)
        r_bt.addWidget(self.edit_co_title)
        form.addRow("Title:", r_bt)

        self.edit_co_body = QtWidgets.QLineEdit()
        self.edit_co_body.setPlaceholderText("Short explanation shown in the video...")
        form.addRow("Body:", self.edit_co_body)

        r_fr = QtWidgets.QHBoxLayout()
        self.spin_co_s = QtWidgets.QSpinBox(); self.spin_co_s.setRange(1, 6000); self.spin_co_s.setValue(1)
        self.spin_co_e = QtWidgets.QSpinBox(); self.spin_co_e.setRange(1, 6000); self.spin_co_e.setValue(90)
        self.combo_co_pos = QtWidgets.QComboBox()
        self.combo_co_pos.addItems(["top_left", "top_right", "bottom_left", "bottom_right", "top_center", "bottom_center"])
        self.combo_co_acc = QtWidgets.QComboBox()
        self.combo_co_acc.addItems(["brass", "cyan", "violet", "amber", "emerald"])
        r_fr.addWidget(self.spin_co_s)
        r_fr.addWidget(self.spin_co_e)
        r_fr.addWidget(self.combo_co_pos)
        r_fr.addWidget(self.combo_co_acc)
        form.addRow("Range/Pos:", r_fr)

        r_anc = QtWidgets.QHBoxLayout()
        self.edit_co_anchor = QtWidgets.QLineEdit()
        self.edit_co_anchor.setPlaceholderText("Selected object or x,y,z")
        b_pick = QtWidgets.QPushButton("From Selection")
        b_pick.clicked.connect(self.prefill_callout_from_selection)
        r_anc.addWidget(self.edit_co_anchor)
        r_anc.addWidget(b_pick)
        form.addRow("3D Anchor:", r_anc)

        r_btn = QtWidgets.QHBoxLayout()
        b_add_c = QtWidgets.QPushButton("+ Add Callout")
        b_add_c.clicked.connect(self.on_add_callout)
        b_del_c = QtWidgets.QPushButton("Delete")
        b_del_c.clicked.connect(self.on_delete_callout)
        r_btn.addWidget(b_add_c)
        r_btn.addWidget(b_del_c)
        form.addRow(r_btn)
        lay.addWidget(gb)

        return w

    def _build_export_tab(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        form = QtWidgets.QFormLayout()
        self.edit_title = QtWidgets.QLineEdit("Assembly Showcase")
        self.edit_title.textChanged.connect(self._on_export_meta_changed)
        self.edit_sub = QtWidgets.QLineEdit("Engineered in FreeCAD")
        self.edit_sub.textChanged.connect(self._on_export_meta_changed)
        form.addRow("Header Title:", self.edit_title)
        form.addRow("Subtitle:", self.edit_sub)

        self.combo_res = QtWidgets.QComboBox()
        self.combo_res.addItems(["1280x720 (HD)", "1920x1080 (Full HD)", "2560x1440 (QHD)", "3840x2160 (4K)"])
        form.addRow("Resolution:", self.combo_res)

        self.combo_bg = QtWidgets.QComboBox()
        self.combo_bg.addItems(["dark_studio", "light_studio", "current"])
        form.addRow("Background:", self.combo_bg)

        self.combo_fmt = QtWidgets.QComboBox()
        self.combo_fmt.addItems(["mp4", "gif", "png"])
        form.addRow("Format:", self.combo_fmt)

        self.chk_hide_cube = QtWidgets.QCheckBox("Hide Navigation Cube during render")
        self.chk_hide_cube.setChecked(True)
        form.addRow(self.chk_hide_cube)

        p_row = QtWidgets.QHBoxLayout()
        self.edit_outpath = QtWidgets.QLineEdit(os.path.expanduser("~/Desktop/freecad_showcase.mp4"))
        b_browse = QtWidgets.QPushButton("…")
        b_browse.setFixedWidth(34)
        b_browse.clicked.connect(self.on_browse_output)
        p_row.addWidget(self.edit_outpath)
        p_row.addWidget(b_browse)
        form.addRow("Output File:", p_row)

        lay.addLayout(form)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setValue(0)
        lay.addWidget(self.progress_bar)

        r_rec = QtWidgets.QHBoxLayout()
        self.btn_render = QtWidgets.QPushButton("● Record Video")
        self.btn_render.setStyleSheet("font-weight: bold; padding: 6px;")
        self.btn_render.clicked.connect(self.on_render_video)
        self.btn_cancel = QtWidgets.QPushButton("Cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._on_cancel_render)
        r_rec.addWidget(self.btn_render)
        r_rec.addWidget(self.btn_cancel)
        lay.addLayout(r_rec)

        r_io = QtWidgets.QHBoxLayout()
        b_exp_j = QtWidgets.QPushButton("Export Story JSON")
        b_exp_j.clicked.connect(self.on_export_json)
        b_imp_j = QtWidgets.QPushButton("Import Story JSON")
        b_imp_j.clicked.connect(self.on_import_json)
        r_io.addWidget(b_exp_j)
        r_io.addWidget(b_imp_j)
        lay.addLayout(r_io)

        backends = ", ".join(available_video_backends())
        lbl_b = QtWidgets.QLabel(f"Encoders available: {backends}")
        lbl_b.setWordWrap(True)
        lbl_b.setStyleSheet("color: gray; font-size: 11px;")
        lay.addWidget(lbl_b)
        lay.addStretch()

        return w

    # ---------------- UI REFRESH & SLOTS ----------------

    def _refresh_all_ui(self):
        p = self.project
        self.spin_total.blockSignals(True)
        self.spin_total.setValue(p.total_frames)
        self.spin_total.blockSignals(False)
        self.slider_frame.setMaximum(p.total_frames)
        self.spin_frame.setMaximum(p.total_frames)

        idx = self.combo_fps.findText(str(p.fps))
        if idx >= 0:
            self.combo_fps.setCurrentIndex(idx)

        self.edit_title.blockSignals(True)
        self.edit_title.setText(p.title)
        self.edit_title.blockSignals(False)
        self.edit_sub.blockSignals(True)
        self.edit_sub.setText(p.subtitle)
        self.edit_sub.blockSignals(False)

        self.list_cam.clear()
        for ck in p.camera_keys:
            self.list_cam.addItem(f"F{ck.frame:04d} | {ck.label or 'Key'} | FOV {ck.fov_deg:.0f}° ({ck.easing})")

        self.list_motion.clear()
        for mt in p.motion_tracks:
            objs = ",".join(mt.object_names[:2]) + ("…" if len(mt.object_names) > 2 else "")
            self.list_motion.addItem(f"[{mt.track_type}] {mt.name} (F{mt.start_frame}-{mt.end_frame}) → {objs}")
        for pt in p.param_tracks:
            self.list_motion.addItem(f"[param] {pt.owner_name}.{pt.prop_or_cell}: {pt.start_value}→{pt.end_value} (F{pt.start_frame}-{pt.end_frame})")

        self.list_callouts.clear()
        for co in p.callouts:
            self.list_callouts.addItem(f"F{co.start_frame}-{co.end_frame} | [{co.badge}] {co.title} ({co.position})")

        self._update_time_label()

    def _update_time_label(self):
        fps = max(1, self.project.fps)
        cur_s = (self.slider_frame.value() - 1) / float(fps)
        tot_s = self.project.total_frames / float(fps)
        self.lbl_time.setText(f"{cur_s:.1f}s / {tot_s:.1f}s")

    def _on_timeline_meta_changed(self):
        self.project.total_frames = self.spin_total.value()
        self.project.fps = int(self.combo_fps.currentText())
        self.slider_frame.setMaximum(self.project.total_frames)
        self.spin_frame.setMaximum(self.project.total_frames)
        self._update_time_label()
        self._persist()

    def _on_export_meta_changed(self):
        self.project.title = self.edit_title.text()
        self.project.subtitle = self.edit_sub.text()
        self._persist()

    def _ensure_engine(self):
        doc, _ = self._active_doc_and_view()
        if doc is None:
            return None
        if self.engine is None or self.engine.doc != doc:
            self.engine = ShowcaseEngine(doc, self.project)
        self.engine.project = self.project
        return self.engine

    def _on_frame_scrub(self, frame: int):
        self.spin_frame.blockSignals(True)
        self.spin_frame.setValue(frame)
        self.spin_frame.blockSignals(False)
        self._update_time_label()
        doc, view = self._active_doc_and_view()
        if doc is None or view is None:
            return
        eng = self._ensure_engine()
        if eng is not None:
            eng.apply_frame(frame, view=view)

    def on_toggle_play(self):
        if self._playing:
            self._stop_playback(restore=False)
        else:
            doc, view = self._active_doc_and_view()
            if doc is None or view is None:
                self.lbl_status.setText("Open a FreeCAD document first.")
                return
            self._ensure_engine()
            self._playing = True
            self.btn_play.setText("⏸ Pause")
            interval_ms = max(16, int(1000 / max(1, self.project.fps)))
            self._timer.start(interval_ms)

    def _stop_playback(self, restore=False):
        self._playing = False
        self._timer.stop()
        self.btn_play.setText("▶ Play")
        if restore and self.engine is not None:
            self.engine.restore_snapshot()

    def _on_playback_tick(self):
        nxt = self.slider_frame.value() + 1
        if nxt > self.project.total_frames:
            nxt = 1
        self.slider_frame.setValue(nxt)

    def on_restore_pose(self):
        self._stop_playback(restore=True)
        self.lbl_status.setText("Restored all objects & parameters to original CAD state.")

    # ---------------- CAMERA ACTIONS ----------------

    def on_capture_camera(self):
        doc, view = self._active_doc_and_view()
        if doc is None or view is None:
            self.lbl_status.setText("Open a 3D view first.")
            return
        eye, tgt, fov = read_view_camera(view)
        frame = self.slider_frame.value()
        lbl = self.edit_cam_lbl.text().strip() or f"Shot @ F{frame}"
        ease = self.combo_cam_ease.currentText()
        # Replace existing keyframe at same frame
        self.project.camera_keys = [k for k in self.project.camera_keys if k.frame != frame]
        self.project.camera_keys.append(CameraKeyframe(frame=frame, eye=eye, target=tgt, fov_deg=fov, label=lbl, easing=ease))
        self.project.sort_keys()
        self._persist()
        self._refresh_all_ui()
        self.lbl_status.setText(f"Captured camera keyframe '{lbl}' at frame {frame}.")

    def on_jump_camera(self):
        row = self.list_cam.currentRow()
        doc, view = self._active_doc_and_view()
        if row < 0 or row >= len(self.project.camera_keys) or view is None:
            return
        ck = self.project.camera_keys[row]
        set_view_camera(view, ck.eye, ck.target, ck.fov_deg)
        self.slider_frame.setValue(ck.frame)

    def on_delete_camera(self):
        row = self.list_cam.currentRow()
        if 0 <= row < len(self.project.camera_keys):
            self.project.camera_keys.pop(row)
            self._persist()
            self._refresh_all_ui()

    def on_add_turntable(self):
        doc, _ = self._active_doc_and_view()
        if doc is None:
            return
        self.on_restore_pose()
        keys = generate_turntable_keyframes(
            doc, 1, self.project.total_frames, steps=12, elev_deg=self.spin_orbit_elev.value()
        )
        self.project.camera_keys = keys
        self._persist()
        self._refresh_all_ui()
        self.lbl_status.setText(f"Built 360° turntable ({len(keys)} keyframes across {self.project.total_frames} frames).")

    # ---------------- MOTION ACTIONS ----------------

    def on_add_motion(self):
        sel = FreeCADGui.Selection.getSelection()
        if not sel:
            self.lbl_status.setText("Select one or more objects in the 3D view or Model tree first.")
            return
        self.on_restore_pose()
        mtype = self.combo_mtype.currentText()
        names = [o.Name for o in sel]
        lbl = sel[0].Label if len(sel) == 1 else f"{sel[0].Label} (+{len(sel)-1})"
        mt = MotionTrack(
            name=lbl,
            object_names=names,
            track_type=mtype,
            start_frame=self.spin_m_start.value(),
            end_frame=self.spin_m_end.value(),
            axis=[self.spin_mx.value(), self.spin_my.value(), self.spin_mz.value()],
            delta=[self.spin_mx.value(), self.spin_my.value(), self.spin_mz.value()],
            angle_deg=self.spin_m_angle.value(),
            end_transp=int(max(0, min(98, abs(self.spin_m_angle.value())))),
            return_back=self.chk_m_return.isChecked(),
        )
        self.project.motion_tracks.append(mt)
        self._persist()
        self._refresh_all_ui()
        self.lbl_status.setText(f"Added {mtype} track on {lbl}.")

    def on_auto_explode(self):
        doc, _ = self._active_doc_and_view()
        if doc is None:
            return
        self.on_restore_pose()
        sel = FreeCADGui.Selection.getSelection()
        targets = sel if sel else [o for o in doc.RootObjects if o.TypeId in ("App::Part", "Part::Feature", "PartDesign::Body")]
        if not targets:
            self.lbl_status.setText("No solid/assembly objects found to explode.")
            return
        tracks = build_auto_explode_tracks(doc, targets, self.spin_m_start.value(), self.spin_m_end.value(), scale=0.55, return_back=True)
        self.project.motion_tracks.extend(tracks)
        self._persist()
        self._refresh_all_ui()
        self.lbl_status.setText(f"Created {len(tracks)} radial exploded-view tracks (explode & reassemble).")

    def on_add_param_track(self):
        self.on_restore_pose()
        pt = ParamTrack(
            name=f"{self.edit_param_owner.text()}.{self.edit_param_cell.text()}",
            owner_name=self.edit_param_owner.text().strip(),
            prop_or_cell=self.edit_param_cell.text().strip(),
            start_frame=self.spin_m_start.value(),
            end_frame=self.spin_m_end.value(),
            start_value=self.spin_p_v0.value(),
            end_value=self.spin_p_v1.value(),
        )
        self.project.param_tracks.append(pt)
        self._persist()
        self._refresh_all_ui()
        self.lbl_status.setText(f"Added parameter driver for {pt.name}.")

    def on_delete_motion(self):
        row = self.list_motion.currentRow()
        n_m = len(self.project.motion_tracks)
        if 0 <= row < n_m:
            self.on_restore_pose()
            self.project.motion_tracks.pop(row)
        elif n_m <= row < n_m + len(self.project.param_tracks):
            self.on_restore_pose()
            self.project.param_tracks.pop(row - n_m)
        else:
            return
        self._persist()
        self._refresh_all_ui()

    # ---------------- CALLOUT ACTIONS ----------------

    def prefill_callout_from_selection(self):
        sel_ex = FreeCADGui.Selection.getSelectionEx()
        if not sel_ex:
            return
        se = sel_ex[0]
        obj = se.Object
        if not self.edit_co_title.text().strip():
            self.edit_co_title.setText(obj.Label)
        if se.PickedPoints:
            pt = se.PickedPoints[0]
            self.edit_co_anchor.setText(f"{pt.x:.1f}, {pt.y:.1f}, {pt.z:.1f}")
        else:
            self.edit_co_anchor.setText(obj.Name)

    def on_add_callout(self):
        raw_anc = self.edit_co_anchor.text().strip()
        anc_3d = None
        anc_obj = ""
        if "," in raw_anc:
            try:
                parts = [float(x.strip()) for x in raw_anc.split(",")]
                if len(parts) == 3:
                    anc_3d = parts
            except Exception:
                pass
        elif raw_anc:
            anc_obj = raw_anc

        co = CalloutItem(
            badge=self.edit_co_badge.text().strip(),
            title=self.edit_co_title.text().strip() or "Component",
            body=self.edit_co_body.text().strip(),
            start_frame=self.spin_co_s.value(),
            end_frame=self.spin_co_e.value(),
            anchor_3d=anc_3d,
            anchor_object=anc_obj,
            position=self.combo_co_pos.currentText(),
            accent=self.combo_co_acc.currentText(),
        )
        self.project.callouts.append(co)
        self._persist()
        self._refresh_all_ui()
        self.lbl_status.setText(f"Added 3D callout '{co.title}'.")

    def on_delete_callout(self):
        row = self.list_callouts.currentRow()
        if 0 <= row < len(self.project.callouts):
            self.project.callouts.pop(row)
            self._persist()
            self._refresh_all_ui()

    # ---------------- EXPORT ACTIONS ----------------

    def on_browse_output(self):
        fmt = self.combo_fmt.currentText()
        if fmt == "png":
            d = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose PNG Sequence Folder")
            if d:
                self.edit_outpath.setText(d)
        else:
            filt = "MP4 Video (*.mp4)" if fmt == "mp4" else "Animated GIF (*.gif)"
            p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Showcase Video", self.edit_outpath.text(), filt)
            if p:
                self.edit_outpath.setText(p)

    def _on_cancel_render(self):
        self._cancel_export = True

    def on_render_video(self):
        doc, view = self._active_doc_and_view()
        if doc is None or view is None:
            self.lbl_status.setText("Open a FreeCAD document with a 3D view first.")
            return

        self._stop_playback(restore=True)

        # Read export settings into project
        res_str = self.combo_res.currentText().split(" ")[0]
        w_s, h_s = res_str.split("x")
        self.project.width = int(w_s)
        self.project.height = int(h_s)
        self.project.bg_theme = self.combo_bg.currentText()
        self.project.hide_navicube = self.chk_hide_cube.isChecked()
        self.project.title = self.edit_title.text()
        self.project.subtitle = self.edit_sub.text()
        self._persist()

        fmt = self.combo_fmt.currentText()
        out_path = self.edit_outpath.text().strip()
        if fmt in ("mp4", "gif") and not out_path.lower().endswith("." + fmt):
            out_path = os.path.splitext(out_path)[0] + "." + fmt
            self.edit_outpath.setText(out_path)

        self._cancel_export = False
        self.btn_render.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setMaximum(self.project.total_frames)
        self.progress_bar.setValue(0)

        def on_prog(f, tot, msg):
            self.progress_bar.setValue(f)
            self.lbl_status.setText(msg)
            QtCore.QCoreApplication.processEvents()

        try:
            res = export_video(
                doc, view, self.project, out_path, fmt=fmt,
                progress_cb=on_prog, cancel_check=lambda: self._cancel_export
            )
            if res == "CANCELLED":
                self.lbl_status.setText("Video export cancelled.")
            else:
                self.lbl_status.setText(f"Saved showcase video: {res}")
        except Exception as e:
            self.lbl_status.setText(f"Export error: {e}")
            FreeCAD.Console.PrintError(f"[ShowcaseStudio] Export failed: {e}\n")
        finally:
            self.btn_render.setEnabled(True)
            self.btn_cancel.setEnabled(False)

    def on_export_json(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export Storyboard JSON", "", "Showcase JSON (*.json)")
        if p:
            with open(p, "w", encoding="utf-8") as fp:
                fp.write(self.project.to_json())
            self.lbl_status.setText(f"Exported storyboard to {p}")

    def on_import_json(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import Storyboard JSON", "", "Showcase JSON (*.json)")
        if p:
            with open(p, "r", encoding="utf-8") as fp:
                self.project = ShowcaseProject.from_json(fp.read())
            self._persist()
            self._refresh_all_ui()
            self.lbl_status.setText(f"Imported storyboard from {p}")


def open_studio_dock() -> ShowcaseStudioDock:
    global _DOCK_INSTANCE
    mw = FreeCADGui.getMainWindow()
    if _DOCK_INSTANCE is None:
        _DOCK_INSTANCE = ShowcaseStudioDock(mw)
        if mw is not None:
            mw.addDockWidget(AlignRight, _DOCK_INSTANCE)
    else:
        _DOCK_INSTANCE.sync_with_active_document()
    _DOCK_INSTANCE.show()
    _DOCK_INSTANCE.raise_()
    return _DOCK_INSTANCE
