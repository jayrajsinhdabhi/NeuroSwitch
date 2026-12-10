"""
Eye / Iris (Retina) Cursor Controller — 9-Point (~20s) Calibration + Affine Eye-Corner Model.

Upgrades for accuracy & stability:
  - 5-landmark iris ring averaging (468..472, 473..477) for ~2x less jitter
  - Eye-corner coordinate frame (iris position relative to each eye's own corners; invariant to head shift/roll/scale)
  - Simple 2-feature affine Ridge regression (no head-pose or squared terms that overfit)
  - Freeze cursor during blinks so eyelids never pull the cursor down before a click
  - 3-frame median spike filter + deadzone lock + adaptive EMA smoothing
  - 1-key quick re-center ('r') if you shift in your chair

Controls:
  k       - Run 9-point (~20s) full-screen calibration
  r       - Quick re-center (look at screen center & press 'r')
  h       - Toggle HYBRID (eye + head) vs pure EYE mode
  [ / ]   - Slower/smoother or faster/snappier cursor
  - / =   - Smaller or larger deadzone (px)
  Space   - Pause / Resume real mouse control
  u       - Toggle 180-degree camera rotation
  b       - Toggle deliberate blink-to-click
  c       - Switch camera
  q / Esc - Quit
"""

import argparse
import ctypes
from collections import deque
import json
import math
import os
import time
import urllib.request

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "face_landmarker.task")
CALIB_PATH = os.path.join(BASE_DIR, "eye_calibration.json")

# MediaPipe FaceLandmarker landmark indices
LEFT_IRIS_RING = (468, 469, 470, 471, 472)
RIGHT_IRIS_RING = (473, 474, 475, 476, 477)
LEFT_EYE_OUTER, LEFT_EYE_INNER = 33, 133
LEFT_EYE_TOP, LEFT_EYE_BOTTOM = 159, 145
RIGHT_EYE_INNER, RIGHT_EYE_OUTER = 362, 263
RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM = 386, 374
NOSE_TIP = 1

# Fallback gain before calibration
GAIN_X = 3.2
GAIN_Y = 3.8

# Hybrid head-assist gains (radians -> screen fraction; 3D head pose)
HEAD_GAIN_X = 1.15
HEAD_GAIN_Y = 1.35

# Preview window panel size (16:9 to match 1080p capture)
PREVIEW_W = 640
PREVIEW_H = 360

# Stability & smoothing
MEDIAN_WINDOW = 3      # kills single-frame landmark spikes
DEADZONE_PX = 12.0     # locks cursor steady when staring at a button
ONE_EURO_MIN_CUTOFF = 0.45   # Hz: lower = smoother when still
ONE_EURO_BETA = 0.004        # higher = snappier on fast eye jumps
ONE_EURO_D_CUTOFF = 1.0      # Hz: derivative smoothing

# Blink detection & cursor freeze (true pixel-space EAR, resolution-independent)
BLINK_RATIO_THRESH = 0.16
FREEZE_EAR_THRESH = 0.19   # freeze cursor slightly before full blink to stop downward jerk
BLINK_HOLD_SEC = 0.35
CLICK_COOLDOWN_SEC = 1.0

# Dwell-to-click (stare at one spot > 5s to click)
DWELL_CLICK_SEC = 5.0
DWELL_RADIUS_PX = 45.0

# Stability-gated calibration
CALIB_STABILITY_WIN = 8
CALIB_STABILITY_STD = 0.045
CALIB_MAX_POINT_SEC = 4.5

# 9-point (3x3) calibration grid (~20 seconds total)
CALIB_POINTS = [
    ("CENTER",        0.50, 0.50),
    ("TOP-LEFT",      0.08, 0.10),
    ("TOP-CENTER",    0.50, 0.10),
    ("TOP-RIGHT",     0.92, 0.10),
    ("MID-RIGHT",     0.92, 0.50),
    ("BOTTOM-RIGHT",  0.92, 0.90),
    ("BOTTOM-CENTER", 0.50, 0.90),
    ("BOTTOM-LEFT",   0.08, 0.90),
    ("MID-LEFT",      0.08, 0.50),
]
CALIB_SETTLE_SEC = 0.55
CALIB_CAPTURE_SEC = 1.65
RIDGE_LAMBDA = 0.25    # applied to standardized features

# Windows mouse API
user32 = ctypes.windll.user32
SCREEN_W = user32.GetSystemMetrics(0)
SCREEN_H = user32.GetSystemMetrics(1)
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


def move_cursor(x: int, y: int) -> None:
    x = max(0, min(SCREEN_W - 1, int(x)))
    y = max(0, min(SCREEN_H - 1, int(y)))
    user32.SetCursorPos(x, y)


def left_click() -> None:
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def ensure_model() -> str:
    if not os.path.exists(MODEL_PATH):
        print(f"Downloading FaceLandmarker model to {MODEL_PATH} ...")
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
        print("Download complete.")
    return MODEL_PATH


def open_camera(index: int):
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    # Request 1080p @ 30fps with MJPG for sharper iris landmarks without dropping FPS
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    cap.set(cv2.CAP_PROP_FPS, 30)
    return cap


def find_cameras(max_index: int = 4) -> list[int]:
    found = []
    for i in range(max_index):
        cap = open_camera(i)
        ok, _ = cap.read() if cap.isOpened() else (False, None)
        cap.release()
        if ok:
            found.append(i)
    return found


def preprocess_frame(frame, upside_down: bool):
    if upside_down:
        frame = cv2.rotate(frame, cv2.ROTATE_180)
    return cv2.flip(frame, 1)


class OneEuroFilter:
    """Adaptive low-pass filter: heavy smoothing when still, low lag on fast eye jumps."""

    def __init__(self, min_cutoff: float = ONE_EURO_MIN_CUTOFF, beta: float = ONE_EURO_BETA, d_cutoff: float = ONE_EURO_D_CUTOFF):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_prev = None
        self._dx_prev = 0.0
        self._t_prev = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(cutoff, 1e-4))
        return 1.0 / (1.0 + tau / max(dt, 1e-4))

    def reset(self) -> None:
        self._x_prev = None
        self._dx_prev = 0.0
        self._t_prev = None

    def __call__(self, x: float, t: float) -> float:
        if self._t_prev is None:
            self._x_prev = x
            self._dx_prev = 0.0
            self._t_prev = t
            return x
        dt = max(t - self._t_prev, 1e-4)
        self._t_prev = t

        dx = (x - self._x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx_prev

        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1.0 - a) * self._x_prev

        self._x_prev = x_hat
        self._dx_prev = dx_hat
        return x_hat


_last_ts_ms = -1


def next_timestamp_ms() -> int:
    global _last_ts_ms
    ts = int(time.monotonic() * 1000)
    if ts <= _last_ts_ms:
        ts = _last_ts_ms + 1
    _last_ts_ms = ts
    return ts


def iris_center(landmarks, ring_indices):
    xs = [landmarks[i].x for i in ring_indices]
    ys = [landmarks[i].y for i in ring_indices]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def eye_metrics(landmarks, ring_indices, left_idx, right_idx, top_idx, bottom_idx, frame_w: int = 1920, frame_h: int = 1080):
    ix, iy = iris_center(landmarks, ring_indices)
    l_pt = landmarks[left_idx]
    r_pt = landmarks[right_idx]
    t_pt = landmarks[top_idx]
    b_pt = landmarks[bottom_idx]

    # Convert to true pixel coordinates so 16:9 / 4:3 aspect ratio never warps rx/ry or EAR
    w_px = max(abs(r_pt.x - l_pt.x) * frame_w, 1e-3)
    h_px = max(abs(b_pt.y - t_pt.y) * frame_h, 1e-3)
    ear = h_px / w_px

    # Iris position in the eye's own corner-to-corner coordinate frame (pixel space)
    a = np.array([l_pt.x * frame_w, l_pt.y * frame_h], dtype=np.float64)
    b = np.array([r_pt.x * frame_w, r_pt.y * frame_h], dtype=np.float64)
    if a[0] > b[0]:
        a, b = b, a

    axis = b - a
    width_sq = float(axis @ axis)
    if width_sq < 1e-6:
        rx, ry = 0.5, 0.0
    else:
        rel = np.array([ix * frame_w, iy * frame_h], dtype=np.float64) - a
        rx = float(rel @ axis) / width_sq
        ry = float(axis[0] * rel[1] - axis[1] * rel[0]) / width_sq

    return rx, ry, ear, ix, iy


def head_pose_3d(result, lm) -> tuple[float, float]:
    """3D head yaw/pitch (radians) from MediaPipe's facial transformation matrix."""
    if getattr(result, "facial_transformation_matrixes", None):
        mat = np.asarray(result.facial_transformation_matrixes[0], dtype=np.float64)
        # 3rd column is the face forward unit vector (+X right, +Y up, +Z toward camera)
        fwd = mat[:3, 2]
        z = max(abs(float(fwd[2])), 1e-6)
        yaw = math.atan2(float(fwd[0]), z)
        pitch = math.atan2(-float(fwd[1]), z)
        return yaw, pitch
    # Fallback to 2D nose-to-eye ratio if matrix is unavailable
    l_out, r_out = lm[LEFT_EYE_OUTER], lm[RIGHT_EYE_OUTER]
    nose = lm[NOSE_TIP]
    eye_mid_x = (l_out.x + r_out.x) / 2.0
    eye_mid_y = (l_out.y + r_out.y) / 2.0
    eye_dist = max(abs(r_out.x - l_out.x), 1e-4)
    return float((nose.x - eye_mid_x) / eye_dist), float((nose.y - eye_mid_y) / eye_dist)


def extract_features(lm, frame_w: int = 1920, frame_h: int = 1080):
    l_rx, l_ry, l_ear, l_ix, l_iy = eye_metrics(
        lm, LEFT_IRIS_RING, LEFT_EYE_OUTER, LEFT_EYE_INNER, LEFT_EYE_TOP, LEFT_EYE_BOTTOM, frame_w, frame_h
    )
    r_rx, r_ry, r_ear, r_ix, r_iy = eye_metrics(
        lm, RIGHT_IRIS_RING, RIGHT_EYE_INNER, RIGHT_EYE_OUTER, RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM, frame_w, frame_h
    )
    rx = (l_rx + r_rx) / 2.0
    ry = (l_ry + r_ry) / 2.0
    ear = (l_ear + r_ear) / 2.0

    # 2 raw features: iris position in pixel-space eye-corner frame (affine mapping)
    feat = np.array([rx, ry], dtype=np.float64)
    return feat, rx, ry, ear, (l_ix, l_iy), (r_ix, r_iy)


def draw_eye_box(frame, lm, w, h, left_idx, right_idx, top_idx, bottom_idx, iris_xy):
    x1 = int(min(lm[left_idx].x, lm[right_idx].x) * w)
    x2 = int(max(lm[left_idx].x, lm[right_idx].x) * w)
    y1 = int(min(lm[top_idx].y, lm[bottom_idx].y) * h)
    y2 = int(max(lm[top_idx].y, lm[bottom_idx].y) * h)
    cv2.rectangle(frame, (x1 - 4, y1 - 4), (x2 + 4, y2 + 4), (0, 200, 255), 1)
    cx, cy = int(iris_xy[0] * w), int(iris_xy[1] * h)
    cv2.circle(frame, (cx, cy), 4, (0, 255, 0), -1)
    cv2.circle(frame, (cx, cy), 10, (0, 255, 180), 2)


def trim_outliers(samples: list[np.ndarray]) -> np.ndarray:
    arr = np.vstack(samples)
    if len(arr) < 6:
        return arr
    med = np.median(arr[:, :2], axis=0)
    dists = np.linalg.norm(arr[:, :2] - med, axis=1)
    keep = max(4, int(len(arr) * 0.70))
    return arr[np.argsort(dists)[:keep]]


def fit_standardized_ridge(X: np.ndarray, yx: np.ndarray, yy: np.ndarray, lam: float = RIDGE_LAMBDA) -> dict:
    mean = np.mean(X, axis=0)
    std = np.std(X, axis=0)
    std = np.where(std < 1e-6, 1.0, std)

    Xn = (X - mean) / std
    Xb = np.hstack([Xn, np.ones((len(Xn), 1), dtype=np.float64)])

    reg = np.eye(Xb.shape[1], dtype=np.float64) * lam
    reg[-1, -1] = 0.0  # do not regularize intercept

    wx = np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ yx)
    wy = np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ yy)

    mae_x = float(np.mean(np.abs(Xb @ wx - yx)))
    mae_y = float(np.mean(np.abs(Xb @ wy - yy)))
    return {
        "screen_w": SCREEN_W,
        "screen_h": SCREEN_H,
        "mean": mean,
        "std": std,
        "wx": wx,
        "wy": wy,
        "mae_x": round(mae_x, 1),
        "mae_y": round(mae_y, 1),
    }


def predict_screen(model: dict, feat: np.ndarray) -> tuple[float, float]:
    xn = (feat - model["mean"]) / model["std"]
    xb = np.append(xn, 1.0)
    return float(np.dot(xb, model["wx"])), float(np.dot(xb, model["wy"]))


def save_calibration(model: dict) -> None:
    data = {
        "version": 4,
        "screen_w": model["screen_w"],
        "screen_h": model["screen_h"],
        "mean": model["mean"].tolist(),
        "std": model["std"].tolist(),
        "wx": model["wx"].tolist(),
        "wy": model["wy"].tolist(),
        "mae_x": model["mae_x"],
        "mae_y": model["mae_y"],
    }
    with open(CALIB_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"Saved calibration to {CALIB_PATH} (MAE: x={model['mae_x']}px, y={model['mae_y']}px)")


def load_calibration():
    if not os.path.exists(CALIB_PATH):
        return None
    try:
        with open(CALIB_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") == 4 and d.get("screen_w") == SCREEN_W and d.get("screen_h") == SCREEN_H:
            model = {
                "screen_w": d["screen_w"],
                "screen_h": d["screen_h"],
                "mean": np.array(d["mean"], dtype=np.float64),
                "std": np.array(d["std"], dtype=np.float64),
                "wx": np.array(d["wx"], dtype=np.float64),
                "wy": np.array(d["wy"], dtype=np.float64),
                "mae_x": d.get("mae_x", 0.0),
                "mae_y": d.get("mae_y", 0.0),
            }
            print(f"Loaded calibration (MAE: x={model['mae_x']}px, y={model['mae_y']}px)")
            return model
    except Exception:
        pass
    return None


def run_9point_calibration(cap, landmarker, upside_down: bool, manual: bool = False):
    """Full-screen 9-point (~20s) calibration with blink & outlier rejection."""
    win_name = "NeuroSwitch 9-Point Calibration"
    cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(win_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    X_blocks = []
    Yx_blocks = []
    Yy_blocks = []
    total_pts = len(CALIB_POINTS)

    try:
        for idx, (label, nx, ny) in enumerate(CALIB_POINTS, start=1):
            tx = int(nx * SCREEN_W)
            ty = int(ny * SCREEN_H)
            samples = []
            stab_buf = deque(maxlen=CALIB_STABILITY_WIN)
            is_steady = False
            start_t = time.time()
            capture_start = None
            waiting_manual = manual

            while True:
                ok, raw = cap.read()
                if not ok:
                    return None
                frame = preprocess_frame(raw, upside_down)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                result = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb),
                    next_timestamp_ms(),
                )

                now = time.time()
                face_ok = bool(result.face_landmarks)

                if not waiting_manual:
                    if capture_start is None and (now - start_t) >= CALIB_SETTLE_SEC:
                        capture_start = now
                    if capture_start is not None and face_ok:
                        fh, fw = frame.shape[:2]
                        feat, _, _, ear, _, _ = extract_features(result.face_landmarks[0], fw, fh)
                        if ear >= FREEZE_EAR_THRESH:  # skip blink / half-blink frames
                            stab_buf.append(feat[:2])
                            if len(stab_buf) >= 4:
                                std_xy = float(np.max(np.std(np.array(stab_buf), axis=0)))
                                is_steady = std_xy <= CALIB_STABILITY_STD
                            else:
                                is_steady = False
                            # Only record steady frames (or fallback after 2.5s so it never hangs)
                            if is_steady or (now - capture_start) > 2.5:
                                samples.append(feat)

                progress = 0.0
                if capture_start is not None:
                    progress = min(1.0, len(samples) / 30.0)

                canvas = np.full((SCREEN_H, SCREEN_W, 3), (18, 22, 28), dtype=np.uint8)
                for _, gx, gy in CALIB_POINTS:
                    cv2.circle(canvas, (int(gx * SCREEN_W), int(gy * SCREEN_H)), 5, (45, 55, 68), -1)

                ring_col = (0, 255, 140) if is_steady else (0, 190, 255)
                cv2.circle(canvas, (tx, ty), 38, (60, 75, 90), 3)
                if progress > 0:
                    cv2.ellipse(
                        canvas, (tx, ty), (38, 38), -90, 0, int(360 * progress), ring_col, 5
                    )
                cv2.circle(canvas, (tx, ty), 10, (0, 220, 255), -1)

                steady_txt = "STEADY" if is_steady else "HOLD STILL"
                mode_hint = "Press [Space] when looking at dot" if waiting_manual else f"{steady_txt} ({len(samples)}/30)"
                cv2.putText(
                    canvas,
                    f"Point {idx}/{total_pts}: {label}   |   {mode_hint}",
                    (SCREEN_W // 2 - 400, 56),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.85,
                    (240, 245, 250),
                    2,
                )
                cv2.putText(
                    canvas,
                    "[m] Toggle Auto/Manual   |   [Esc] Cancel",
                    (SCREEN_W // 2 - 220, SCREEN_H - 36),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (170, 185, 200),
                    1,
                )
                if not face_ok:
                    cv2.putText(
                        canvas,
                        "Face not detected - keep face centered",
                        (SCREEN_W // 2 - 260, 100),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.8,
                        (0, 120, 255),
                        2,
                    )

                cv2.imshow(win_name, canvas)
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q")):
                    return None
                if key == ord("m"):
                    manual = not manual
                    waiting_manual = manual and capture_start is None
                if waiting_manual and key in (ord(" "), 13):
                    waiting_manual = False
                    capture_start = time.time()

                if capture_start is not None:
                    done_samples = len(samples) >= 30 and (now - capture_start) >= 0.9
                    timed_out = (now - capture_start) >= CALIB_MAX_POINT_SEC and len(samples) >= 8
                    if done_samples or timed_out:
                        break

            clean = trim_outliers(samples)
            X_blocks.append(clean)
            Yx_blocks.append(np.full(len(clean), float(tx), dtype=np.float64))
            Yy_blocks.append(np.full(len(clean), float(ty), dtype=np.float64))
    finally:
        cv2.destroyWindow(win_name)

    X = np.vstack(X_blocks)
    yx = np.concatenate(Yx_blocks)
    yy = np.concatenate(Yy_blocks)

    model = fit_standardized_ridge(X, yx, yy)
    save_calibration(model)
    return model


def build_screen_panel(
    panel_w: int, panel_h: int, cur_x: float, cur_y: float,
    trail: deque, clicked: bool, active: bool, model, dwell_prog: float = 0.0
):
    panel = np.full((panel_h, panel_w, 3), (24, 28, 34), dtype=np.uint8)

    pad = 28
    avail_w = panel_w - 2 * pad
    avail_h = panel_h - 2 * pad - 30
    scale = min(avail_w / SCREEN_W, avail_h / SCREEN_H)
    sw = int(SCREEN_W * scale)
    sh = int(SCREEN_H * scale)
    ox = (panel_w - sw) // 2
    oy = 44 + (avail_h - sh) // 2

    cv2.rectangle(panel, (ox, oy), (ox + sw, oy + sh), (38, 46, 56), -1)
    border_col = (0, 220, 120) if active else (0, 120, 255)
    cv2.rectangle(panel, (ox, oy), (ox + sw, oy + sh), border_col, 2)
    for k in (1, 2):
        gx = ox + int(sw * k / 3)
        gy = oy + int(sh * k / 3)
        cv2.line(panel, (gx, oy), (gx, oy + sh), (55, 65, 78), 1)
        cv2.line(panel, (ox, gy), (ox + sw, gy), (55, 65, 78), 1)

    cv2.drawMarker(panel, (ox + sw // 2, oy + sh // 2), (95, 110, 125), cv2.MARKER_CROSS, 14, 1)

    pts = list(trail)
    for i in range(1, len(pts)):
        p1 = (ox + int(pts[i - 1][0] * scale), oy + int(pts[i - 1][1] * scale))
        p2 = (ox + int(pts[i][0] * scale), oy + int(pts[i][1] * scale))
        cv2.line(panel, p1, p2, (0, 180, 220), 2)

    px = ox + int(cur_x * scale)
    py = oy + int(cur_y * scale)
    dot_col = (0, 255, 255) if clicked else (0, 255, 120)
    cv2.circle(panel, (px, py), 10, dot_col, -1)
    cv2.circle(panel, (px, py), 16, (255, 255, 255), 2)
    if dwell_prog > 0.0:
        cv2.ellipse(panel, (px, py), (22, 22), -90, 0, int(360 * min(1.0, dwell_prog)), (0, 255, 255), 3)

    if model is not None:
        cal_txt = f"CALIB OK (MAE {model['mae_x']:.0f}x{model['mae_y']:.0f}px)"
        cal_col = (0, 230, 140)
    else:
        cal_txt = "Press [k] for 9-pt (~20s) calib"
        cal_col = (0, 200, 255)

    cv2.putText(
        panel,
        f"Screen ({SCREEN_W}x{SCREEN_H}) | {cal_txt}",
        (16, 28),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        cal_col,
        2,
    )
    if clicked:
        cv2.putText(panel, "CLICK!", (panel_w - 110, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    return panel


def main():
    parser = argparse.ArgumentParser(description="Tuned eye/iris cursor control with 9-point (~20s) calibration.")
    parser.add_argument("--cam", type=int, default=1, help="USB camera index (default: 1)")
    parser.add_argument(
        "--upside-down",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Rotate camera 180 degrees for upside-down mounting (default: True; use --no-upside-down to disable)",
    )
    parser.add_argument("--manual-calib", action="store_true", help="Step through calibration points manually with Space")
    parser.add_argument("--calibrate", action="store_true", help="Start 9-point calibration immediately on launch")
    args = parser.parse_args()

    model_path = ensure_model()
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

    cams = find_cameras()
    if not cams:
        raise RuntimeError("No working cameras found.")
    cam_idx = args.cam if args.cam in cams else cams[-1]
    cap = open_camera(cam_idx)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera index {cam_idx}.")

    upside_down = args.upside_down
    tracking_active = True
    blink_click_enabled = True
    dwell_click_enabled = True
    hybrid_mode = True
    calib_model = load_calibration()
    offset_x, offset_y = 0.0, 0.0
    head_ref = None
    last_head = (0.0, 0.0)
    min_cutoff = ONE_EURO_MIN_CUTOFF
    deadzone_px = DEADZONE_PX
    filter_x = OneEuroFilter(min_cutoff=min_cutoff, beta=ONE_EURO_BETA, d_cutoff=ONE_EURO_D_CUTOFF)
    filter_y = OneEuroFilter(min_cutoff=min_cutoff, beta=ONE_EURO_BETA, d_cutoff=ONE_EURO_D_CUTOFF)

    smooth_x, smooth_y = SCREEN_W / 2.0, SCREEN_H / 2.0
    raw_x_hist = deque(maxlen=MEDIAN_WINDOW)
    raw_y_hist = deque(maxlen=MEDIAN_WINDOW)
    last_raw_pred = (SCREEN_W / 2.0, SCREEN_H / 2.0)

    blink_start = None
    dwell_anchor = (smooth_x, smooth_y)
    dwell_start = None
    dwell_prog = 0.0
    last_click_time = 0.0
    click_flash_until = 0.0
    trail = deque(maxlen=25)

    print(
        f"Available cameras: {cams} | Using cam {cam_idx} | "
        f"Upside-down fix: {'ON (180 deg)' if upside_down else 'OFF'} | Screen: {SCREEN_W}x{SCREEN_H}"
    )
    print("Controls: [k] 9-pt calib | [r] Quick re-center | [Space] Pause | [u] Flip180 | [b] Blink | [c] Cam | [q] Quit")

    if args.calibrate:
        res = run_9point_calibration(cap, landmarker, upside_down, manual=args.manual_calib)
        if res is not None:
            calib_model = res
            offset_x, offset_y = 0.0, 0.0

    try:
        while True:
            ok, raw = cap.read()
            if not ok:
                break

            frame = preprocess_frame(raw, upside_down)
            h, w = frame.shape[:2]

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = landmarker.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb),
                next_timestamp_ms(),
            )

            face_found = False
            if result.face_landmarks:
                face_found = True
                lm = result.face_landmarks[0]
                feat, rx, ry, ear, l_ixy, r_ixy = extract_features(lm, w, h)
                yaw, pitch = head_pose_3d(result, lm)
                last_head = (yaw, pitch)
                if head_ref is None:
                    head_ref = (yaw, pitch)

                draw_eye_box(frame, lm, w, h, LEFT_EYE_OUTER, LEFT_EYE_INNER, LEFT_EYE_TOP, LEFT_EYE_BOTTOM, l_ixy)
                draw_eye_box(frame, lm, w, h, RIGHT_EYE_INNER, RIGHT_EYE_OUTER, RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM, r_ixy)

                if tracking_active:
                    now = time.time()
                    # Freeze cursor during blinks so drooping eyelids never drag the cursor down
                    if ear >= FREEZE_EAR_THRESH:
                        if calib_model is not None:
                            pred_x, pred_y = predict_screen(calib_model, feat)
                        else:
                            pred_x = (0.5 + (rx - 0.50) * GAIN_X) * SCREEN_W
                            pred_y = (0.5 + ry * GAIN_Y) * SCREEN_H

                        last_raw_pred = (pred_x, pred_y)
                        if hybrid_mode and head_ref is not None:
                            pred_x += (yaw - head_ref[0]) * HEAD_GAIN_X * SCREEN_W
                            pred_y += (pitch - head_ref[1]) * HEAD_GAIN_Y * SCREEN_H

                        raw_x_hist.append(pred_x + offset_x)
                        raw_y_hist.append(pred_y + offset_y)

                        med_x = float(np.median(raw_x_hist))
                        med_y = float(np.median(raw_y_hist))
                        target_x = max(0.0, min(float(SCREEN_W - 1), med_x))
                        target_y = max(0.0, min(float(SCREEN_H - 1), med_y))

                        t_now = time.monotonic()
                        filt_x = filter_x(target_x, t_now)
                        filt_y = filter_y(target_y, t_now)

                        dist = float(np.hypot(filt_x - smooth_x, filt_y - smooth_y))
                        if dist > deadzone_px:
                            smooth_x, smooth_y = filt_x, filt_y
                            move_cursor(smooth_x, smooth_y)
                            trail.append((smooth_x, smooth_y))

                    # Dwell-to-click (stare at one spot > 5s to click)
                    if dwell_click_enabled and (now - last_click_time) >= CLICK_COOLDOWN_SEC:
                        if float(np.hypot(smooth_x - dwell_anchor[0], smooth_y - dwell_anchor[1])) <= DWELL_RADIUS_PX:
                            if dwell_start is None:
                                dwell_start = now
                            dwell_prog = (now - dwell_start) / DWELL_CLICK_SEC
                            if dwell_prog >= 1.0:
                                left_click()
                                last_click_time = now
                                click_flash_until = now + 0.45
                                dwell_start = None
                                dwell_prog = 0.0
                        else:
                            dwell_anchor = (smooth_x, smooth_y)
                            dwell_start = now
                            dwell_prog = 0.0
                    else:
                        dwell_start = None
                        dwell_prog = 0.0

                    # Deliberate blink-to-click
                    if blink_click_enabled and ear < BLINK_RATIO_THRESH:
                        if blink_start is None:
                            blink_start = now
                        elif (now - blink_start) >= BLINK_HOLD_SEC and (now - last_click_time) >= CLICK_COOLDOWN_SEC:
                            left_click()
                            last_click_time = now
                            click_flash_until = now + 0.35
                            blink_start = None
                    else:
                        blink_start = None

            preview = cv2.resize(frame, (PREVIEW_W, PREVIEW_H))
            state_txt = "TRACKING" if tracking_active else "PAUSED"
            state_col = (0, 220, 120) if tracking_active else (0, 120, 255)
            rot_txt = "180-ROT" if upside_down else "NORMAL"
            mode_txt = "HYBRID" if hybrid_mode else "EYE"
            cv2.putText(preview, f"Cam {cam_idx} {w}x{h} ({rot_txt}) | {mode_txt} | {state_txt}", (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, state_col, 2)
            cv2.putText(
                preview,
                f"Face: {'YES' if face_found else 'NO'} | Blink: {'ON' if blink_click_enabled else 'OFF'} | 1Euro: {min_cutoff:.2f}Hz | DZ: {deadzone_px:.0f}px",
                (12, 50),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (240, 240, 240),
                1,
            )
            cv2.putText(
                preview,
                "[h] Hybrid/Eye | [k] Calib | [r] Center | [[/]] Smooth | [-/=] DZ | [Space] Pause | [q] Quit",
                (12, PREVIEW_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.38,
                (220, 220, 220),
                1,
            )

            screen_panel = build_screen_panel(
                PREVIEW_W, PREVIEW_H, smooth_x, smooth_y, trail,
                time.time() < click_flash_until, tracking_active, calib_model, dwell_prog
            )
            combined = np.hstack([preview, screen_panel])

            cv2.imshow("NeuroSwitch Eye Cursor (Camera + Screen)", combined)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord(" "):
                tracking_active = not tracking_active
                if tracking_active:
                    filter_x.reset()
                    filter_y.reset()
            if key == ord("u"):
                upside_down = not upside_down
                print(f"Camera 180-deg rotation: {'ON' if upside_down else 'OFF'}")
            if key == ord("h"):
                hybrid_mode = not hybrid_mode
                head_ref = last_head
                filter_x.reset()
                filter_y.reset()
                print(f"Control mode: {'HYBRID (eye + head)' if hybrid_mode else 'PURE EYE'}")
            if key == ord("r"):
                # Quick offset trim: align current gaze + head pose to exact screen center
                offset_x = (SCREEN_W / 2.0) - last_raw_pred[0]
                offset_y = (SCREEN_H / 2.0) - last_raw_pred[1]
                head_ref = last_head
                filter_x.reset()
                filter_y.reset()
                print(f"Quick re-center applied: offset=({offset_x:.0f}px, {offset_y:.0f}px)")
            if key == ord("k"):
                res = run_9point_calibration(cap, landmarker, upside_down, manual=args.manual_calib)
                if res is not None:
                    calib_model = res
                    offset_x, offset_y = 0.0, 0.0
                    filter_x.reset()
                    filter_y.reset()
            if key == ord("b"):
                blink_click_enabled = not blink_click_enabled
            if key == ord("d"):
                dwell_click_enabled = not dwell_click_enabled
                dwell_start = None
                dwell_prog = 0.0
                print(f"5s Dwell-click: {'ON' if dwell_click_enabled else 'OFF'}")
            if key == ord("["):
                min_cutoff = max(0.05, round(min_cutoff - 0.08, 2))
                filter_x.min_cutoff = min_cutoff
                filter_y.min_cutoff = min_cutoff
                print(f"1Euro min_cutoff: {min_cutoff:.2f}Hz (lower = smoother)")
            if key == ord("]"):
                min_cutoff = min(3.0, round(min_cutoff + 0.08, 2))
                filter_x.min_cutoff = min_cutoff
                filter_y.min_cutoff = min_cutoff
                print(f"1Euro min_cutoff: {min_cutoff:.2f}Hz (higher = snappier)")
            if key == ord("-"):
                deadzone_px = max(0.0, deadzone_px - 4.0)
                print(f"Deadzone: {deadzone_px:.0f}px")
            if key in (ord("="), ord("+")):
                deadzone_px = min(60.0, deadzone_px + 4.0)
                print(f"Deadzone: {deadzone_px:.0f}px")
            if key == ord("c") and len(cams) > 1:
                cap.release()
                cam_idx = cams[(cams.index(cam_idx) + 1) % len(cams)] if cam_idx in cams else cams[0]
                cap = open_camera(cam_idx)
                print(f"Switched to camera {cam_idx}")
    finally:
        cap.release()
        cv2.destroyAllWindows()
        landmarker.close()


if __name__ == "__main__":
    main()
