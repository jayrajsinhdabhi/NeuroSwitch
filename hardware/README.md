# NeuroSwitch Hardware — Rev 1 Custom PCB, Enclosure CAD & Wiring

This folder contains the custom hardware design artifacts created for NeuroSwitch.

## Contents

- **`pcb/`** — Planned custom EEG acquisition board (`NeuroSwitch_EEG_Rev1`):
  - `gerbers/` — Manufacturing Gerber layers (`NeuroSwitch_EEG_Rev1.*`)
  - `drill/` — NC Drill files (`NeuroSwitch_EEG_Rev1.*`)
  - `NeuroSwitch_EEG_Rev1_Schematic_Layout.pdf` — Schematic and PCB layout
  - `NeuroSwitch_EEG_Rev1_BOM.xlsx` — Bill of materials
- **`enclosure/`** — 3D-printable OpenSCAD & STL models for the wearable headset:
  - `head_pod/` — Electronics pod (`bottom` + `lid` `.scad` and `.stl`)
  - `headband/` — Parametric wrap-around headband (`print` and `wear` `.stl` + previews)
- **`wiring/`** — Full pin map and Mermaid wiring diagram for the `TI ADS1299EEGFE-PDK + ESP32-S3` development-board bench setup.

## Enclosure Previews

| Head Pod — Bottom Enclosure | Head Pod — Lid |
|---|---|
| ![Head Pod Bottom](enclosure/head_pod_bottom_preview.png) | ![Head Pod Lid](enclosure/head_pod_lid_preview.png) |

---

### Bring-Up Notes (Why Rev 1 Was Not Fabricated)

We designed the custom `NeuroSwitch_EEG_Rev1` PCB and wired the `ADS1299EEGFE-PDK + ESP32-S3` development-board bench setup (`wiring/README.md`) to validate the full signal chain before ordering boards. During bring-up we were not able to stabilize the development-board demo reliably enough to sign off on fabrication, so we held off on printing the custom PCB and delivered the working system using `NeuroSwitchCapture.ino` (ADS1115 @ 250 SPS) paired with the unified `neuroswitch/` gaze and EEG interface.
