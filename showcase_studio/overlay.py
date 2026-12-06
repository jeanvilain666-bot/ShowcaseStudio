"""Pillow RGBA overlay compositor for 3D-tracked callout cards, header plaques & fades."""

import os
from typing import Optional, Tuple, List

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except Exception:
    HAS_PIL = False

from .model import ShowcaseProject, CalloutItem
from .camera_utils import project_3d_to_2d


ACCENT_PALETTE = {
    "brass":   (222, 180,  92),
    "cyan":    ( 74, 204, 255),
    "violet":  (166, 132, 255),
    "amber":   (255, 194,  96),
    "emerald": ( 52, 211, 153),
}

COL_BG    = (11, 15, 23)
COL_BDIM  = (170, 134, 66)
COL_TEXT  = (244, 240, 232)
COL_SUB   = (200, 206, 218)


def _find_font(candidates: List[str], size: int):
    if not HAS_PIL:
        return None
    search_dirs = [
        r"C:\Windows\Fonts",
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/truetype/liberation",
        "/System/Library/Fonts",
        "/Library/Fonts",
    ]
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        for fn in candidates:
            p = os.path.join(d, fn)
            if os.path.exists(p):
                try:
                    return ImageFont.truetype(p, size)
                except Exception:
                    pass
    return ImageFont.load_default()


def _load_fonts(scale: float):
    return {
        "bold": _find_font(["segoeuib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Helvetica.ttc"], max(11, int(16 * scale))),
        "reg":  _find_font(["segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Helvetica.ttc"], max(10, int(15 * scale))),
        "mono": _find_font(["consolab.ttf", "DejaVuSansMono-Bold.ttf", "LiberationMono-Bold.ttf"], max(9, int(12 * scale))),
    }


def _fade_alpha(frame: int, f0: int, f1: int, fi: int = 8, fo: int = 8) -> float:
    if frame < f0 or frame > f1:
        return 0.0
    a = 1.0
    if fi > 0 and frame < f0 + fi:
        a = min(a, (frame - f0) / float(fi))
    if fo > 0 and frame > f1 - fo:
        a = min(a, (f1 - frame) / float(fo))
    a = max(0.0, min(1.0, a))
    return a * a * (3.0 - 2.0 * a)


def _wrap_text(draw, text: str, font, max_w: int) -> List[str]:
    lines, cur = [], ""
    for w in text.split():
        test = (cur + " " + w).strip()
        bb = draw.textbbox((0, 0), test, font=font)
        if (bb[2] - bb[0]) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _card_box_for_slot(slot: str, width: int, height: int, scale: float, slot_offset_idx: int = 0) -> Tuple[int, int, int, int]:
    cw = int(410 * scale)
    ch = int(112 * scale)
    m = int(24 * scale)
    hdr_h = int(78 * scale)
    dy = slot_offset_idx * int(ch + 12 * scale)

    if slot == "top_left":
        return (m, hdr_h + m // 2 + dy, m + cw, hdr_h + m // 2 + ch + dy)
    if slot == "top_right":
        return (width - m - cw, m + dy, width - m, m + ch + dy)
    if slot == "top_center":
        x0 = (width - cw) // 2
        return (x0, hdr_h + m // 2 + dy, x0 + cw, hdr_h + m // 2 + ch + dy)
    if slot == "bottom_right":
        return (width - m - cw, height - m - ch - dy, width - m, height - m - dy)
    if slot == "bottom_center":
        x0 = (width - cw) // 2
        return (x0, height - m - ch - dy, x0 + cw, height - m - dy)
    # Default: bottom_left
    return (m, height - m - ch - dy, m + cw, height - m - dy)


def composite_frame_overlay(
    img,
    frame: int,
    project: ShowcaseProject,
    cam_pose: Optional[Tuple[List[float], List[float], float]],
    engine=None,
):
    """Apply header plaque, 3D-tracked callout cards, progress strip & fades onto a PIL Image."""
    if not HAS_PIL:
        return img

    w, h = img.size
    scale = h / 720.0
    fonts = _load_fonts(scale)

    base = img.convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)

    # 1. Top-left header title plaque
    if project.show_header and (project.title or project.subtitle):
        m = int(24 * scale)
        bw = int(min(w * 0.52, 590 * scale))
        bh = int(52 * scale)
        draw.rounded_rectangle(
            [m, int(18 * scale), m + bw, int(18 * scale) + bh],
            radius=int(8 * scale),
            fill=(*COL_BG, 206),
            outline=(*COL_BDIM, 195),
            width=max(1, int(1.2 * scale)),
        )
        draw.text((m + int(14 * scale), int(24 * scale)), project.subtitle.upper(), font=fonts["mono"], fill=(*ACCENT_PALETTE["brass"], 248))
        draw.text((m + int(14 * scale), int(42 * scale)), project.title, font=fonts["bold"], fill=(*COL_TEXT, 250))

    # 2. 3D-tracked callout cards
    slot_counts = {}
    for co in project.callouts:
        if not co.enabled:
            continue
        alpha = _fade_alpha(frame, co.start_frame, co.end_frame, fi=8, fo=8)
        if alpha <= 0.01:
            continue

        s_idx = slot_counts.get(co.position, 0)
        slot_counts[co.position] = s_idx + 1
        box = _card_box_for_slot(co.position, w, h, scale, s_idx)
        accent = ACCENT_PALETTE.get(co.accent, ACCENT_PALETTE["brass"])

        # Resolve 3D world anchor (dynamic moving object or fixed 3D point)
        anchor_3d = None
        if co.anchor_object and engine is not None:
            anchor_3d = engine.get_dynamic_anchor(co.anchor_object)
        if anchor_3d is None and co.anchor_3d is not None:
            anchor_3d = co.anchor_3d

        x0, y0, x1, y1 = box
        if anchor_3d is not None and cam_pose is not None:
            ax, ay = project_3d_to_2d(anchor_3d, cam_pose[0], cam_pose[1], cam_pose[2], w, h)
            if 12 <= ax <= w - 12 and 12 <= ay <= h - 12:
                if ay > y1 + 10:
                    sx, sy = max(x0 + 20, min(x1 - 20, ax)), y1
                elif ay < y0 - 10:
                    sx, sy = max(x0 + 20, min(x1 - 20, ax)), y0
                elif ax > x1:
                    sx, sy = x1, max(y0 + 18, min(y1 - 18, ay))
                else:
                    sx, sy = x0, max(y0 + 18, min(y1 - 18, ay))
                mid_y = sy + (ay - sy) * 0.45
                lw = max(2, int(2 * scale))
                draw.line([(sx, sy), (sx, mid_y), (ax, ay)], fill=(*accent, int(225 * alpha)), width=lw)
                ro = int(7 * scale)
                ri = int(3 * scale)
                draw.ellipse([ax - ro, ay - ro, ax + ro, ay + ro], outline=(*accent, int(240 * alpha)), width=lw)
                draw.ellipse([ax - ri, ay - ri, ax + ri, ay + ri], fill=(*COL_TEXT, int(250 * alpha)))

        # Card body
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=int(10 * scale),
            fill=(*COL_BG, int(214 * alpha)),
            outline=(*accent, int(220 * alpha)),
            width=max(1, int(2 * scale)),
        )
        draw.rounded_rectangle(
            [x0 + 2, y0 + int(8 * scale), x0 + int(6 * scale), y1 - int(8 * scale)],
            radius=2,
            fill=(*accent, int(248 * alpha)),
        )

        tx = x0 + int(16 * scale)
        ty = y0 + int(10 * scale)
        if co.badge:
            bb = draw.textbbox((0, 0), co.badge, font=fonts["mono"])
            bw = (bb[2] - bb[0]) + int(14 * scale)
            bh = int(20 * scale)
            draw.rounded_rectangle(
                [tx, ty + 1, tx + bw, ty + 1 + bh],
                radius=4,
                fill=(*accent, int(52 * alpha)),
                outline=(*accent, int(215 * alpha)),
                width=1,
            )
            draw.text((tx + int(7 * scale), ty + int(4 * scale)), co.badge, font=fonts["mono"], fill=(*accent, int(255 * alpha)))
            tx_t = tx + bw + int(9 * scale)
        else:
            tx_t = tx

        draw.text((tx_t, ty), co.title, font=fonts["bold"], fill=(*COL_TEXT, int(255 * alpha)))
        by = ty + int(26 * scale)
        line_h = int(19 * scale)
        for ln in _wrap_text(draw, co.body, fonts["reg"], (x1 - x0) - int(30 * scale))[:3]:
            draw.text((x0 + int(16 * scale), by), ln, font=fonts["reg"], fill=(*COL_SUB, int(245 * alpha)))
            by += line_h

    # 3. Bottom progress bar
    if project.show_progress_bar:
        bar_h = max(3, int(5 * scale))
        draw.rectangle([0, h - bar_h, w, h], fill=(10, 14, 20, 190))
        prog = frame / float(max(1, project.total_frames))
        draw.rectangle([0, h - bar_h, int(w * prog), h], fill=(*ACCENT_PALETTE["brass"], 235))

    out = Image.alpha_composite(base, ov).convert("RGB")

    # 4. Global fade-in / fade-out
    if project.fade_in_frames > 0 and frame <= project.fade_in_frames:
        fac = frame / float(project.fade_in_frames)
        out = Image.blend(Image.new("RGB", (w, h), (0, 0, 0)), out, fac)
    elif project.fade_out_frames > 0 and frame > project.total_frames - project.fade_out_frames:
        rem = max(0, project.total_frames - frame)
        fac = rem / float(project.fade_out_frames)
        out = Image.blend(Image.new("RGB", (w, h), (0, 0, 0)), out, fac)

    return out
