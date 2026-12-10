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
| [blink_frequency_capture.py](blink_frequency_capture.py) | Plots the live voltage and frequency spectrum, and saves samples to CSV |
| [log_blinks.py](log_blinks.py) | Windows logger for Arduino blink events, timing, LED state, and raw voltage |

## Run the prototype

1. Open `NeuroSwitchCapture/NeuroSwitchCapture.ino` in Arduino IDE. Install the **Adafruit ADS1X15** library, select **Arduino Nano** and its serial port, then upload the sketch.
2. In the repository folder, install the Python dependencies and list the available serial ports.

   ```powershell
   python -m pip install pyserial numpy matplotlib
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
