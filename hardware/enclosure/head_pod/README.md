# Neuro-Switch head pod (3D enclosure)

Wearable rear-of-head box for **Arduino Nano + AD8232 + ADS1115 + 2 LEDs**.

## Files

| File | Use |
|------|-----|
| `neuro_switch_head_pod.scad` | Editable model |
| `export_bottom.scad` / `export_lid.scad` | Export helpers |
| `neuro_switch_head_pod_bottom.stl` | Print (main shell) |
| `neuro_switch_head_pod_lid.stl` | Print (lid) |

## Features (v2)

- Outer size ~ **95 × 58 × 32 mm**
- **2 round LED holes** on the outer face — cut fully through
- **USB hole** on the left wall (Nano) — cut fully through
- **Cable keyhole** on the front (−Y) for AD8232 leads — cut fully through
- **Side strap loops** (left/right) for the elastic headband — not on the LED face
- Internal posts for boards

## Headband (how to wear it)

1. Buy a wide **elastic sports headband** (~20–25 mm wide) or cut a strip from an old one.
2. Thread it through the **left loop → behind the box → right loop** (or each side separately and buckle/velcro behind the head).
3. Seat the box on the **back of the head** (not forehead).
4. Route the AD8232 **blue / black / red** cable out the front keyhole, then **forward under the headband** to:
   - forehead electrode(s)
   - earlobe / mastoid reference
5. Optional: hot-glue or sew a small fabric sleeve on the headband so the cable does not flop.

```text
  forehead electrodes
         ^
         | cable under band
   ======|======  elastic headband
         |
    [ side ] box [ side ]
     loop         loop
         |
    back of head
```

## Print

- PLA or PETG, 0.2 mm layers, 20–30% infill
- Print bottom and lid flat on the bed
- Supports: usually none
- After print: look **from inside** — you must see daylight through USB, cable, and both LED holes

## Re-export after edits

```powershell
cd C:\Users\patel\Downloads\side-projects\bci-capstone\cad\neuro_switch_head_pod
& "C:\Program Files (x86)\OpenSCAD\openscad.com" -o neuro_switch_head_pod_bottom.stl export_bottom.scad
& "C:\Program Files (x86)\OpenSCAD\openscad.com" -o neuro_switch_head_pod_lid.stl export_lid.scad
```
