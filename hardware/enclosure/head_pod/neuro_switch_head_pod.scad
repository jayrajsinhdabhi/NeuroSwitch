// Neuro-Switch wearable head pod
// Fits: Arduino Nano + AD8232 + ADS1115 + 2 LEDs
// Worn on back of head; electrode cable exits toward forehead (-Y).
// Units: mm
//
// Export:
//   openscad -o neuro_switch_head_pod_bottom.stl export_bottom.scad
//   openscad -o neuro_switch_head_pod_lid.stl    export_lid.scad

/* [Which part] */
// Do NOT assign EXPORT here. export_bottom.scad / export_lid.scad set it.

/* [Outer size] */
length = 95;   // left-right along headband
width  = 58;   // front-back (forehead = -Y)
height = 32;
wall   = 2.2;
corner_r = 8;
lid_h  = 3.0;
gap    = 0.25;

/* [Headband side loops] */
strap_w = 22;      // elastic width
strap_slot_h = 3.5;
strap_loop_t = 3.0; // loop thickness outside the box
strap_z = 17;       // height of slot center (v3: lowered so band sits below lid)

/* [Ports] — all cutters intentionally oversize so they pierce fully */
usb_w = 10.0;
usb_h = 5.0;
usb_z = 8;
usb_y = 0;

cable_d = 10.0;

led_d = 5.8;
led_spacing = 18;
led_z = 14;

/* [Internal board posts] */
post_d = 5.5;
post_hole = 2.2;
post_h = 6;

// Extra punch depth beyond the wall so no skin is left
punch = wall + 6;

module rounded_box(l, w, h, r) {
  hull() {
    for (x = [-l/2 + r, l/2 - r])
      for (y = [-w/2 + r, w/2 - r])
        translate([x, y, 0])
          cylinder(h = h, r = r, $fn = 32);
  }
}

module shell_outer() {
  rounded_box(length, width, height, corner_r);
}

module shell_inner() {
  translate([0, 0, wall])
    rounded_box(length - 2*wall, width - 2*wall, height + 1, max(1, corner_r - wall));
}

// Side strap loops (left and right) — do NOT cut the LED face
module strap_loops_solid() {
  for (side = [-1, 1]) {
    translate([side * (length/2 + strap_loop_t/2 - 0.01), 0, strap_z])
      cube([strap_loop_t + 0.02, strap_slot_h + 6, strap_w + 6], center = true);
  }
}

module strap_loops_cut() {
  for (side = [-1, 1]) {
    // slot through the loop + into the box wall so strap can pass
    translate([side * (length/2 + strap_loop_t/2), 0, strap_z])
      cube([strap_loop_t + wall + 4, strap_slot_h, strap_w], center = true);
  }
}

module usb_cut() {
  // Left wall (-X): Nano USB — punch fully inside
  translate([-length/2 + wall/2, usb_y, usb_z + usb_h/2])
    cube([punch, usb_w, usb_h], center = true);
}

module cable_cut() {
  // Front wall (-Y): electrode cable toward forehead
  translate([0, -width/2 + wall/2, wall + cable_d/2 + 1.5])
    rotate([90, 0, 0])
      cylinder(h = punch, d = cable_d, $fn = 40, center = true);
  // open slot down to floor so cable drops in without threading the plug
  translate([0, -width/2 + wall/2, wall + (cable_d/2 + 1.5)/2])
    cube([cable_d * 0.9, punch, cable_d/2 + 1.5 + 0.2], center = true);
}

module led_cuts() {
  // Outer face (+Y): two round LED holes, fully through
  for (x = [-led_spacing/2, led_spacing/2]) {
    translate([x, width/2 - wall/2, led_z])
      rotate([90, 0, 0])
        cylinder(h = punch, d = led_d, $fn = 40, center = true);
  }
}

module board_post(x, y) {
  difference() {
    translate([x, y, wall])
      cylinder(h = post_h, d = post_d, $fn = 24);
    translate([x, y, wall - 0.1])
      cylinder(h = post_h + 0.2, d = post_hole, $fn = 16);
  }
}

module internal_posts() {
  // Nano (USB facing -X)
  board_post(-28,  10);
  board_post(-28, -10);
  board_post( -6,  10);
  board_post( -6, -10);

  // ADS1115
  board_post( 8,  8);
  board_post( 8, -8);

  // AD8232 near cable exit
  board_post( 26, -12);
  board_post( 26,   6);
  board_post( 40, -12);
  board_post( 40,   6);
}

// Snap pockets on the long walls (inside), near the top
module snap_pockets() {
  for (y = [-width/2 + wall/2, width/2 - wall/2]) {
    for (x = [-25, 25]) {
      translate([x, y, height - lid_h - 1.2])
        cube([8, wall + 0.2, 2.2], center = true);
    }
  }
}

// Matching snap bumps on the lid flange
module snap_bumps() {
  for (y = [-(width/2 - wall - gap - 0.6), (width/2 - wall - gap - 0.6)]) {
    for (x = [-25, 25]) {
      translate([x, y, wall + lid_h - 1.4])
        cube([7, 1.4, 1.6], center = true);
    }
  }
}

module bottom_part() {
  difference() {
    union() {
      shell_outer();
      strap_loops_solid();
    }
    shell_inner();
    strap_loops_cut();
    usb_cut();
    cable_cut();
    led_cuts();
    snap_pockets();
    // lid recess / seat
    translate([0, 0, height - lid_h + 0.05])
      rounded_box(length - 2*wall + gap, width - 2*wall + gap, lid_h + 0.1, max(1, corner_r - wall));
  }
  internal_posts();
}

module lid_part() {
  difference() {
    union() {
      rounded_box(length, width, wall, corner_r);
      translate([0, 0, wall - 0.01])
        rounded_box(length - 2*wall - 2*gap, width - 2*wall - 2*gap, lid_h, max(1, corner_r - wall - gap));
      snap_bumps();
    }
    translate([0, 0, wall])
      rounded_box(length - 4*wall, width - 4*wall, lid_h + 0.2, max(0.5, corner_r - 2*wall));
    // vents fully through lid plate
    for (x = [-20, 0, 20])
      translate([x, 8, -1])
        cylinder(h = wall + 4, d = 2.8, $fn = 20);
  }
}

_export = is_undef(EXPORT) ? "both" : EXPORT;

if (_export == "bottom") {
  bottom_part();
} else if (_export == "lid") {
  lid_part();
} else {
  bottom_part();
  translate([0, width + 20, 0])
    lid_part();
}
