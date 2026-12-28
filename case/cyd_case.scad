// SPDX-License-Identifier: GPL-3.0-or-later
// Enclosure for the 3.2" ESP32-32E display board (LCDWIKI / QDtech E32R32P).
//
// Two parts: a front shell (screen opening, closed sides) and a back frame with
// one large window for the wires. Four M3 screws go in from the back, through
// the board's own mounting holes, into standoffs in the front shell.
//
// Coordinates: seen from the BACK of the board, component side facing you.
//   X = 0..55.04 left to right     Y = 0 at the USB-C end, 93.7 at the antenna end
//   Z = 0 at the outside of the front face, increasing towards the back
//
// Dimensions marked (cal) were read with calipers and
// agree with the maker's drawing E32R32P_Size.pdf; the rest are from the drawing.
//
// Export: part = "front" / "back". Both export lying flat, ready to print.

part = "assembled";     // "front", "back", "assembled"

/* [Board] */
pcb_w   = 55.04;        // (cal 55.0)
pcb_l   = 93.70;        // (cal 93.65)
hole_x  = [3.52, 51.52];
hole_y  = [3.5, 90.2];  // (cal: about 3.2 from the end)
stack_f = 4.10;         // glass front to board front: touch 1.2 + LCD 2.4 + tape 0.5
pcb_t   = 1.60;
total_t = 10.46;        // (cal) glass front to the top of the tallest connector
aa_w    = 48.6;         // lit area of the LCD
aa_l    = 64.8;
aa_cx   = 27.52;
aa_cy   = 49.81;
btn     = [[13.92, 3.26], [41.12, 3.26]];   // RESET, BOOT (cal 13.3 / 2.7 to the button's near edge)

/* [Enclosure] */
wall     = 2.4;
face_t   = 2.4;         // front face
back_t   = 2.4;         // back frame
max_out  = [69.85, 114.3];  // outside limit: 2.75 x 4.5 in
gap_side = 4.75;        // beside the board, where the wires turn towards the back. A mated
                        // plug sticks out about 0.5 past the board edge (Molex 53261 drawing)
gap_usb  = 1.2;         // USB-C end. About 12 leaves room for a right-angle USB-C plug
gap_ant  = 1.2;         // antenna end
glass_gap = 0.4;        // front face to glass, so nothing presses on the touch panel
over     = 0.9;         // room above the tallest connector
view_m   = 0.9;         // screen opening: margin around the lit area
corner_r = 5;
edge_c   = 0.8;         // chamfer on the front's outside edge
edge_b   = 0.4;         // same on the back frame: small, so its narrow side rails keep
                        // enough contact with the bed

/* [Screws] */
standoff_d = 7;
pilot_d    = 2.5;       // M3 straight into PETG
pilot_skin = 1.2;       // left under the pilot hole
screw_d    = 3.4;
head_d     = 6.2;
web        = 2.8;       // plastic between screw head and board; M3x8 and M3x10 both fit
post_d     = 9.2;
post_gap   = 0.1;

/* [Back window] */
rim_side = 1.5;          // frame left inside each long wall
win_y    = [10.5, 83.2];
win_r    = 4;
btn_holes = true;       // 5 mm holes to reach RESET and BOOT from the back
btn_d    = 5;
lip_h    = 2;
lip_t    = 1.2;
fit      = 0.25;

$fn = 48;

// derived heights
z_glass = face_t + glass_gap;
z_pcb   = z_glass + stack_f;            // board front
z_pcbb  = z_pcb + pcb_t;                // board back
z_back  = z_glass + total_t + over;     // inside of the back frame
z_top   = z_back + back_t;
ix = [-gap_side, pcb_w + gap_side];     // inside faces
iy = [-gap_usb,  pcb_l + gap_ant];
echo(outside = [ix[1]-ix[0]+2*wall, iy[1]-iy[0]+2*wall, z_top]);
assert(ix[1]-ix[0]+2*wall <= max_out[0] && iy[1]-iy[0]+2*wall <= max_out[1], "case is over the size limit");
echo(thread_M3x8 = 8-web-post_gap-pcb_t, thread_M3x10 = 10-web-post_gap-pcb_t,
     pilot_depth = z_pcb-pilot_skin);
echo(window = [ix[1]-ix[0]-2*rim_side, win_y[1]-win_y[0]]);

// 2D rounded box: the inside outline grown by g
module outline(g) {
    r = max(0.6, corner_r - wall + g);
    translate([ix[0]-g+r, iy[0]-g+r]) offset(r)
        square([ix[1]-ix[0]+2*g-2*r, iy[1]-iy[0]+2*g-2*r]);
}
module at_holes() for (x = hole_x, y = hole_y) translate([x, y]) children();
module slab(g, z0, h) translate([0,0,z0]) linear_extrude(h) outline(g);

module front() difference() {
    union() {
        difference() {
            union() {
                hull() { slab(wall-edge_c, 0, 0.01); slab(wall, edge_c, 0.01); }
                slab(wall, edge_c, z_back-edge_c);
            }
            slab(0, face_t, z_back);
        }
        translate([0,0,face_t-0.01]) at_holes() cylinder(d=standoff_d, h=z_pcb-face_t+0.01);
    }
    translate([0,0,pilot_skin]) at_holes() cylinder(d=pilot_d, h=z_pcb);
    translate([0,0,z_pcb-0.6]) at_holes() cylinder(d1=pilot_d, d2=pilot_d+1.2, h=0.61);
    // screen opening, 45 degree bevel that widens towards the viewer
    vw = aa_w + 2*view_m;  vl = aa_l + 2*view_m;  b = face_t - 0.8;
    translate([aa_cx, aa_cy, 0]) {
        translate([-vw/2, -vl/2, -1]) cube([vw, vl, face_t+2]);
        hull() {
            translate([-vw/2, -vl/2, b]) cube([vw, vl, 0.01]);
            translate([-vw/2-b-0.1, -vl/2-b-0.1, -0.1]) cube([vw+2*b+0.2, vl+2*b+0.2, 0.01]);
        }
    }
}

module window2d(g=0) {
    x0 = ix[0]+rim_side; x1 = ix[1]-rim_side;
    offset(win_r+g) translate([x0+win_r, win_y[0]+win_r])
        square([x1-x0-2*win_r, win_y[1]-win_y[0]-2*win_r]);
}

module back() difference() {
    union() {
        slab(wall, z_back, back_t-edge_b);
        hull() { slab(wall, z_top-edge_b-0.01, 0.01); slab(wall-edge_b, z_top-0.01, 0.01); }
        difference() {                                   // locating lip
            slab(-fit, z_back-lip_h, lip_h+0.01);
            slab(-fit-lip_t, z_back-lip_h-1, lip_h+2);
        }
        intersection() {                                 // posts down to the board
            translate([0,0,z_pcbb+post_gap]) at_holes() cylinder(d=post_d, h=z_back-z_pcbb-post_gap+0.01);
            slab(-fit, 0, z_top);
        }
    }
    translate([0,0,z_back-0.1]) linear_extrude(back_t+1) window2d();
    hull() {                                             // eased outer edge for the wires
        translate([0,0,z_top-edge_b]) linear_extrude(0.01) window2d();
        translate([0,0,z_top+0.01]) linear_extrude(0.01) window2d(edge_b);
    }
    at_holes() {
        zw = z_pcbb + post_gap + web;                    // screw head seat
        translate([0,0,z_pcb]) cylinder(d=screw_d, h=z_top);
        translate([0,0,zw]) cylinder(d=head_d, h=z_top);
        // two stepped layers so the seat bridges cleanly without supports
        translate([0,0,zw-0.2]) intersection() {
            cylinder(d=head_d, h=0.21); translate([-screw_d/2,-head_d,0]) cube([screw_d, 2*head_d, 1]); }
        translate([0,0,zw-0.4]) translate([-screw_d/2,-screw_d/2,0]) cube([screw_d, screw_d, 0.41]);
    }
    if (btn_holes) {
        for (p = btn) translate([p[0], p[1], z_back-lip_h-1]) {
            cylinder(d=btn_d, h=20);
            translate([0,0,z_top-(z_back-lip_h-1)-edge_b]) cylinder(d1=btn_d, d2=btn_d+2*edge_b+0.02, h=edge_b+0.01);
        }
    }
}

if (part == "front") front();
else if (part == "back") translate([0,0,z_top]) rotate([180,0,0]) back();
else if (part == "back_inplace") back();
else { color("dimgray") front(); color("orange") back(); }
