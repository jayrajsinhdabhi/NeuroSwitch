"""
NeuroSwitch — Unified BCI Waveform + Gaze Control Interface.

Combines:
  - Live ADS1115 EEG/EOG waveform & hardware blink events from NeuroSwitchCapture.ino
    (no firmware changes required; auto-detects COM port or simulates if unplugged)
  - 1080p MediaPipe VIDEO mode + 3D Head / Hybrid / Pure Eye gaze control
  - 4-box (2x2) and 6-box (3x2) NeuroSwitch action tiles ([g] toggle)
  - Soft dwell + 35px border hysteresis + 5s stare-to-click + hardware double-blink click
  - Styled in the NeuroSwitch poster palette (deep sage, mint, cream, maroon)

Controls:
  g       - Toggle 4-BOX (2x2) <-> 6-BOX (3x2)
  h       - Cycle mode: 3D HEAD -> HYBRID -> PURE EYE
  t       - Toggle dwell click time: 5.0s <-> 1.5s
  Space   - Start Guided Accuracy Test (PASS/MISS + zone breakdown)
  f       - Return to Live Control mode
  r       - Quick re-center (look at center REST circle & press 'r')
  k       - Run stability-gated 9-point calibration
  [ / ]   - Adjust One Euro smoothing
  q / Esc - Quit
"""

import argparse
import datetime
import os
import random
import sys
import time

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

# Import shared gaze engine from ../code/eye_cursor_control.py
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_DIR = os.path.join(ROOT_DIR, "code")
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

import eye_cursor_control as ecc
from signal_reader import BUFFER_SECONDS, NeuroSwitchSignalReader

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "neuroswitch_session_log.txt")

# NeuroSwitch Poster Color Palette (BGR for OpenCV) — Dec 03 Mint / Sage / Cream / Maroon
BG_FOREST    = (30, 38, 30)      # deep sage-forest background
HEADER_BG    = (24, 32, 24)      # darker forest bar
WAVE_BG      = (22, 28, 22)      # waveform strip background
CARD_SAGE    = (50, 62, 50)      # resting tile fill
CARD_HOVER   = (66, 86, 66)      # hovered tile fill
CARD_TARGET  = (64, 92, 60)      # highlighted challenge target
CARD_ACTIVE  = (62, 108, 72)     # toggled ON tile
CARD_MAROON  = (56, 36, 118)     # maroon accent (Emergency / double-blink / miss)
MINT_BRIGHT  = (175, 232, 165)   # primary mint highlight
MINT_SOFT    = (145, 198, 145)   # secondary sage-mint
CREAM_TEXT   = (238, 244, 240)   # crisp warm cream text
SAGE_MUTED   = (155, 174, 158)   # subtle caption text
BORDER_SAGE  = (82, 102, 84)     # subtle tile border
MAROON_LINE  = (78, 52, 165)     # bright maroon for waveform blink markers

TILES_4 = [
    {"id": 0, "col": "LEFT",  "row": "TOP",    "title": "LIGHTS",     "sub": "Toggle Room Lamp",  "urgent": False},
    {"id": 1, "col": "RIGHT", "row": "TOP",    "title": "CALL HELP",  "sub": "Alert Caregiver",   "urgent": False},
    {"id": 2, "col": "LEFT",  "row": "BOTTOM", "title": "TV / MEDIA", "sub": "Play / Pause",      "urgent": False},
    {"id": 3, "col": "RIGHT", "row": "BOTTOM", "title": "EMERGENCY",  "sub": "Urgent Assist",     "urgent": True},
]

TILES_6 = [
    {"id": 0, "col": "LEFT",   "row": "TOP",    "title": "LIGHTS",     "sub": "Toggle Room Lamp", "urgent": False},
    {"id": 1, "col": "CENTER", "row": "TOP",    "title": "CALL HELP",  "sub": "Alert Caregiver",  "urgent": False},
    {"id": 2, "col": "RIGHT",  "row": "TOP",    "title": "WHEELCHAIR", "sub": "Drive Controls",   "urgent": False},
    {"id": 3, "col": "LEFT",   "row": "BOTTOM", "title": "TV / MEDIA", "sub": "Play / Pause",     "urgent": False},
    {"id": 4, "col": "CENTER", "row": "BOTTOM", "title": "WATER",      "sub": "Request Drink",    "urgent": False},
    {"id": 5, "col": "RIGHT",  "row": "BOTTOM", "title": "EMERGENCY",  "sub": "Urgent Assist",    "urgent": True},
]

MODES = ("3D HEAD", "HYBRID", "PURE EYE")
HEAD_DIRECT_GAIN_X = 2.6
HEAD_DIRECT_GAIN_Y = 3.0
HEAD_EYE_NUDGE = 0.20

REST_RADIUS_PX = 68
HYSTERESIS_PX = 35
DWELL_DECAY_RATE = 0.55
TRIALS_PER_TILE = 2
FEEDBACK_SEC = 0.65
WIN_NAME = "NeuroSwitch — BCI & Gaze Interface"


def compute_layout(sw: int, sh: int, cols: int = 2):
    top_bar = 76
    bot_bar = 40
    wave_h = 182
    wave_rect = (24, sh - bot_bar - wave_h - 8, sw - 24, sh - bot_bar - 8)

    pad_x = int(sw * 0.03)
    pad_y = 18
    gap_x = int(sw * (0.028 if cols == 2 else 0.020))
    gap_y = 22

    grid_top = top_bar + pad_y
    grid_bot = wave_rect[1] - 18
    usable_w = sw - 2 * pad_x - (cols - 1) * gap_x
    usable_h = grid_bot - grid_top - gap_y
    tw = usable_w // cols
    th = usable_h // 2

    rects = []
    for i in range(cols * 2):
        r, c = divmod(i, cols)
        x1 = pad_x + c * (tw + gap_x)
        y1 = grid_top + r * (th + gap_y)
        rects.append((x1, y1, x1 + tw, y1 + th))
    center = (sw // 2, grid_top + th + gap_y // 2)
    return rects, center, wave_rect


def draw_rounded_rect(img, x1, y1, x2, y2, color, radius=20, thickness=-1):
    r = min(radius, (x2 - x1) // 2, (y2 - y1) // 2)
    if thickness < 0:
        cv2.rectangle(img, (x1 + r, y1), (x2 - r, y2), color, -1)
        cv2.rectangle(img, (x1, y1 + r), (x2, y2 - r), color, -1)
        cv2.circle(img, (x1 + r, y1 + r), r, color, -1)
        cv2.circle(img, (x2 - r, y1 + r), r, color, -1)
        cv2.circle(img, (x1 + r, y2 - r), r, color, -1)
        cv2.circle(img, (x2 - r, y2 - r), r, color, -1)
    else:
        cv2.line(img, (x1 + r, y1), (x2 - r, y1), color, thickness)
        cv2.line(img, (x1 + r, y2), (x2 - r, y2), color, thickness)
        cv2.line(img, (x1, y1 + r), (x1, y2 - r), color, thickness)
        cv2.line(img, (x2, y1 + r), (x2, y2 - r), color, thickness)
        cv2.ellipse(img, (x1 + r, y1 + r), (r, r), 180, 0, 90, color, thickness)
        cv2.ellipse(img, (x2 - r, y1 + r), (r, r), 270, 0, 90, color, thickness)
        cv2.ellipse(img, (x1 + r, y2 - r), (r, r), 90, 0, 90, color, thickness)
        cv2.ellipse(img, (x2 - r, y2 - r), (r, r), 0, 0, 90, color, thickness)


def hit_tile_hysteresis(x: float, y: float, rects, center, current_idx: int) -> int:
    if float(np.hypot(x - center[0], y - center[1])) <= REST_RADIUS_PX:
        return -1
    if 0 <= current_idx < len(rects):
        x1, y1, x2, y2 = rects[current_idx]
        if (x1 - HYSTERESIS_PX) <= x <= (x2 + HYSTERESIS_PX) and (y1 - HYSTERESIS_PX) <= y <= (y2 + HYSTERESIS_PX):
            return current_idx
    for i, (x1, y1, x2, y2) in enumerate(rects):
        if x1 <= x <= x2 and y1 <= y <= y2:
            return i
    return -1


def _analyze_eeg_window(samples, fs: int = 250):
    """Compute high-pass trace, 8-13Hz alpha band + envelope, and 1-40Hz FFT spectrum."""
    arr = np.asarray(samples, dtype=np.float64)
    n = len(arr)
    if n < 64:
        return None
    centered = arr - float(np.mean(arr))
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    spec = np.fft.rfft(centered)

    # 1 Hz high-pass
    hp_spec = spec.copy()
    hp_spec[freqs < 1.0] = 0.0
    hp = np.fft.irfft(hp_spec, n=n)

    # 8-13 Hz alpha band + analytic envelope
    alpha_mask = (freqs >= 8.0) & (freqs <= 13.0)
    alpha_spec = np.zeros_like(spec)
    alpha_spec[alpha_mask] = spec[alpha_mask]
    alpha = np.fft.irfft(alpha_spec, n=n)

    # Simple Hilbert envelope via FFT
    full_fft = np.fft.fft(alpha)
    h = np.zeros(n)
    h[0] = 1.0
    if n % 2 == 0:
        h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[1:(n + 1) // 2] = 2.0
    env = np.abs(np.fft.ifft(full_fft * h))

    # Spectrum (1..40 Hz)
    window = np.hanning(n)
    w_spec = np.abs(np.fft.rfft(centered * window)) * (2.0 / max(float(np.sum(window)), 1e-6))
    band_mask = (freqs >= 1.0) & (freqs <= 40.0)
    s_freqs = freqs[band_mask]
    s_amps = w_spec[band_mask]

    alpha_band_mask = (s_freqs >= 8.0) & (s_freqs <= 13.0)
    total_pow = float(np.sum(s_amps ** 2)) + 1e-12
    alpha_pow = float(np.sum(s_amps[alpha_band_mask] ** 2))
    alpha_ratio = alpha_pow / total_pow
    alpha_rms = float(np.sqrt(np.mean(alpha ** 2)))
    peak_hz = float(s_freqs[int(np.argmax(s_amps))]) if len(s_amps) else 0.0

    return hp, alpha, env, s_freqs, s_amps, alpha_ratio, alpha_rms, peak_hz


def draw_waveform_panel(canvas, wave_rect, samples, marks, sig_status, single_n, double_n):
    x1, y1, x2, y2 = wave_rect
    draw_rounded_rect(canvas, x1, y1, x2, y2, WAVE_BG, radius=16)
    draw_rounded_rect(canvas, x1, y1, x2, y2, BORDER_SAGE, radius=16, thickness=1)

    analysis = _analyze_eeg_window(samples)

    # Top strip header + poster-style metrics
    cv2.putText(canvas, "EEG SIGNAL", (x1 + 18, y1 + 24),
                cv2.FONT_HERSHEY_SIMPLEX, 0.56, MINT_BRIGHT, 2)
    if analysis is not None:
        hp, alpha, env, s_freqs, s_amps, alpha_ratio, alpha_rms, peak_hz = analysis
        metrics_txt = (
            f"{sig_status}  |  Alpha/Total: {alpha_ratio:.2f}  |  "
            f"Alpha RMS: {alpha_rms * 1000:.1f} mV  |  Peak: {peak_hz:.1f} Hz  |  "
            f"Blinks: {single_n} (1x) / {double_n} (2x)"
        )
    else:
        metrics_txt = f"{sig_status}  |  Waiting for samples..."
    cv2.putText(canvas, metrics_txt, (x1 + 140, y1 + 24),
                cv2.FONT_HERSHEY_SIMPLEX, 0.46, SAGE_MUTED, 1)

    # 3 poster-style sub-panels: [1] Raw/HP Waveform | [2] Alpha (8-13Hz) + Envelope | [3] Spectrum (green alpha band)
    pad = 14
    gap = 14
    py1, py2 = y1 + 48, y2 - 12
    ph = max(1, py2 - py1)
    total_w = (x2 - x1) - 2 * pad - 2 * gap
    pw = total_w // 3
    boxes = [
        (x1 + pad, py1, x1 + pad + pw, py2, "EEG / EOG (1 Hz HP)"),
        (x1 + pad + pw + gap, py1, x1 + pad + 2 * pw + gap, py2, "Alpha Band (8-13 Hz) + Envelope"),
        (x1 + pad + 2 * (pw + gap), py1, x2 - pad, py2, "Spectrum 1-40 Hz (Mint = Alpha)"),
    ]

    for bx1, by1, bx2, by2, title in boxes:
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), (18, 24, 18), -1)
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), (48, 62, 50), 1)
        cv2.putText(canvas, title, (bx1 + 6, by1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.40, CREAM_TEXT, 1)
        for frac in (0.25, 0.5, 0.75):
            gy = by1 + int(ph * frac)
            cv2.line(canvas, (bx1, gy), (bx2, gy), (32, 42, 34), 1)

    if analysis is None:
        return

    # Panel 1: 1 Hz High-Pass EEG/EOG + hardware blink markers
    b1x1, b1y1, b1x2, b1y2, _ = boxes[0]
    b1w = max(1, b1x2 - b1x1)
    for age_sec, kind in marks:
        frac = 1.0 - (age_sec / BUFFER_SECONDS)
        if 0.0 <= frac <= 1.0:
            mx = b1x1 + int(frac * b1w)
            mcol = MAROON_LINE if kind == "DOUBLE" else MINT_SOFT
            cv2.line(canvas, (mx, b1y1), (mx, b1y2), mcol, 2)
            cv2.putText(canvas, "2x" if kind == "DOUBLE" else "1x", (mx + 3, b1y1 + 13),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, mcol, 1)
    span1 = max(0.15, float(np.percentile(np.abs(hp), 98)) * 1.35)
    step1 = max(1, len(hp) // b1w)
    sub1 = hp[::step1]
    xs1 = np.linspace(b1x1, b1x2, len(sub1)).astype(np.int32)
    ys1 = np.clip(b1y1 + (0.5 - sub1 / (2.0 * span1)) * ph, b1y1, b1y2).astype(np.int32)
    cv2.polylines(canvas, [np.column_stack((xs1, ys1)).reshape(-1, 1, 2)], False, (220, 175, 95), 1, cv2.LINE_AA)

    # Panel 2: Alpha band (8-13 Hz) + Maroon Envelope
    b2x1, b2y1, b2x2, b2y2, _ = boxes[1]
    b2w = max(1, b2x2 - b2x1)
    span2 = max(0.05, float(np.percentile(env, 98)) * 1.35)
    step2 = max(1, len(alpha) // b2w)
    sub_a = alpha[::step2]
    sub_e = env[::step2]
    xs2 = np.linspace(b2x1, b2x2, len(sub_a)).astype(np.int32)
    ys_a = np.clip(b2y1 + (0.5 - sub_a / (2.0 * span2)) * ph, b2y1, b2y2).astype(np.int32)
    ys_e = np.clip(b2y1 + (0.5 - sub_e / (2.0 * span2)) * ph, b2y1, b2y2).astype(np.int32)
    cv2.polylines(canvas, [np.column_stack((xs2, ys_a)).reshape(-1, 1, 2)], False, (220, 175, 95), 1, cv2.LINE_AA)
    cv2.polylines(canvas, [np.column_stack((xs2, ys_e)).reshape(-1, 1, 2)], False, MAROON_LINE, 2, cv2.LINE_AA)

    # Panel 3: FFT Spectrum (1-40 Hz) with mint-shaded 8-13 Hz Alpha band
    b3x1, b3y1, b3x2, b3y2, _ = boxes[2]
    b3w = max(1, b3x2 - b3x1)
    ax1 = b3x1 + int(((8.0 - 1.0) / 39.0) * b3w)
    ax2 = b3x1 + int(((13.0 - 1.0) / 39.0) * b3w)
    cv2.rectangle(canvas, (ax1, b3y1), (ax2, b3y2), (42, 74, 48), -1)
    if len(s_amps) >= 2:
        max_a = max(1e-4, float(np.max(s_amps)) * 1.15)
        xs3 = (b3x1 + ((s_freqs - 1.0) / 39.0) * b3w).astype(np.int32)
        ys3 = np.clip(b3y2 - (s_amps / max_a) * (ph - 6) - 3, b3y1, b3y2).astype(np.int32)
        cv2.polylines(canvas, [np.column_stack((xs3, ys3)).reshape(-1, 1, 2)], False, MINT_BRIGHT, 2, cv2.LINE_AA)


def render_app(
    sw, sh, tiles, rects, center, wave_rect,
    gaze_x, gaze_y, hovered_idx, state, target_idx,
    dwell_accum, dwell_sec, feedback, trial_idx, total_trials,
    trial_log, active_tiles, mode_name, min_cutoff, calib_model,
    face_found, cam_thumb, sig_snapshot
):
    canvas = np.full((sh, sw, 3), BG_FOREST, dtype=np.uint8)
    dwell_prog = min(1.0, dwell_accum / max(dwell_sec, 0.1))
    grid_size = len(tiles)
    samples, marks, sig_status, single_n, double_n = sig_snapshot

    # Top header bar
    cv2.rectangle(canvas, (0, 0), (sw, 72), HEADER_BG, -1)
    cv2.line(canvas, (0, 72), (sw, 72), BORDER_SAGE, 1)
    cv2.putText(canvas, "NEUROSWITCH", (26, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.92, MINT_BRIGHT, 2)
    cv2.putText(canvas, f"BCI + Gaze Control ({grid_size}-Box)", (26, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.48, SAGE_MUTED, 1)

    cal_lbl = f"Calib v4 ({calib_model['mae_x']:.0f}x{calib_model['mae_y']:.0f}px)" if calib_model else "NO CALIB [k]"
    cv2.putText(
        canvas,
        f"Mode: {mode_name}  |  Dwell: {dwell_sec:.1f}s  |  {cal_lbl}  |  1Euro: {min_cutoff:.2f}Hz  |  Face: {'OK' if face_found else 'LOST'}",
        (300, 44),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.50,
        MINT_SOFT if face_found else MAROON_LINE,
        1,
    )

    if cam_thumb is not None:
        th, tw = cam_thumb.shape[:2]
        x0, y0 = sw - tw - 16, 6
        canvas[y0:y0 + th, x0:x0 + tw] = cam_thumb
        cv2.rectangle(canvas, (x0, y0), (x0 + tw, y0 + th), BORDER_SAGE, 1)

    if state == "RESULTS":
        passed = [t for t in trial_log if t["passed"]]
        pct = 100.0 * len(passed) / max(1, len(trial_log))
        avg_t = float(np.mean([t["time_sec"] for t in passed])) if passed else 0.0

        bx1, by1, bx2, by2 = int(sw * 0.14), 100, int(sw * 0.86), wave_rect[1] - 20
        draw_rounded_rect(canvas, bx1, by1, bx2, by2, HEADER_BG, radius=22)
        draw_rounded_rect(canvas, bx1, by1, bx2, by2, MINT_BRIGHT, radius=22, thickness=2)

        cv2.putText(canvas, f"NEUROSWITCH {grid_size}-BOX ACCURACY RESULTS", (bx1 + 42, by1 + 54),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.92, MINT_BRIGHT, 2)
        cv2.putText(canvas, f"Pass Rate: {len(passed)} / {len(trial_log)} ({pct:.0f}%)   |   Avg: {avg_t:.2f}s   |   Mode: {mode_name}",
                    (bx1 + 42, by1 + 108), cv2.FONT_HERSHEY_SIMPLEX, 0.78, CREAM_TEXT, 2)

        zones = [("LEFT", "col"), ("RIGHT", "col"), ("TOP", "row"), ("BOTTOM", "row")] if grid_size == 4 else [
            ("LEFT", "col"), ("CENTER", "col"), ("RIGHT", "col"), ("TOP", "row"), ("BOTTOM", "row")
        ]
        n_z = len(zones)
        col_w = (bx2 - bx1 - 84 - (n_z - 1) * 14) // n_z
        for idx_z, (zname, zkey) in enumerate(zones):
            sub = [t for t in trial_log if t[zkey] == zname]
            p = sum(1 for t in sub if t["passed"])
            zpct = 100.0 * p / max(1, len(sub))
            rx1 = bx1 + 42 + idx_z * (col_w + 14)
            ry1 = by1 + 150
            draw_rounded_rect(canvas, rx1, ry1, rx1 + col_w, ry1 + 120, CARD_SAGE, radius=14)
            col_c = MINT_BRIGHT if zpct >= 75 else MAROON_LINE
            cv2.putText(canvas, zname, (rx1 + 16, ry1 + 38), cv2.FONT_HERSHEY_SIMPLEX, 0.62, SAGE_MUTED, 2)
            cv2.putText(canvas, f"{p}/{len(sub)} ({zpct:.0f}%)", (rx1 + 16, ry1 + 90),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.78, col_c, 2)

        cv2.putText(canvas, "Press [Space] again  |  [f] Live Control  |  [g] 4/6-Box  |  [h] Mode  |  [q] Quit",
                    (bx1 + 42, by2 - 26), cv2.FONT_HERSHEY_SIMPLEX, 0.56, CREAM_TEXT, 1)
    else:
        for i, tile in enumerate(tiles):
            x1, y1, x2, y2 = rects[i]
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2

            is_target = (state == "CHALLENGE" and i == target_idx)
            is_hovered = (i == hovered_idx)
            is_active = (state == "FREE" and tile["id"] in active_tiles)

            bg = CARD_MAROON if tile["urgent"] else CARD_SAGE
            border = MAROON_LINE if tile["urgent"] else BORDER_SAGE
            b_thick = 2

            if feedback and feedback["tile"] == i:
                bg = CARD_ACTIVE if feedback["ok"] else CARD_MAROON
                border = CREAM_TEXT
                b_thick = 4
            elif is_target:
                bg = CARD_TARGET
                border = MINT_BRIGHT
                b_thick = 4
            elif is_active:
                bg = CARD_ACTIVE
                border = MINT_BRIGHT
                b_thick = 3
            elif is_hovered:
                bg = (72, 46, 138) if tile["urgent"] else CARD_HOVER
                border = MINT_BRIGHT
                b_thick = 3

            draw_rounded_rect(canvas, x1, y1, x2, y2, bg, radius=20)
            draw_rounded_rect(canvas, x1, y1, x2, y2, border, radius=20, thickness=b_thick)

            cv2.putText(canvas, f"{tile['row']}-{tile['col']}", (x1 + 20, y1 + 32),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.48, SAGE_MUTED, 1)

            t_scale = 1.15 if grid_size == 4 else 0.98
            (tw, _), _ = cv2.getTextSize(tile["title"], cv2.FONT_HERSHEY_SIMPLEX, t_scale, 2)
            cv2.putText(canvas, tile["title"], (cx - tw // 2, cy - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, t_scale, CREAM_TEXT, 2)
            (sw_t, _), _ = cv2.getTextSize(tile["sub"], cv2.FONT_HERSHEY_SIMPLEX, 0.56, 1)
            cv2.putText(canvas, tile["sub"], (cx - sw_t // 2, cy + 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.56, SAGE_MUTED, 1)

            if feedback and feedback["tile"] == i:
                lbl = feedback.get("label", "CLICKED!" if state == "FREE" else ("PASS" if feedback["ok"] else "MISS"))
                (lw, _), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.85, 2)
                cv2.putText(canvas, lbl, (cx - lw // 2, y2 - 28), cv2.FONT_HERSHEY_SIMPLEX, 0.85, CREAM_TEXT, 2)
            elif is_target:
                cv2.putText(canvas, f"TARGET ({trial_idx}/{total_trials})", (x1 + 20, y2 - 26),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.58, MINT_BRIGHT, 2)
            elif is_active:
                cv2.putText(canvas, "ACTIVE", (x1 + 20, y2 - 26),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.58, MINT_BRIGHT, 2)

            show_bar = (dwell_prog > 0.0) and ((state == "CHALLENGE" and is_target) or (state == "FREE" and is_hovered))
            if show_bar:
                bar_max = x2 - x1 - 40
                bar_w = int(bar_max * dwell_prog)
                cv2.rectangle(canvas, (x1 + 20, y2 - 16), (x1 + 20 + bar_max, y2 - 8), HEADER_BG, -1)
                cv2.rectangle(canvas, (x1 + 20, y2 - 16), (x1 + 20 + bar_w, y2 - 8), MINT_BRIGHT, -1)
                cv2.putText(canvas, f"{dwell_accum:.1f}s / {dwell_sec:.1f}s", (x2 - 140, y2 - 26),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.50, CREAM_TEXT, 1)

        # Neutral center REST circle
        in_rest = (hovered_idx == -1)
        cv2.circle(canvas, center, REST_RADIUS_PX, HEADER_BG, -1)
        cv2.circle(canvas, center, REST_RADIUS_PX, MINT_BRIGHT if in_rest else BORDER_SAGE, 2)
        cv2.putText(canvas, "REST", (center[0] - 26, center[1] + 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.60, SAGE_MUTED, 2)

        # Gaze cursor + dwell ring
        gx, gy = int(gaze_x), int(gaze_y)
        cv2.circle(canvas, (gx, gy), 15, CREAM_TEXT, 2)
        cv2.circle(canvas, (gx, gy), 6, MINT_BRIGHT, -1)
        if dwell_prog > 0.0:
            cv2.ellipse(canvas, (gx, gy), (24, 24), -90, 0, int(360 * dwell_prog), MINT_BRIGHT, 4)

    # Live EEG/EOG Waveform strip at bottom
    draw_waveform_panel(canvas, wave_rect, samples, marks, sig_status, single_n, double_n)

    # Bottom control bar
    cv2.rectangle(canvas, (0, sh - 38), (sw, sh), HEADER_BG, -1)
    cv2.line(canvas, (0, sh - 38), (sw, sh - 38), BORDER_SAGE, 1)
    cv2.putText(
        canvas,
        "Stare or Double-Blink to Click  |  [g] 4/6-Box  [h] Mode  [t] 5s/1.5s  [Space] Accuracy Test  [f] Live  [r] Center  [k] Calib  [q] Quit",
        (20, sh - 12),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.44,
        SAGE_MUTED,
        1,
    )
    return canvas


def main():
    parser = argparse.ArgumentParser(description="NeuroSwitch — Unified BCI Waveform + Gaze Interface")
    parser.add_argument("--cam", type=int, default=1, help="USB camera index (default: 1)")
    parser.add_argument("--port", type=str, default=None, help="Arduino serial port (auto-detected if omitted)")
    parser.add_argument("--simulate", action="store_true", help="Run with simulated 250Hz waveform")
    parser.add_argument("--upside-down", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()

    sig_reader = NeuroSwitchSignalReader(port=args.port, simulate=args.simulate)

    model_path = ecc.ensure_model()
    options = mp_vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=model_path),
        running_mode=mp_vision.RunningMode.VIDEO,
        output_facial_transformation_matrixes=True,
        num_faces=1,
        min_face_detection_confidence=0.5,
        min_face_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    landmarker = mp_vision.FaceLandmarker.create_from_options(options)

    cams = ecc.find_cameras()
    if not cams:
        sig_reader.close()
        raise RuntimeError("No working cameras found.")
    cam_idx = args.cam if args.cam in cams else cams[-1]
    cap = ecc.open_camera(cam_idx)
    if not cap.isOpened():
        sig_reader.close()
        raise RuntimeError(f"Could not open camera {cam_idx}.")

    sw, sh = ecc.SCREEN_W, ecc.SCREEN_H
    grid_cols = 2  # 4-box default; press [g] for 6-box
    tiles = TILES_4
    rects, center, wave_rect = compute_layout(sw, sh, grid_cols)

    upside_down = args.upside_down
    mode_idx = 0
    dwell_sec = 5.0
    calib_model = ecc.load_calibration()
    offset_x, offset_y = 0.0, 0.0
    head_ref = None
    last_head = (0.0, 0.0)
    last_raw_pred = (sw / 2.0, sh / 2.0)

    min_cutoff = ecc.ONE_EURO_MIN_CUTOFF
    filter_x = ecc.OneEuroFilter(min_cutoff=min_cutoff, beta=ecc.ONE_EURO_BETA, d_cutoff=ecc.ONE_EURO_D_CUTOFF)
    filter_y = ecc.OneEuroFilter(min_cutoff=min_cutoff, beta=ecc.ONE_EURO_BETA, d_cutoff=ecc.ONE_EURO_D_CUTOFF)
    raw_x_hist = ecc.deque(maxlen=ecc.MEDIAN_WINDOW)
    raw_y_hist = ecc.deque(maxlen=ecc.MEDIAN_WINDOW)
    gaze_x, gaze_y = sw / 2.0, sh / 2.0

    state = "FREE"
    hovered = -1
    trial_queue = []
    trial_idx = 0
    total_trials = len(tiles) * TRIALS_PER_TILE
    target_idx = -1
    trial_start_t = 0.0
    dwell_accum = 0.0
    dwell_tile = -1
    feedback = None
    trial_log = []
    active_tiles = set()
    free_cooldown_until = 0.0
    prev_t = time.monotonic()

    cv2.namedWindow(WIN_NAME, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(WIN_NAME, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    try:
        while True:
            ok, raw = cap.read()
            if not ok:
                break
            frame = ecc.preprocess_frame(raw, upside_down)
            fh, fw = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = landmarker.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb),
                ecc.next_timestamp_ms(),
            )

            now = time.monotonic()
            dt = min(0.15, max(0.0, now - prev_t))
            prev_t = now
            mode_name = MODES[mode_idx]

            face_found = False
            if result.face_landmarks:
                face_found = True
                lm = result.face_landmarks[0]
                feat, rx, ry, ear, _, _ = ecc.extract_features(lm, fw, fh)
                yaw, pitch = ecc.head_pose_3d(result, lm)
                last_head = (yaw, pitch)
                if head_ref is None:
                    head_ref = (yaw, pitch)

                if ear >= ecc.FREEZE_EAR_THRESH:
                    if calib_model is not None:
                        eye_x, eye_y = ecc.predict_screen(calib_model, feat)
                    else:
                        eye_x = (0.5 + (rx - 0.50) * ecc.GAIN_X) * sw
                        eye_y = (0.5 + ry * ecc.GAIN_Y) * sh
                    last_raw_pred = (eye_x, eye_y)

                    dyaw = yaw - head_ref[0]
                    dpitch = pitch - head_ref[1]
                    if mode_name == "3D HEAD":
                        px = (sw / 2.0) + dyaw * HEAD_DIRECT_GAIN_X * sw + (eye_x - sw / 2.0) * HEAD_EYE_NUDGE
                        py = (sh / 2.0) + dpitch * HEAD_DIRECT_GAIN_Y * sh + (eye_y - sh / 2.0) * HEAD_EYE_NUDGE
                    elif mode_name == "HYBRID":
                        px = eye_x + dyaw * ecc.HEAD_GAIN_X * sw + offset_x
                        py = eye_y + dpitch * ecc.HEAD_GAIN_Y * sh + offset_y
                    else:
                        px = eye_x + offset_x
                        py = eye_y + offset_y

                    raw_x_hist.append(px)
                    raw_y_hist.append(py)
                    tx = max(0.0, min(float(sw - 1), float(np.median(raw_x_hist))))
                    ty = max(0.0, min(float(sh - 1), float(np.median(raw_y_hist))))
                    gaze_x = filter_x(tx, now)
                    gaze_y = filter_y(ty, now)

            hovered = hit_tile_hysteresis(gaze_x, gaze_y, rects, center, hovered)
            hw_double_blink = sig_reader.pop_double_blink()

            if feedback is not None and now >= feedback["until"]:
                feedback = None
                if state == "CHALLENGE":
                    if trial_queue:
                        target_idx = trial_queue.pop(0)
                        trial_idx += 1
                        trial_start_t = now
                        dwell_accum = 0.0
                    else:
                        state = "RESULTS"
                        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        passed_n = sum(1 for t in trial_log if t["passed"])
                        with open(LOG_PATH, "a", encoding="utf-8") as f:
                            f.write(f"[{stamp}] {len(tiles)}-box {mode_name} dwell={dwell_sec:.1f}s score={passed_n}/{len(trial_log)}\n")

            if state == "CHALLENGE" and feedback is None:
                trial_timeout = dwell_sec + 5.0
                if hovered == target_idx:
                    dwell_accum += dt
                    if dwell_accum >= dwell_sec or hw_double_blink:
                        trial_log.append({
                            "tile": target_idx,
                            "col": tiles[target_idx]["col"],
                            "row": tiles[target_idx]["row"],
                            "passed": True,
                            "time_sec": now - trial_start_t,
                        })
                        feedback = {"tile": target_idx, "ok": True, "label": "PASS", "until": now + FEEDBACK_SEC}
                        dwell_accum = 0.0
                else:
                    dwell_accum = max(0.0, dwell_accum - DWELL_DECAY_RATE * dt)
                    if (now - trial_start_t) >= trial_timeout:
                        trial_log.append({
                            "tile": target_idx,
                            "col": tiles[target_idx]["col"],
                            "row": tiles[target_idx]["row"],
                            "passed": False,
                            "time_sec": trial_timeout,
                        })
                        feedback = {"tile": target_idx, "ok": False, "label": "MISS", "until": now + FEEDBACK_SEC}
                        dwell_accum = 0.0

            elif state == "FREE" and now >= free_cooldown_until:
                if hovered != -1:
                    if dwell_tile != hovered:
                        dwell_tile = hovered
                        dwell_accum = 0.0
                    dwell_accum += dt
                    if dwell_accum >= dwell_sec or hw_double_blink:
                        if hovered in active_tiles:
                            active_tiles.remove(hovered)
                        else:
                            active_tiles.add(hovered)
                        lbl = "2x BLINK CLICK!" if hw_double_blink else "CLICKED!"
                        feedback = {"tile": hovered, "ok": True, "label": lbl, "until": now + 0.55}
                        dwell_accum = 0.0
                        dwell_tile = -1
                        free_cooldown_until = now + 0.8
                else:
                    dwell_accum = max(0.0, dwell_accum - DWELL_DECAY_RATE * dt)
                    if dwell_accum == 0.0:
                        dwell_tile = -1

            cam_thumb = cv2.resize(frame, (106, 60))
            canvas = render_app(
                sw, sh, tiles, rects, center, wave_rect,
                gaze_x, gaze_y, hovered, state, target_idx,
                dwell_accum, dwell_sec, feedback, trial_idx, total_trials,
                trial_log, active_tiles, mode_name, min_cutoff, calib_model,
                face_found, cam_thumb, sig_reader.get_snapshot(),
            )
            cv2.imshow(WIN_NAME, canvas)
            key = cv2.waitKey(1) & 0xFF

            if key in (ord("q"), 27):
                break
            if key == ord("g"):
                grid_cols = 3 if grid_cols == 2 else 2
                tiles = TILES_6 if grid_cols == 3 else TILES_4
                rects, center, wave_rect = compute_layout(sw, sh, grid_cols)
                total_trials = len(tiles) * TRIALS_PER_TILE
                hovered = -1
                dwell_tile = -1
                dwell_accum = 0.0
                active_tiles.clear()
                feedback = None
                state = "FREE"
            if key == ord(" "):
                trial_queue = [i for i in range(len(tiles)) for _ in range(TRIALS_PER_TILE)]
                random.shuffle(trial_queue)
                trial_log = []
                total_trials = len(trial_queue)
                trial_idx = 1
                target_idx = trial_queue.pop(0)
                trial_start_t = now
                dwell_accum = 0.0
                feedback = None
                state = "CHALLENGE"
            if key == ord("f"):
                state = "FREE"
                dwell_accum = 0.0
                dwell_tile = -1
                feedback = None
            if key == ord("h"):
                mode_idx = (mode_idx + 1) % len(MODES)
                head_ref = last_head
                filter_x.reset()
                filter_y.reset()
                dwell_accum = 0.0
            if key == ord("t"):
                dwell_sec = 1.5 if dwell_sec > 2.0 else 5.0
                dwell_accum = 0.0
            if key == ord("r"):
                offset_x = (sw / 2.0) - last_raw_pred[0]
                offset_y = (sh / 2.0) - last_raw_pred[1]
                head_ref = last_head
                filter_x.reset()
                filter_y.reset()
                dwell_accum = 0.0
            if key == ord("k"):
                res = ecc.run_9point_calibration(cap, landmarker, upside_down, manual=True)
                if res is not None:
                    calib_model = res
                    offset_x, offset_y = 0.0, 0.0
                    head_ref = last_head
                    filter_x.reset()
                    filter_y.reset()
            if key == ord("["):
                min_cutoff = max(0.05, round(min_cutoff - 0.08, 2))
                filter_x.min_cutoff = min_cutoff
                filter_y.min_cutoff = min_cutoff
            if key == ord("]"):
                min_cutoff = min(3.0, round(min_cutoff + 0.08, 2))
                filter_x.min_cutoff = min_cutoff
                filter_y.min_cutoff = min_cutoff
    finally:
        sig_reader.close()
        cap.release()
        cv2.destroyAllWindows()
        landmarker.close()


if __name__ == "__main__":
    main()
