// Neuro-Switch printed headband (ring around the head)
// Runs out of the two side strap loops of the head pod, down each side of the
// head, across the forehead and back to the pod. The pod sits at the back.
// Units: mm
//
// Coordinates (same as head pod):
//   X = left/right, Y = front(-) / back(+), Z = up
//   Origin = bottom of the head pod, centred on X=0, Y=0
//
// Band is 22 mm tall (Z) and 3.2 mm thick, so it passes through the pod's
// side loop slots (3.5 mm thick, 22 mm tall) when they are rotated to match.
//
// Export (see README.md):
//   openscad -D 'orientation="print"' -o neuro_switch_headband_print.stl neuro_switch_headband.scad
//   openscad -D 'orientation="wear"'  -o neuro_switch_headband_wear.stl  neuro_switch_headband.scad

/* [Print or wear] */
orientation = "print";   // "print" = standing on its edge on the bed, "wear" = as worn

/* [Match to head pod strap loops] */
strap_z  = 17;     // band centre height above pod bottom (head pod strap_z)
strap_w  = 22;     // band height along Z (head pod strap_w)
strap_t  = 3.2;    // band thickness (head pod slot is 3.5 thick)
tail_in  = 38;     // tail starts inside the pod, x = +/- this
corner_r = 10;     // bend radius where the band turns forward off the pod

/* [Fit to head] */
half_w   = 75;     // half width of the head at band height (side of head)
front_l  = 185;    // distance from pod centre to the front of the band (forehead)

$fn = 64;

// ---- derived ----
a = half_w;
L = front_l - half_w;   // straight side length before the forehead curve

// Left tail -> corner -> left side -> forehead arc -> right side -> corner -> right tail
function path() = concat(
    [[-tail_in, 0]],
    [for (i = [0:8]) let(t = 90 + i * 90 / 8)
        [-(a - corner_r) + corner_r * cos(t), -corner_r + corner_r * sin(t)]],
    [[-a, -L]],
    [for (i = [1:59]) let(t = 180 + i * 180 / 60)
        [a * cos(t), -L + a * sin(t)]],
    [[a, -L]],
    [for (i = [0:8]) let(t = 0 + i * 90 / 8)
        [(a - corner_r) + corner_r * cos(t), -corner_r + corner_r * sin(t)]],
    [[tail_in, 0]]
);

function tangent(P, i) =
    let(n = len(P),
        p0 = P[max(i - 1, 0)],
        p1 = P[min(i + 1, n - 1)])
    p1 - p0;

function normal(P, i) =
    let(t = tangent(P, i), l = norm(t))
    [-t[1] / l, t[0] / l];

function outline(P) =
    let(n = len(P))
    concat(
        [for (i = [0:n - 1]) P[i] + normal(P, i) * strap_t / 2],
        [for (i = [n - 1:-1:0]) P[i] - normal(P, i) * strap_t / 2]
    );

// Band: path in X-Y, extruded up Z by strap_w, centred on strap_z
module band_worn() {
    translate([0, 0, strap_z])
        linear_extrude(height = strap_w, center = true)
            polygon(outline(path()));
}

if (orientation == "print") {
    // Lift so the band sits on the bed; it stands on its 3.2 mm edge (no supports)
    translate([0, 0, -(strap_z - strap_w / 2)]) band_worn();
} else {
    band_worn();
}
