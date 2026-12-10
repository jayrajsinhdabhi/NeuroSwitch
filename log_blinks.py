"""Record blink events reported by NeuroSwitchCapture on a Windows PC."""

import argparse
import csv
import msvcrt
from datetime import datetime
from pathlib import Path

import serial


def parse_blink(line):
    fields = line.strip().split(",")
    if len(fields) != 4 or fields[0] != "#BLINK":
        return None
    _, timestamp, gap, led = fields
    if not timestamp.isdecimal() or (gap and not gap.isdecimal()):
        return None
    if led not in {"GREEN", "RED"}:
        return None
    return int(timestamp), f"{int(gap) / 1000:.3f}" if gap else "", led


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM5")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent / "logs"
    folder.mkdir(exist_ok=True)
    path = folder / f"blink_led_{datetime.now():%Y%m%d_%H%M%S_%f}.csv"
    raw_path = path.with_name(path.stem + "_raw.csv")
    labels = {"r": "REST", "s": "SINGLE", "d": "DOUBLE"}
    label = "REST"
    try:
        with serial.Serial(args.port, 115200, timeout=0.1) as connection:
            with (path.open("x", newline="", encoding="utf-8") as log,
                  raw_path.open("x", newline="", encoding="utf-8") as raw_log):
                writer = csv.writer(log)
                raw_writer = csv.writer(raw_log)
                writer.writerow(["pc_time", "arduino_us", "gap_ms", "led", "trial_label"])
                raw_writer.writerow(["arduino_us", "raw", "voltage_v", "trial_label"])
                log.flush()
                print(f"Blink events: {path}\nRaw signal: {raw_path}\n"
                      "R = Rest   S = Single trials   D = Double trials   Q = Stop",
                      flush=True)
                buffer = bytearray()
                received_samples = False
                while True:
                    if msvcrt.kbhit():
                        key = msvcrt.getwch().lower()
                        if key == "q":
                            return
                        if key in labels:
                            label = labels[key]
                            writer.writerow([datetime.now().isoformat(timespec="milliseconds"),
                                             "", "", "", label])
                            log.flush()
                            print(label, flush=True)
                    buffer.extend(connection.read(connection.in_waiting or 1))
                    lines = buffer.split(b"\n")
                    buffer = lines.pop()
                    for packet in lines:
                        line = packet.decode("ascii", errors="replace").strip()
                        if line.startswith(("# ERROR", "#READY")):
                            print(line, flush=True)
                        if not line.startswith("#"):
                            try:
                                timestamp, raw = map(int, line.split(","))
                            except ValueError:
                                continue
                            raw_writer.writerow([timestamp, raw, f"{raw * 0.000125:.6f}", label])
                            if not received_samples:
                                print("Receiving raw samples from the Nano.", flush=True)
                                received_samples = True
                            continue
                        event = parse_blink(line)
                        if event is None:
                            continue
                        timestamp, gap, led = event
                        writer.writerow([datetime.now().isoformat(timespec="milliseconds"),
                                         timestamp, gap, led, label])
                        log.flush()
                        print(f"{label} | {led} | gap {gap + ' ms' if gap else 'first blink'}",
                              flush=True)
                    raw_log.flush()
    except KeyboardInterrupt:
        return
    except OSError as exc:
        parser.exit(1, f"{exc}\nClose the monitor and capture app, then check the COM port.\n")


if __name__ == "__main__":
    main()
