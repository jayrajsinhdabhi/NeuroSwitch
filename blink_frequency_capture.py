"""Plot and record NeuroSwitch samples. Use --demo to run without hardware."""

import argparse
import csv
from collections import deque
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from time import monotonic

import matplotlib.pyplot as plt
import numpy as np
import serial
from matplotlib.animation import FuncAnimation


SAMPLE_RATE = 250
ADC_VOLTS_PER_COUNT = 0.000125
SECONDS_SHOWN = 5


class BlinkDetector:
    def __init__(self, threshold):
        self.threshold = threshold
        self.baseline = None
        self.armed = True
        self.last_blink = -np.inf

    def update(self, seconds, volts):
        if self.baseline is None:
            self.baseline = volts
        deviation = abs(volts - self.baseline)
        if seconds < 2 or deviation < self.threshold / 2:
            self.baseline += 0.01 * (volts - self.baseline)
            self.armed = True
        if (seconds >= 2 and self.armed and deviation >= self.threshold
                and seconds - self.last_blink >= 0.25):
            self.last_blink = seconds
            self.armed = False
            return True
        return False


def spectrum(times, volts):
    # Interpolate the timestamped samples before applying the FFT.
    grid = times[-1] - np.arange(2 * SAMPLE_RATE, 0, -1) / SAMPLE_RATE
    if grid[0] < times[0] or np.max(np.diff(times)) > 0.05:
        return None
    values = np.interp(grid, times, volts)
    window = np.hanning(len(values))
    amplitude = 2 * np.abs(np.fft.rfft((values - values.mean()) * window))
    amplitude /= window.sum()
    frequencies = np.fft.rfftfreq(len(values), 1 / SAMPLE_RATE)
    band = (frequencies >= 0.5) & (frequencies <= 40)
    frequencies, amplitude = frequencies[band], amplitude[band]
    peak = np.argmax(amplitude)
    dominant = frequencies[peak] if amplitude[peak] >= 0.001 else None
    return frequencies, amplitude, dominant


def demo_voltage(seconds):
    blink = 0.48 * np.exp(-0.5 * ((seconds % 4 - 3) / 0.045) ** 2)
    return 1.65 + 0.055 * np.sin(2 * np.pi * 10 * seconds) + blink


def capture(args):
    folder = Path(__file__).resolve().parent / "logs"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    source = "demo" if args.demo else args.port
    path = folder / f"blink_frequency_{source}_{stamp}.csv"

    figure, (wave, fft) = plt.subplots(2, 1, figsize=(10, 7), layout="constrained")
    figure.canvas.manager.set_window_title("NeuroSwitch Blink and Frequency Capture")
    wave.set(xlabel="Time (s)", ylabel="A0 (V)", xlim=(0, SECONDS_SHOWN))
    fft.set(xlabel="Frequency (Hz)", ylabel="Amplitude (V)", xlim=(0, 40))
    trace, = wave.plot([], [], color="tab:blue")
    markers, = wave.plot([], [], "ro", label="Detected blink")
    wave.legend(loc="upper right")
    frequency_line, = fft.plot([], [], color="tab:purple")
    for axis in (wave, fft):
        axis.grid(alpha=0.25)
    figure.supxlabel("R = Rest  |  B = Blink trial  |  D = Double blink trial  |  U = Unlabeled")

    signal = deque(maxlen=SECONDS_SHOWN * SAMPLE_RATE + 50)
    events = deque()
    detector = BlinkDetector(args.threshold)
    label = "UNLABELED"
    blink_count = 0
    previous_us = None
    elapsed_us = 0
    calibration_start = 0.0
    serial_buffer = bytearray()
    device_status = "Waiting for Arduino samples"
    sample_index = 0
    start = monotonic()

    def label_trial(event):
        nonlocal label
        labels = {"r": "REST", "b": "SINGLE_BLINK", "d": "DOUBLE_BLINK", "u": "UNLABELED"}
        if event.key in labels:
            label = labels[event.key]

    figure.canvas.mpl_connect("key_press_event", label_trial)

    def samples(connection):
        nonlocal sample_index, device_status
        if args.demo:
            target = int((monotonic() - start) * SAMPLE_RATE)
            while sample_index <= target:
                seconds = sample_index / SAMPLE_RATE
                sample_index += 1
                yield round(seconds * 1e6), round(demo_voltage(seconds) / ADC_VOLTS_PER_COUNT)
            return
        serial_buffer.extend(connection.read(connection.in_waiting))
        lines = serial_buffer.split(b"\n")
        serial_buffer[:] = lines.pop()
        for line in lines:
            if line.startswith(b"#"):
                device_status = line.decode(errors="replace").strip("# \r")
                continue
            try:
                timestamp, raw = map(int, line.split(b","))
            except ValueError:
                continue
            if 0 <= timestamp < 2**32 and -32768 <= raw <= 32767:
                yield timestamp, raw

    port = nullcontext() if args.demo else serial.Serial(args.port, 115200, timeout=0)
    with port as connection:
        with path.open("x", newline="", encoding="utf-8") as log:
            writer = csv.writer(log)
            writer.writerow(["elapsed_s", "arduino_us", "raw", "voltage_v",
                             "baseline_v", "blink_candidate", "trial_label", "source"])
            print(f"Recording to {path}", flush=True)

            def update(_frame):
                nonlocal previous_us, elapsed_us, blink_count, detector
                nonlocal calibration_start
                try:
                    batch = list(samples(connection))
                except serial.SerialException as exc:
                    wave.set_title(f"Serial disconnected: {exc}")
                    animation.event_source.stop()
                    figure.canvas.draw_idle()
                    return
                for timestamp, raw in batch:
                    if previous_us is not None:
                        step = (timestamp - previous_us) % 2**32
                        if step == 0:
                            continue
                        if step > 2**31:
                            # A board reset starts a fresh calibration and plot.
                            signal.clear()
                            events.clear()
                            detector = BlinkDetector(args.threshold)
                            elapsed_us += 4000
                            calibration_start = elapsed_us / 1e6
                        else:
                            elapsed_us += step
                    previous_us = timestamp
                    seconds = elapsed_us / 1e6
                    volts = raw * ADC_VOLTS_PER_COUNT
                    detector_seconds = seconds - calibration_start
                    detected = detector.update(detector_seconds, volts)
                    signal.append((seconds, volts))
                    if detected:
                        blink_count += 1
                        events.append((seconds, volts))
                    writer.writerow([f"{seconds:.6f}", timestamp, raw, f"{volts:.6f}",
                                     f"{detector.baseline:.6f}", int(detected), label, source])
                log.flush()

                if not signal:
                    wave.set_title(device_status)
                    return
                times, volts = np.asarray(signal).T
                left = max(0, times[-1] - SECONDS_SHOWN)
                while events and events[0][0] < left:
                    events.popleft()
                trace.set_data(times, volts)
                markers.set_data(*zip(*events) if events else ([], []))
                wave.set_xlim(left, left + SECONDS_SHOWN)
                wave.set_ylim(volts.min() - 0.06, volts.max() + 0.06)
                wave.set_title(f"{source} | {label} | Blink candidates: {blink_count}"
                               f" | Threshold: �{args.threshold:.2f} V")

                result = spectrum(times, volts)
                if result is None:
                    frequency_line.set_data([], [])
                    fft.set_title("Waiting for 2 seconds of continuous samples")
                    return
                frequencies, amplitude, dominant = result
                frequency_line.set_data(frequencies, amplitude)
                fft.set_ylim(0, max(0.01, 1.1 * amplitude.max()))
                fft.set_title("No spectral peak above 1 mV" if dominant is None
                              else f"Dominant signal frequency: {dominant:.1f} Hz")

            animation = FuncAnimation(figure, update, interval=100, cache_frame_data=False)
            plt.show()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3", help="Arduino serial port (default COM3)")
    parser.add_argument("--demo", action="store_true", help="generate 10 Hz and blink pulses")
    parser.add_argument("--threshold", type=float, default=0.30, help="blink deviation in volts")
    args = parser.parse_args()
    if not np.isfinite(args.threshold) or args.threshold <= 0:
        parser.error("--threshold must be a finite positive voltage")
    try:
        capture(args)
    except (OSError, serial.SerialException) as exc:
        parser.exit(1, f"Capture failed: {exc}\nCheck the COM port and close Arduino Serial Monitor.\n")


if __name__ == "__main__":
    main()
