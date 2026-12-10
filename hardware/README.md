# NeuroSwitch Hardware - Enclosure CAD & Development-Kit Wiring

This folder contains the hardware design and bench bring-up artifacts for NeuroSwitch.

## Contents

- **`enclosure/`** - 3D-printable OpenSCAD & STL models for the wearable electronics pod:
  - `head_pod/` - Custom electronics enclosure (`bottom` with horizontal side-strap slots + `lid`, `.scad` and `.stl`)
  - `headband/` - Parametric wrap-around headband (`.scad` and `.stl`)
- **`wiring/`** - Full 3-electrode pin map and Mermaid wiring diagram for our `TI ADS1299EEGFE-PDK + ESP32-S3` development-kit bench setup.

## Enclosure Previews

| Head Pod - Bottom Enclosure | Head Pod - Lid |
|---|---|
| ![Head Pod Bottom](enclosure/head_pod_bottom_preview.png) | ![Head Pod Lid](enclosure/head_pod_lid_preview.png) |

---

### Development-Kit Bring-Up Notes

Before committing to a custom PCB, we wired and tested a **TI ADS1299EEGFE-PDK + ESP32-S3** bench setup (`wiring/README.md`) to validate the 3-electrode signal chain on development hardware. When the dev-kit bring-up did not stabilize reliably enough for a live demonstration, we pivoted to the working **Arduino Nano + ADS1115 (`NeuroSwitchCapture.ino`)** pipeline paired with the unified `neuroswitch/` gaze and EEG interface.

*Reference note: During hardware exploration we also evaluated the open-source ADS1299 + ESP32 EEG module reference design by Xavier Asghar (University of Bath).*
