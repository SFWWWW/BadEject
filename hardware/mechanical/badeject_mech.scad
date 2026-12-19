// =============================================================================
// BadEject Phase-1 Parametric Mechanical Parts (OpenSCAD Source)
// =============================================================================
// Dimensions match the verified watertight STLs produced by generate_mech_stl.py
//   1. friction_wheel_hub_68mm() : Dia 60mm hub (68mm w/ 4mm EVA tire), H=28mm
//   2. launch_chute_shroud()     : 188 x 116 x 52mm enclosed wheel guard + chute
//   3. feeder_escapement_base()  : 92 x 92 x 44mm Dia-75mm tube + MG996R mount
//   4. pitch_yaw_gimbal_yoke()   : 140 x 84 x 76mm 25kg servo + 608ZZ yoke
// =============================================================================

$fn = 64;

// Select part to render in OpenSCAD: "wheel", "shroud", "feeder", "yoke", "all"
PART = "all";

module friction_wheel_hub_68mm() {
    difference() {
        union() {
            cylinder(h = 3, d = 60);
            translate([0, 0, 3]) cylinder(h = 22, d = 56); // 4mm EVA tire groove -> Dia 68mm OD
            translate([0, 0, 25]) cylinder(h = 3, d = 60);
        }
        translate([0, 0, -1]) cylinder(h = 30, d = 8.0);   // 2212 prop-adapter shaft bore
        // 2212 16/19mm M3 mounting pattern
        for (a = [0, 90, 180, 270]) {
            r = (a % 180 == 0) ? 8.0 : 9.5;
            rotate([0, 0, a]) translate([r, 0, -1]) cylinder(h = 12, d = 3.2);
        }
        // Weight relief pocket
        translate([0, 0, 18]) difference() {
            cylinder(h = 12, d = 26);
            cylinder(h = 12, d = 20);
        }
    }
}

module launch_chute_shroud() {
    difference() {
        translate([-94, -58, 0]) cube([188, 116, 52]);
        // Inner wheel & chute chamber
        translate([-90, -54, 5]) cube([180, 108, 42]);
        // Front muzzle opening (68mm wide)
        translate([-34, 50, 5]) cube([68, 10, 42]);
        // Top feeder entry cutout
        translate([-34, -54, 46]) cube([68, 48, 8]);
        // Rear shuttle clearance slot
        translate([-16, -60, 20]) cube([32, 8, 28]);
        // Dual 2212 motor shaft cutouts at x = +-46mm (92mm spacing)
        for (sx = [-46, 46]) {
            translate([sx - 6, -6, -1]) cube([12, 12, 8]);
        }
        // Phase-2 DNP Dia-5mm optical break-beam sensor ports across breech
        translate([-96, -37, 23]) rotate([0, 90, 0]) cylinder(h = 192, d = 5.2);
    }
}

module feeder_escapement_base() {
    difference() {
        union() {
            translate([-46, -46, 0]) cube([92, 92, 6]);
            translate([-40, -40, 6]) cube([80, 80, 38]);
            translate([38, -20, 6]) cube([8, 40, 24]); // MG996R escapement mount boss
        }
        // Dia-75mm tube slip cavity + central shuttle drop chute
        translate([-36, -38, 6]) cube([72, 76, 40]);
        translate([-34, -38, -1]) cube([68, 76, 8]);
        // Escapement fork slot & MG996R body window
        translate([32, -14, 14]) cube([16, 28, 12]);
        // Corner M3 mounting notches
        for (sx = [-43, 43], sy = [-43, 43]) {
            translate([sx, sy, -1]) cylinder(h = 8, d = 3.4);
        }
    }
}

module pitch_yaw_gimbal_yoke() {
    difference() {
        union() {
            translate([-70, -42, 0]) cube([140, 84, 10]);  // Heavy base bar
            translate([-70, -34, 10]) cube([12, 68, 66]);  // Left pitch-servo upright
            translate([58, -34, 10]) cube([12, 68, 66]);   // Right 608ZZ bearing upright
        }
        // Center Yaw / 2020 / Tripod hub cutout
        translate([-10, -11, -1]) cube([20, 22, 12]);
        // Left DS3225 25kg servo pocket (40x20mm)
        translate([-72, -20, 36]) cube([16, 40, 20]);
        // Right 608ZZ (Dia 22mm) support bearing pocket
        translate([56, 0, 56]) rotate([0, 90, 0]) cylinder(h = 16, d = 22.2);
    }
}

if (PART == "wheel") friction_wheel_hub_68mm();
else if (PART == "shroud") launch_chute_shroud();
else if (PART == "feeder") feeder_escapement_base();
else if (PART == "yoke") pitch_yaw_gimbal_yoke();
else {
    translate([-110, 0, 0]) friction_wheel_hub_68mm();
    translate([0, 0, 0]) launch_chute_shroud();
    translate([0, -130, 0]) feeder_escapement_base();
    translate([0, 125, 0]) pitch_yaw_gimbal_yoke();
}
