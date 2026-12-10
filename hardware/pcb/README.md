# NeuroSwitch PCB - ADS1299 + ESP32 EEG Module Evaluation

This folder contains the PCB manufacturing package, schematic, layout, and bill of materials evaluated for a compact single-board EEG front-end inside the NeuroSwitch wearable head pod.

## Files

- **`gerbers/`** - 4-layer Gerber manufacturing files (`NeuroSwitch_EEG_Rev1.GTL`, `.GBL`, `.G1`, `.G2`, solder mask `.GTS`/`.GBS`, silkscreen `.GTO`/`.GBO`, paste `.GTP`/`.GBP`, and board outline `.GM`/`.GM1`).
- **`drill/`** - NC Drill files (`RoundHoles.TXT`, `SlotHoles.TXT`, `.DRR`, `.LDP`) for plated through-holes, mounting holes, and slots.
- **`NeuroSwitch_EEG_Rev1_Schematic_Layout.pdf`** - Full circuit schematic and PCB layout showing the ADS1299 analog front-end, ESP32-S3 microcontroller, power regulation, and electrode input filtering.
- **`NeuroSwitch_EEG_Rev1_BOM.xlsx`** - Component bill of materials with part numbers, values, and footprints.

## Evaluation Story

Our goal for the wearable headset was to shrink the EEG acquisition electronics onto a single custom board small enough to sit inside the 3D-printed head pod. Before ordering PCBs and assembling surface-mount parts, we reviewed this ADS1299 + ESP32 architecture and built a benchtop test setup using the **TI ADS1299EEGFE-PDK + ESP32-S3** development kit ([wiring pin map](../wiring/README.md)) to verify the 3-electrode signal chain and SPI readout first.

Because the development-kit bring-up did not stabilize reliably enough to sign off on fabrication within our capstone timeline, we paused custom PCB ordering and delivered the working system on **Arduino Nano + ADS1115 (`NeuroSwitchCapture.ino`)** paired with the unified `neuroswitch/` gaze and EEG interface.

---

*Reference: Open-source ADS1299 + ESP32 EEG module design by Xavier Asghar (University of Bath).*
