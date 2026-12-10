# NeuroSwitch Hardware - Enclosure CAD & Development-Kit Wiring

This folder contains the hardware design and bench bring-up artifacts for NeuroSwitch.

## Contents

- **`pcb/`** - Custom EEG PCB evaluation package ([Gerbers, drill files, schematic, and BOM](pcb/README.md)).
- **`enclosure/`** - 3D-printable OpenSCAD & STL models for the wearable electronics pod:
  - `head_pod/` - Custom electronics enclosure (`bottom` with horizontal side-strap slots + `lid`, `.scad` and `.stl`)
  - `headband/` - Parametric wrap-around headband (`.scad` and `.stl`)
- **`wiring/`** - Full 3-electrode pin map and Mermaid wiring diagram for our `TI ADS1299EEGFE-PDK + ESP32-S3` development-kit bench setup.

## Enclosure Previews

| Head Pod - Bottom Enclosure | Head Pod - Lid |
|---|---|
| ![Head Pod Bottom](enclosure/head_pod_bottom_preview.png) | ![Head Pod Lid](enclosure/head_pod_lid_preview.png) |

---

### Custom PCB Exploration & Development-Kit Bring-Up

Our initial hardware goal was a compact, single-board **ADS1299 + ESP32-S3** EEG acquisition PCB to fit inside the wearable head pod (see [`pcb/README.md`](pcb/README.md)). Before committing to fabrication, we wired and tested a **TI ADS1299EEGFE-PDK + ESP32-S3** development-kit bench setup (`wiring/README.md`) to validate the 3-electrode signal chain and SPI readout. When the dev-kit bring-up did not stabilize reliably enough for a live demonstration, we held off on custom PCB fabrication and delivered the working system on **Arduino Nano + ADS1115 (`NeuroSwitchCapture.ino`)** paired with the unified `neuroswitch/` gaze and EEG interface.
