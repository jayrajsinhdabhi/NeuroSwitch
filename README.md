# NeuroSwitch

NeuroSwitch is a Sheridan College capstone prototype that uses signals from electrodes near the eyes to detect blinks and provide real-time LED feedback.

An Arduino Nano reads the AD8232 signal through an ADS1115 at approximately 250 samples per second. The first detected blink lights the green LED on D8. A second detected blink within 900 ms switches the feedback to the red LED on D9.

## Capstone demo

Eight-second animated preview.

![Animated preview of the NeuroSwitch prototype](NeuroSwitch-Demo.gif)

[Watch the full demo (MP4)](CapDemo.mp4)

## Capstone poster

[![NeuroSwitch capstone poster](NeuroSwitch-Poster.png)](NeuroSwitch-Poster-22x28-with-Shadow.pdf)

[Open the full-size poster (PDF)](NeuroSwitch-Poster-22x28-with-Shadow.pdf)

## Source code

| File | What it does |
| --- | --- |
| [NeuroSwitchCapture.ino](NeuroSwitchCapture/NeuroSwitchCapture.ino) | Arduino sketch for sampling, blink detection, and LED feedback |
| [neuroswitch/neuroswitch_app.py](neuroswitch/neuroswitch_app.py) | Unified EEG waveform + 4/6-box gaze control interface (1080p, 3D head/eye tracking, 5s dwell & double-blink click) |
| [blink_frequency_capture.py](blink_frequency_capture.py) | Plots the live voltage and frequency spectrum, and saves samples to CSV |
| [log_blinks.py](log_blinks.py) | Windows logger for Arduino blink events, timing, LED state, and raw voltage |
| [hardware/](hardware/README.md) | 3D head pod enclosure CAD, ADS1299 + ESP32-S3 dev-kit wiring pin map, and PCB evaluation package |

## Run the prototype

1. Open `NeuroSwitchCapture/NeuroSwitchCapture.ino` in Arduino IDE. Install the **Adafruit ADS1X15** library, select **Arduino Nano** and its serial port, then upload the sketch.
2. In the repository folder, install the Python dependencies and list the available serial ports.

   ```powershell
   python -m pip install -r requirements.txt
   python -m serial.tools.list_ports
   ```

3. Close Arduino Serial Monitor. Replace `COM6` with the port listed for your Nano, then run the live plot.

   ```powershell
   python .\blink_frequency_capture.py --port COM6
   ```

   To log the Arduino's blink and LED decisions, close the plot and run:

   ```powershell
   python .\log_blinks.py --port COM6
   ```

Python writes CSV output to the `logs/` folder. The live plot's blink markers use a separate Python detector. Use the event logger to check which blinks the Arduino acted on.

## Run the unified NeuroSwitch interface

After installing `requirements.txt`, run with the Arduino Nano connected (auto-detects COM port, or pass `--port COM6`):

```powershell
python .\neuroswitch\neuroswitch_app.py
```

Run without hardware connected (simulated 250 Hz EEG stream):

```powershell
python .\neuroswitch\neuroswitch_app.py --simulate
```

## Hardware & enclosure

See [hardware/README.md](hardware/README.md) for the [PCB evaluation package](hardware/pcb/README.md), the 3D-printable head pod enclosure (`.scad` and `.stl`), and the 3-electrode [ADS1299 + ESP32-S3 wiring pin map](hardware/wiring/README.md).

### Custom 4-Layer PCB (ADS1299 + ESP32)

#### Circuit Schematic
![Circuit Schematic](hardware/pcb/images/pcb_schematic.png)

#### Realistic Top View
![Realistic Top View](hardware/pcb/images/pcb_realistic_top.png)

#### 4-Layer Copper Stackup

| Layer 1 — Top Layer | Layer 2 — GND Plane |
|---|---|
| ![Top Layer](hardware/pcb/images/pcb_layer1_top.png) | ![GND Layer](hardware/pcb/images/pcb_layer2_gnd.png) |

| Layer 3 — Power Plane | Layer 4 — Bottom Layer |
|---|---|
| ![Power Layer](hardware/pcb/images/pcb_layer3_power.png) | ![Bottom Layer](hardware/pcb/images/pcb_layer4_bottom.png) |
