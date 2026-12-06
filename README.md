# ShowcaseStudio — Native Assembly Animation & HD Video Recorder Workbench for FreeCAD

[![FreeCAD](https://img.shields.io/badge/FreeCAD-1.0%20%7C%2026.3%2B-blue)](https://www.freecad.org/)
[![License: LGPL-2.1](https://img.shields.io/badge/License-LGPL--2.1--or--later-green.svg)](LICENSE)

**ShowcaseStudio** is an open-source native FreeCAD Workbench for animating CAD assemblies, attaching 3D-tracked engineering callout cards, and recording HD/4K **MP4 (H.264)**, **Animated GIF**, or **PNG sequences** directly inside FreeCAD — with zero export/re-import roundtrips.

![ShowcaseStudio FreeCAD Workbench UI](test_output/showcasestudio_workbench_ui.png)

## Features
- **Camera Storyboard:** Capture any 3D viewport angle as a keyframe with quintic smoothstep or linear easing, plus a **1-click 360° Turntable** preset that auto-frames your assembly.
- **Non-Destructive Assembly Motion:** Add **Rotate**, **Translate / Explode**, **Fade (Transparency)**, and **Visibility** tracks to any object or `App::Part`, plus **1-click Auto-Explode** (radial explode & smooth reassembly). Original CAD placements are always snapshotted and restored automatically.
- **Parametric Spreadsheet & VarSet Drivers:** Sweep any numeric Spreadsheet cell or `VarSet` property across frames to animate live parametric mechanisms.
- **3D-Tracked Callout Cards:** Attach sleek glassmorphic explanation cards with leader lines locked to static 3D coordinates or dynamically following moving parts.
- **Built-In MP4 / GIF / PNG Exporter:** Encodes directly via FreeCAD's bundled **PyAV (`av`)** H.264 encoder (with automatic `ffmpeg` CLI fallback), studio dark/light background themes, and NaviCube auto-hiding.
- **Document-Embedded Persistence:** Your entire storyboard saves directly inside your `.FCStd` file (plus JSON template import/export).

## Installation (FreeCAD 1.x / 26.x+)
Clone or copy this repository into your FreeCAD user `Mod` directory:
- **Windows:** `%APPDATA%\FreeCAD\Mod\ShowcaseStudio`
- **Linux:** `~/.local/share/FreeCAD/Mod/ShowcaseStudio`
- **macOS:** `~/Library/Application Support/FreeCAD/Mod/ShowcaseStudio`

Restart FreeCAD and select **Showcase Studio** from the Workbench dropdown.

## Companion Open-Source Projects
- **[FluidPipeStudio](https://github.com/jeanvilain666-bot/FluidPipeStudio)** — Parametric Port-Mate Pipe Router, B-Rep Flow Continuity Auditor & Pure-Headless Coin3D BOM Thumbnailer for FreeCAD.
- **[H2-ICE-WaterReactor](https://github.com/jeanvilain666-bot/H2-ICE-WaterReactor)** — Open-source 1.6 L Direct-Injection Hydrogen ICE + On-Board 6 bar Al–H₂O Reactor Powertrain designed and animated with these tools.

## Feedback & Contributions
Bug reports, pull requests, and feature ideas from the FreeCAD community are warmly welcome!
