"""
Background serial reader for NeuroSwitchCapture.ino (ADS1115 @ 250 SPS, 115200 baud).

Reads:
  - Raw samples:   timestamp_us,raw_adc  (125 uV/count)
  - Blink events:  #BLINK,timestamp_us,delta_us,GREEN|RED

Falls back to a realistic simulated EEG/alpha waveform when no Arduino is connected
or when simulate=True is passed.
"""

from collections import deque
import math
import threading
import time

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False

SAMPLE_RATE = 250
ADC_VOLTS_PER_COUNT = 0.000125
BUFFER_SECONDS = 4.0
BUFFER_LEN = int(SAMPLE_RATE * BUFFER_SECONDS)


def find_arduino_port() -> str | None:
    if not HAS_SERIAL:
        return None
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''}".lower()
        if any(k in desc for k in ("arduino", "ch340", "cp210", "usb serial", "ftdi")):
            return p.device
    return ports[0].device


class NeuroSwitchSignalReader:
    """Thread-safe live waveform & hardware blink event reader."""

    def __init__(self, port: str | None = None, baud: int = 115200, simulate: bool = False):
        self.requested_port = port
        self.baud = baud
        self.simulate = simulate or (not HAS_SERIAL)
        self.active_port: str | None = None
        self.status = "Connecting..."

        self._lock = threading.Lock()
        self._samples: deque[float] = deque([1.65] * BUFFER_LEN, maxlen=BUFFER_LEN)
        self._blink_marks: deque[tuple[float, str]] = deque(maxlen=32)  # (monotonic_t, "SINGLE"|"DOUBLE")
        self._pending_double_blink = False
        self._pending_single_blink = False
        self.single_count = 0
        self.double_count = 0

        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        if not self.simulate:
            port = self.requested_port or find_arduino_port()
            if port:
                try:
                    self._read_serial(port)
                    return
                except Exception as exc:
                    self.status = f"Serial fallback ({exc})"
            else:
                self.status = "SIMULATED (no headset found)"
        else:
            self.status = "SIMULATED (250 Hz)"
        self._run_simulated()

    def _read_serial(self, port: str) -> None:
        self.active_port = port
        with serial.Serial(port, self.baud, timeout=0.05) as conn:
            self.status = f"ADS1115 250Hz ({port})"
            buf = bytearray()
            while not self._stop.is_set():
                chunk = conn.read(conn.in_waiting or 1)
                if not chunk:
                    continue
                buf.extend(chunk)
                lines = buf.split(b"\n")
                buf[:] = lines.pop()
                now = time.monotonic()
                for raw_line in lines:
                    line = raw_line.decode(errors="ignore").strip()
                    if not line:
                        continue
                    if line.startswith("#BLINK,"):
                        parts = line.split(",")
                        kind = "DOUBLE" if (len(parts) >= 4 and parts[3].upper() == "RED") else "SINGLE"
                        with self._lock:
                            self._blink_marks.append((now, kind))
                            if kind == "DOUBLE":
                                self.double_count += 1
                                self._pending_double_blink = True
                            else:
                                self.single_count += 1
                                self._pending_single_blink = True
                        continue
                    if line.startswith("#"):
                        continue
                    parts = line.split(",")
                    if len(parts) == 2:
                        try:
                            volts = int(parts[1]) * ADC_VOLTS_PER_COUNT
                            with self._lock:
                                self._samples.append(volts)
                        except ValueError:
                            pass

    def _run_simulated(self) -> None:
        t0 = time.monotonic()
        sample_idx = 0
        last_sim_blink = -10.0
        while not self._stop.is_set():
            now = time.monotonic()
            elapsed = now - t0
            target = int(elapsed * SAMPLE_RATE)
            while sample_idx < target:
                s = sample_idx / SAMPLE_RATE
                sample_idx += 1
                phase = s % 4.5
                blink = 0.45 * math.exp(-0.5 * ((phase - 3.2) / 0.045) ** 2)
                volts = 1.65 + 0.045 * math.sin(2.0 * math.pi * 10.0 * s) + blink
                with self._lock:
                    self._samples.append(volts)
                if abs(phase - 3.2) < 0.01 and (now - last_sim_blink) > 1.0:
                    last_sim_blink = now
                    with self._lock:
                        self._blink_marks.append((now, "SINGLE"))
                        self.single_count += 1
            time.sleep(0.01)

    def get_snapshot(self):
        """Return (samples_list, recent_blinks_list, status_str, single_count, double_count)."""
        now = time.monotonic()
        with self._lock:
            samples = list(self._samples)
            marks = [(now - t, k) for (t, k) in self._blink_marks if (now - t) <= BUFFER_SECONDS]
            return samples, marks, self.status, self.single_count, self.double_count

    def pop_double_blink(self) -> bool:
        with self._lock:
            if self._pending_double_blink:
                self._pending_double_blink = False
                return True
            return False

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=0.5)
