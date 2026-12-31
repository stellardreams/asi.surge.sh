// Atomic CAD Pilot Test — Issue #128
// Subsystem: Modular Truss Segment — Bite 1: Interface & Bounding Box Contract
// Part: truss_segment_v1
// Interface contract: 200mm length, 50mm square cross-section, M8 mounting holes at corners

$fn = 64;

// Global parameters (would live in config.scad)
truss_length = 200;
truss_width = 50;
truss_height = 50;
wall_thickness = 4;
hole_diameter = 8;
hole_margin = 10;

// Bounding box placeholder (Bite 1)
module bounding_box() {
    cube([truss_length, truss_width, truss_height], center = true);
}

// Mounting hole positions (corners of the cross-section)
mount_positions = [
    [-truss_width/2 + hole_margin, -truss_height/2 + hole_margin, 0],
    [ truss_width/2 - hole_margin, -truss_height/2 + hole_margin, 0],
    [-truss_width/2 + hole_margin,  truss_height/2 - hole_margin, 0],
    [ truss_width/2 - hole_margin,  truss_height/2 - hole_margin, 0]
];

// Bite 1: Bounding box only — verify clean compilation
difference() {
    bounding_box();
    // Placeholder mounting holes
    for (pos = mount_positions) {
        translate([pos[0], pos[1], 0])
            rotate([90, 0, 0])
            cylinder(h = truss_height + 10, d = hole_diameter, center = true);
    }
}

// Verify: clean compile with no errors
// Expected: valid STL output, no parser errors
