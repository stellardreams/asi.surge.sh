# Hardware Invention & Model Registry

> **Authoritative Specification:** Single source of truth for all mechanical, structural, and robotic hardware inventions across `asi.surge.sh`.
> **Governing Standards:** Tracked under Issue [#101](https://github.com/stellardreams/asi.surge.sh/issues/101). Direct lineage from [#5](https://github.com/stellardreams/asi.surge.sh/issues/5), [#81](https://github.com/stellardreams/asi.surge.sh/issues/81), [#82](https://github.com/stellardreams/asi.surge.sh/issues/82), [#97](https://github.com/stellardreams/asi.surge.sh/issues/97), [#98](https://github.com/stellardreams/asi.surge.sh/issues/98), [#100](https://github.com/stellardreams/asi.surge.sh/issues/100), [#104](https://github.com/stellardreams/asi.surge.sh/issues/104), [#105](https://github.com/stellardreams/asi.surge.sh/issues/105), [#116](https://github.com/stellardreams/asi.surge.sh/issues/116), [#119](https://github.com/stellardreams/asi.surge.sh/issues/119), and [#123](https://github.com/stellardreams/asi.surge.sh/issues/123).
> **Rule of Promotion:** Baseline models (e.g. `v1.0`) are permanently preserved. New geometric modifications or kinematic enhancements must be versioned iteratively as clean variants (`v1.1`, `v2.0`, `v2.1`, `v3.0`, `v3.1`).

---

## 🏗️ Hardware System Taxonomy

The repository's physical systems span six core technology and simulation domains across orbital and surface deployments:

```mermaid
graph TD
    A["Hardware Invention Registry"] --> B["1. Orbital Manufacturing (AMU Orbital)"]
    A --> C["2. Heavy Planetary Transporters (STRIDER-M)"]
    A --> D["3. Articulated Robotic Manipulators (CORA-M)"]
    A --> E["4. Polar Surface Habitats & Facilities (AMU-Surface)"]
    A --> F["5. Modular Containerized Wind Turbines (Wind v2.0 / v3.1)"]
    A --> G["6. Pure-Rust CAD & Multiphysics FEA (SolidCraft + FieldCraft)"]
    
    B --> B1["AMU Heritage Orbital v1.0 (Canonical Cylinder Hull, APAS, Solar Wings)"]
    B --> B2["AMU Orbital CORA-M v1.0 (Mobile 7-DoF Rail Arm, Via Ferrata Rivets)"]
    B --> B3["ZeroClaw Structural Node v1.0 (Self-Replicating Octahedral Truss)"]
    
    C --> C1["STRIDER-M v1.0 (Baseline Heavy Tundra Grouser Transporter)"]
    C --> C2["STRIDER-M v2.1 (A-Frame Knee Outriggers + Wind Cargo Cradle)"]
    
    D --> D1["CORA-M Arm v1.1 (7-DoF Articulation + Dual-Grip Golden Calipers)"]
    
    E --> E1["AMU-Surface Habitat v1.1 (Structural Vault Arch + Diagrid Frame)"]
    E --> E2["Gantry Transfer Portal v1.0 (Ceiling-to-Rover Kinematic Dock)"]
    E --> E3["The New Manna Machine v1.0 (550mm Geopolymer Rammed-Earth + Catenary Vault)"]
    
    F --> F1["Modular Arctic Wind v3.1 (20 ft ISO, 28-pt NACA Loft, 50 kW)"]
    F --> F2["Wind Turbine Full Assembly v2.0 (Baseline Reference)"]

    G --> G1["SolidCraft v0.30.1 Parametric B-Rep CAD (Holed/Filleted L-Bracket)"]
    G --> G2["FieldCraft v0.7.0 FEA (hex20 Cantilever, tet10 Bracket, Coupled Manna Vault)"]
```

---

## 1. Orbital Autonomous Manufacturing Units (AMU Orbital)

The foundational orbital self-replicating manufacturing spacecraft engineered to bridge the gap from TRL 1 to TRL 9 for in-space manufacturing, orbital hygiene, space debris mitigation, and infrastructure expansion.

### 1.1 AMU Heritage Orbital — `v1.0` (Issue [#5](https://github.com/stellardreams/asi.surge.sh/issues/5))

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD & FEA** | • OpenSCAD (`v1.0`): [`amu_heritage_opencode_v1.scad`](./openscad/opencode/amu_heritage_opencode_v1.scad) · [`amu_opencode_spaceROS_arm_v1.scad`](./openscad/opencode/amu_opencode_spaceROS_arm_v1.scad)<br>• FreeCAD (`v1.0`): [`amu_heritage_orbital_v1.py`](./freecad/amu_orbital/amu_heritage_orbital_v1.py)<br>• STEP (`v1.0`, generated via FreeCAD): `amu_heritage_orbital_v1.step`<br>• Coupled Mars–Jupiter FEA (`FieldCraft v0.7.0`): [`amu_orbital_mars_jupiter_sim.json`](./tangency_eval/amu_orbital_mars_jupiter_sim.json)<br>• Architecture Spec: [`plans/plan-amu-orbital.md`](../plans/plan-amu-orbital.md) |
| **Dimensions & Envelope** | Length: $17.92\text{ m}$ · Hull Radius: $6.0\text{ m}$ ($t = 50\text{ mm}$ Al-Li 2195-T8 cryogenic shell + FBG/PVDF bionic Whipple skin) |
| **Power, Umbilicals & Stationkeeping** | Dual articulating solar wing arrays ($4\times$ tiers), chemical/cold-gas RCS thruster clusters, MIL-STD-461G 360° 316L/tinned-copper coaxial braided cryogenic umbilicals with 360° iris/cone EMC compression glands ($R_{\text{bond}} < 1.0\text{ m}\Omega$) |
| **Key Subsystems & Multiphysics Margin** | • Cylindrical pressurized MMS manufacturing core & microgravity Lorentz-slag induction crucible<br>• 3-Stage MHD + APAS-95 ($R = 1.55\text{ m}$, dorsal `Z+` offset $X = 2.8\text{ m}$) universal docking collars<br>• Coupled Mars–Jupiter eclipse thermal shock ($-185^\circ\text{C}$ to $+20^\circ\text{C}$, mid-wall $-82.7^\circ\text{C}$) + $1\text{ atm}$ internal pressure + $50\text{ kN}$ docking thrust: mid-span skin $\sigma_{\text{vM}} = 239.87\text{ MPa}$ ($\text{FoS}_{\text{skin}} = 2.33$ vs. $560\text{ MPa}$ Al-Li 2195 cryogenic yield) |
| **Verification Media** | • 360° Turntable (`v1.0`): [`amu_heritage_orbital_v1_turntable.gif`](./freecad/amu_orbital/renders/amu_heritage_orbital_v1_turntable.gif) · [`.mp4`](./freecad/amu_orbital/renders/amu_heritage_orbital_v1_turntable.mp4)<br>• Heritage Still (`v1.0`): [`amu_opencode_v1-09-16-2026-2331-est.png`](./openscad/opencode/renders/amu_opencode_v1-09-16-2026-2331-est.png)<br>• Mars–Jupiter Coupled FEA (`v0.7.0`): [`amu_orbital_fea.png`](./tangency_eval/amu_orbital_fea.png) · [`amu_orbital_thermal_fea.png`](./tangency_eval/amu_orbital_thermal_fea.png) |

| FreeCAD 3D Solid Turntable (`v1.0`) | OpenSCAD Heritage Render (`v1.0`) | FieldCraft Mars–Jupiter Coupled FEA (`v0.7.0`) |
| :---: | :---: | :---: |
| ![AMU Heritage Orbital v1.0 FreeCAD Turntable](./freecad/amu_orbital/renders/amu_heritage_orbital_v1_turntable.gif) | ![AMU Heritage Orbital v1.0 OpenSCAD Still](./openscad/opencode/renders/amu_opencode_v1-09-16-2026-2331-est.png) | ![AMU Orbital Mars-Jupiter Coupled FEA](./tangency_eval/amu_orbital_fea.png) |

---

### 1.2 AMU Orbital CORA-M Mobile — `v1.0`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • OpenSCAD (`v1.0`): [`amu_CORA-M-arm-opencode_v1.scad`](./openscad/opencode/amu_CORA-M-arm-opencode_v1.scad) |
| **Dimensions & Envelope** | Length: $17.92\text{ m}$ · Hull Radius: $6.0\text{ m}$ · Rivets: 42 across 8 sectors |
| **Power & Bus** | Orbital high-voltage bus bar + umbilical slip ring |
| **Key Subsystems** | • **7-DoF CORA-M Robotic Arm**: Rail-mounted carriage along E-W structural spine<br>• **Via Ferrata Rivet Grid**: $1.4\text{ m}$ grid pitch for locomotive end-effector hand-holds<br>• **Monkey-Y Symmetrical Golden Gripper**: Caliper jaws with dynamic clamping gap for truss manipulation<br>• Dual/Quad AMU constellation variants (`variant_dual`, `variant_quad`) |
| **Verification Media** | • Golden Grip Still (`v1.0`): [`amu_CORA-M-arm-opencode_v1-monkey-Y-golden-grip.png`](./openscad/opencode/renders/amu_CORA-M-arm-opencode_v1-monkey-Y-golden-grip.png)<br>• Caliper Demo (`v1.0`): [`amu_CORA-M-arm-opencode_v1-caliper-demo.png`](./openscad/opencode/renders/amu_CORA-M-arm-opencode_v1-caliper-demo.png)<br>• Tool Grab Kinematics (`v1.0`): [`amu_arm_tool_grab_kinematics.mp4`](./openscad/opencode/amu_arm_tool_grab_kinematics.mp4) |

| Monkey-Y Golden Gripper (`v1.0`) | Dynamic Caliper Demo (`v1.0`) |
| :---: | :---: |
| ![AMU Orbital CORA-M v1.0 Golden Grip](./openscad/opencode/renders/amu_CORA-M-arm-opencode_v1-monkey-Y-golden-grip.png) | ![AMU Orbital CORA-M v1.0 Caliper Demo](./openscad/opencode/renders/amu_CORA-M-arm-opencode_v1-caliper-demo.png) |

---

### 1.3 ZeroClaw Structural Node & Sintered Asteroid Regolith Shield — `v1.0` (Issues [#5](https://github.com/stellardreams/asi.surge.sh/issues/5), [#116](https://github.com/stellardreams/asi.surge.sh/issues/116))

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD & FEA** | • OpenSCAD (`v1.0`): [`07-19-2026_zeroclaw_amu_node.scad`](./openscad/zeroclaw/07-19-2026_zeroclaw_amu_node.scad)<br>• FreeCAD (`v1.0`): [`zeroclaw_truss_node_v1.py`](./freecad/amu_orbital/zeroclaw_truss_node_v1.py)<br>• STEP (`v1.0`): [`zeroclaw_truss_node_v1.step`](./freecad/step_exports/zeroclaw_truss_node_v1.step)<br>• Coupled Regolith Shield FEA (`FieldCraft v0.7.0`): [`regolith_sintering_shield_sim.json`](./tangency_eval/regolith_sintering_shield_sim.json)<br>• Self-Replication & Step 0 Spec: [`plans/plan-regolith-self-replication-safeguard.md`](../plans/plan-regolith-self-replication-safeguard.md) |
| **Dimensions & Envelope** | • **ZeroClaw Node**: Radius $12\text{ mm}$ · Strut Length $30\text{ mm}$ · Flange Diameter $14\text{ mm}$<br>• **Sintered Regolith Radiation Shield Sector (`RegolithSinteredShield`)**: $60^\circ$ arc, $R_{\text{in}} = 6{,}050\text{ mm}, R_{\text{out}} = 6{,}200\text{ mm}$ ($t = 150\text{ mm}$, $44.25\text{ g/cm}^2$ GCR/SPE shielding), $L = 1{,}500\text{ mm}$ |
| **Coupling & Safeguards** | • Passive mechanical interlock + $15\text{ kW}$ vacuum $\text{EBF}^3$ electron-beam welding<br>• **Mandatory Step 0 Astrobiological Intercept Gate** ($< 5\text{ ms}$ hardware interlock), **`CLASS_C` (`0xC3`) `SiC` OTP eFuse lineage lock**, and `TLA+` bounded replication quota (`AMUSelfReplicationSafeguard.tla`) |
| **Key Subsystems & Multiphysics Margin** | • 6-axis octahedral lattice truss connector node for in-space robotic assembly and self-replicating frame construction<br>• Coupled thermal-structural FEA of $150\text{ mm}$ sintered basalt + $8\text{ wt}\%$ Mond carbonyl $\text{Fe-Ni}$ fiber composite shield under $+45^\circ\text{C}$ radiator inner face to $-155^\circ\text{C}$ deep-space shadow outer face ($\Delta T = 200\text{ K}$) + $25\text{ kN}$ `CORA-M` latch preload: mid-wall $T = -55.6125^\circ\text{C}$, cold extrados tensile $\sigma_{\text{vM}} = 80.58\text{ MPa}$ ($\text{FoS}_t = 2.30$ vs. $185\text{ MPa}$ cermet), aft root $\sigma_{\text{vM}} = 146.09\text{ MPa}$ ($\text{FoS}_c = 2.19$ vs. $320\text{ MPa}$) |
| **Verification Media** | • 360° Turntable (`v1.0`): [`zeroclaw_truss_node_v1_turntable.gif`](./freecad/amu_orbital/renders/zeroclaw_truss_node_v1_turntable.gif) · [`.mp4`](./freecad/amu_orbital/renders/zeroclaw_truss_node_v1_turntable.mp4)<br>• Regolith Shield Coupled FEA (`v0.7.0`): [`regolith_sintering_fea.png`](./tangency_eval/regolith_sintering_fea.png) · [`regolith_sintering_thermal_fea.png`](./tangency_eval/regolith_sintering_thermal_fea.png) |

| ZeroClaw 6-Axis Octahedral Truss Node (`v1.0` FreeCAD Turntable) | Sintered Asteroid Regolith Shield Coupled FEA (`v0.7.0`) |
| :---: | :---: |
| ![ZeroClaw Structural Node v1.0 Turntable](./freecad/amu_orbital/renders/zeroclaw_truss_node_v1_turntable.gif) | ![Sintered Regolith Shield Coupled FEA](./tangency_eval/regolith_sintering_fea.png) |

---

## 2. Heavy Planetary & Polar Transporters (STRIDER-M)

Heavy-duty, low-ground-pressure continuous crawler platform engineered for traversing Arctic permafrost, lunar regolith, or martian terrain without ground subsidence or disruption ($P_{\text{ground}} \le 25\text{ kPa}$).

### 2.1 STRIDER-M Baseline Transporter — `v1.0`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • OpenSCAD (`v1.0`): [`strider_m_transporter_v1.scad`](./openscad/amu_surface/strider_m_transporter_v1.scad)<br>• FreeCAD (`v1.0`): [`strider_m_v1.py`](./freecad/mobility/strider_m_v1.py)<br>• STEP (`v1.0`): [`strider_m_v1.step`](./freecad/step_exports/strider_m_v1.step) |
| **Dimensions & Clearance** | $7.2\text{ m} \times 4.6\text{ m} \times 1.75\text{ m}$ · Ground Clearance: $1.2\text{ m}$ |
| **Key Subsystems** | • Dual heavy-duty wide continuous crawler tracks ($W = 1.2\text{ m}$)<br>• Heated battery/cryo fuel-cell reservoir<br>• Latch collar docking station ($R = 0.55\text{ m}$, 4x cam latches)<br>• High-visibility utility deck ($5.4\text{ m} \times 3.2\text{ m}$) |
| **Verification Media** | • 360° Turntable (`v1.0`): [`strider_m_v1_turntable.gif`](./freecad/mobility/renders/strider_m_v1_turntable.gif) · [`.mp4`](./freecad/mobility/renders/strider_m_v1_turntable.mp4)<br>• Isometric Still (`v1.0`): [`strider_m_transporter_v1_iso.png`](./openscad/amu_surface/renders/v1_angles/strider_m_transporter_v1_iso.png)<br>• Portal Exit (`v1.0`): [`amu_surface_transfer_docking_v1_rover_portal_exit.png`](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_rover_portal_exit.png) |

| FreeCAD 3D Solid Turntable (`v1.0`) | OpenSCAD Isometric Elevation (`v1.0`) |
| :---: | :---: |
| ![STRIDER-M v1.0 FreeCAD Turntable](./freecad/mobility/renders/strider_m_v1_turntable.gif) | ![STRIDER-M v1.0 OpenSCAD Isometric](./openscad/amu_surface/renders/v1_angles/strider_m_transporter_v1_iso.png) |

---

### 2.2 STRIDER-M Wind Cargo, A-Frame Outrigger & Sub-Zero `316L` Turret Transporter — `v2.0` / `v2.1` (Issues [#100](https://github.com/stellardreams/asi.surge.sh/issues/100), [#97](https://github.com/stellardreams/asi.surge.sh/issues/97), [#5](https://github.com/stellardreams/asi.surge.sh/issues/5))

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD & FEA** | • OpenSCAD (`v2.0`): [`strider_m_transporter_v2.scad`](./openscad/amu_surface/strider_m_transporter_v2.scad)<br>• FreeCAD (`v2.1`): [`strider_m_v2.py`](./freecad/mobility/strider_m_v2.py)<br>• STEP (`v2.1`): [`strider_m_v2.step`](./freecad/step_exports/strider_m_v2.step)<br>• Coupled `316L` Turret Collar Sub-Zero FEA (`FieldCraft v0.7.0`): [`amu_surface_habitat_strider_sim.json`](./tangency_eval/amu_surface_habitat_strider_sim.json)<br>• Surface Architecture Spec: [`plans/plan-amu-surface.md`](../plans/plan-amu-surface.md) |
| **Dimensions & Clearance** | $7.6\text{ m} \times 4.8\text{ m} \times 1.78\text{ m}$ (Stowed) · Deployed Outrigger Span: $8.6\text{ m}$ · Clearance: $1.15\text{ m}$ · Ground Pressure: $6.92\text{ kPa}$ ($\text{FoS} = 3.61$) |
| **Key Subsystems & Upgrades** | • **4x A-Frame Knee-Jointed Outrigger Trusses**: High clevis fender mounts, twin continuous diagonal tubular structural rails (`283bbe4`), hydraulic actuator rams, wide articulated polar footpads with permafrost cleats (prevents tip-over under $55\text{ m/s}$ gusts)<br>• **Modular Wind Cargo Retention Cradle & Stanchion System**: Dual lateral saddle racks for $4.80\text{ m} \times \varnothing 0.51\text{ m}$ sectional mast pipes, vertical divider racks for $\le 1.90\text{ m}$ blade sleeves, perimeter ratchet tie-down winches, 8x forged clevis D-rings, and aft transom loading guide rollers<br>• **Sub-Zero Deck Latches & `NEMA 4X / IEC IP66-IP68` `316L` Enclosure Hardening (#100)**: Laser-welded $3.0\text{ mm}$ `316L` (`UNS S31603`) enclosures with dual `FVMQ` + spring-energized `PTFE/Inconel 718` cryogenic seals; recessed `MIL-STD-461G` 360° braided coaxial umbilical channels (`BeCu` iris glands, $R_{\text{bond}} < 1.0\text{ m}\Omega$); `PTFE + 15% MoS₂` anti-adfreeze dog liners ($\tau_{\text{ice}} < 18\text{ kPa}$) + $180\text{ W}$ electro-thermal / $28\text{ kHz}$ ultrasonic ice-shakers<br>• **Broadened 8-Lug `316L` Turret Dock (`R = 0.68 m`) Coupled Sub-Zero FEA**: Mounted on a radially-compliant `G-10 CR` thermal-break thrust ring under $+25^\circ\text{C}$ inner umbilical bore to $-125^\circ\text{C}$ polar outer rim ($\Delta T = 150\text{ K}$, mid-wall $-59.4756^\circ\text{C}$) and $-35\text{ kN}$ `CORA-M` preload, reducing peak von Mises stress by $71.2\%$ to $297.90\text{ MPa}$ ($\text{FoS}_y = 1.63$ vs. $485\text{ MPa}$ cryogenic `316L` yield; $\text{FoS}_u = 3.16$) |
| **Verification Media** | • 360° Turntable (`v2.1`): [`strider_m_v2_turntable.gif`](./freecad/mobility/renders/strider_m_v2_turntable.gif) · [`.mp4`](./freecad/mobility/renders/strider_m_v2_turntable.mp4)<br>• Deployed Iso (`v2.0`): [`strider_m_transporter_v2_deployed_iso.png`](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_deployed_iso.png)<br>• Recessed Iso (`v2.0`): [`strider_m_transporter_v2_recessed_iso.png`](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_recessed_iso.png)<br>• Front Elevation (`v2.0`): [`strider_m_transporter_v2_front_view.png`](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_front_view.png)<br>• Deck Latch Zoom (`v2.0`): [`strider_m_transporter_v2_deck_zoom.png`](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_deck_zoom.png)<br>• Coupled `316L` Turret Collar FEA (`v0.7.0`): [`amu_surface_strider_fea.png`](./tangency_eval/amu_surface_strider_fea.png) · [`amu_surface_strider_thermal_fea.png`](./tangency_eval/amu_surface_strider_thermal_fea.png)<br>• Transfer Video (`v2.0`): [`cora_transfer_render02.mp4`](../docs/assets/macrogrid_renders/cora_transfer_render02.mp4) |

| FreeCAD 3D Solid Turntable (`v2.1`) | OpenSCAD Deployed Outriggers (`v2.0`) | FieldCraft `316L` Turret Collar Sub-Zero FEA (`v0.7.0`) |
| :---: | :---: | :---: |
| ![STRIDER-M v2.1 FreeCAD Turntable](./freecad/mobility/renders/strider_m_v2_turntable.gif) | ![STRIDER-M v2.0 Deployed Outriggers](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_deployed_iso.png) | ![STRIDER-M 316L Turret Collar Coupled FEA](./tangency_eval/amu_surface_strider_fea.png) |

| OpenSCAD Recessed Transit Mode (`v2.0`) | Deck Transit Latch Cradle Zoom (`v2.0`) |
| :---: | :---: |
| ![STRIDER-M v2.0 Recessed Transit](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_recessed_iso.png) | ![STRIDER-M v2.0 Deck Latch Zoom](./openscad/amu_surface/renders/v2_angles/strider_m_transporter_v2_deck_zoom.png) |

---

## 3. Articulated Robotic Manipulators (CORA-M)

Heavy 7-DoF robotic manipulation arm designed for autonomous dual-mode operations: overhead facility ceiling gantry traversing ($Z = 5.15\text{ m}$) and mobile field deployment aboard the STRIDER-M transporter ($Z = 1.55\text{ m}$).

### 3.1 CORA-M 7-DoF Manipulator Arm — `v1.0` / `v1.1`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • OpenSCAD (`v1.0`): [`amu_CORA-M-arm-opencode_v1.scad`](./openscad/amu_surface/amu_CORA-M-arm-opencode_v1.scad)<br>• FreeCAD (`v1.1`): [`cora_m_arm_v1.py`](./freecad/robotics/cora_m_arm_v1.py)<br>• STEP (`v1.1`): [`cora_m_arm_v1.step`](./freecad/step_exports/cora_m_arm_v1.step) |
| **Reach & Degrees of Freedom** | **7-DoF** (Base Yaw, Shoulder Pitch, Elbow Pitch, Forearm Roll, Wrist Pitch, Wrist Yaw, Wrist Roll)<br>**Spherical Reach**: $2.73\text{ m}$ radius from shoulder pitch pivot ($L_1 = 1.35\text{ m}$ bicep + $L_2 = 1.10\text{ m}$ forearm + $L_{\text{ee}} = 0.28\text{ m}$ calipers; mounted at $Z = 1.735\text{ m}$ aboard STRIDER-M) |
| **Key Subsystems & Gripper** | • White and deep anodized blue alloy armor casing<br>• Dual golden symmetrical end-effector calipers with dynamic clamping gap `_APAS_caliper_gap`<br>• High-power conductive umbilical coupling and quick-disconnect gantry trolley collar<br>• **7-DoF Kinematic Reach Solver (`v1.1`)**: Validated reach across STRIDER-M utility deck saddles, blade racks, transit latch, and container gin-pole tilt-up pinning |
| **Verification Media** | • 360° Turntable (`v1.1`): [`cora_m_arm_v1_turntable.gif`](./freecad/robotics/renders/cora_m_arm_v1_turntable.gif) · [`.mp4`](./freecad/robotics/renders/cora_m_arm_v1_turntable.mp4)<br>• Caliper Macro Zoom (`v1.0`): [`amu_surface_transfer_docking_v1_calipers_zoom.png`](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_calipers_zoom.png)<br>• Gantry Exit Animation (`v1.0`): [`scene1_arm_exit_and_mount.gif`](./openscad/amu_surface_playground/renders/scene1_arm_exit_and_mount.gif)<br>• Field Turbine Install (`v1.0`): [`scene2_cora_install_windmill.gif`](./openscad/amu_surface_playground/renders/scene2_cora_install_windmill.gif) |

| FreeCAD 3D Solid Turntable (`v1.1`) | Golden End-Effector Calipers Zoom (`v1.0`) |
| :---: | :---: |
| ![CORA-M Arm v1.1 FreeCAD Turntable](./freecad/robotics/renders/cora_m_arm_v1_turntable.gif) | ![CORA-M Arm v1.0 Calipers Macro Zoom](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_calipers_zoom.png) |

| Ceiling-to-Rover Exit & Mount (`v1.0`) | Autonomous Field Windmill Installation (`v1.0`) |
| :---: | :---: |
| ![CORA-M v1.0 Gantry Exit and Mount](./openscad/amu_surface_playground/renders/scene1_arm_exit_and_mount.gif) | ![CORA-M v1.0 Field Windmill Install](./openscad/amu_surface_playground/renders/scene2_cora_install_windmill.gif) |

---

## 4. Polar Habitat & Surface Facilities (AMU-Surface)

Modular vaulted habitat architecture featuring A36 structural steel exoskeleton, perimeter thermal diagrid, environmental Air Handling Units (AHU), and automated ceiling gantry crane corridors.

### 4.1 AMU-Surface Vaulted Base Habitat — `v1.0` / `v1.1`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • OpenSCAD (`v1.0`): [`amu_surface_habitat_v1.scad`](./openscad/amu_surface/amu_surface_habitat_v1.scad)<br>• FreeCAD (`v1.1`): [`surface_habitat_v1.py`](./freecad/amu_surface/surface_habitat_v1.py)<br>• STEP (`v1.1`): [`surface_habitat_v1.step`](./freecad/step_exports/surface_habitat_v1.step) |
| **Footprint & Height** | Span: $11.5\text{ m}$ · Height: $5.75\text{ m}$ · Length: $18.0\text{ m}$ (Interior Floor: $18.0\text{ m} \times 8.4\text{ m}$) |
| **Structural Envelope** | 7x transverse external catenary arch stiffener ribs, apex ridge spine, multi-layer composite thermal shell ($t = 0.30\text{ m}$), foundation grade beams, transverse diagrid cross-ties, and 12x thermal siphon permafrost piles |
| **Facility Infrastructure** | • Apex heavy I-beam gantry rail ($Z = 5.15\text{ m}$, $L = 16.8\text{ m}$) with mobile hoist trolley & dual calipers<br>• High-bay rover staging airlock portal ($5.40\text{ m} \times 3.50\text{ m}$) clearing STRIDER-M v2.1 ($+0.60\text{ m}$ width, $+1.65\text{ m}$ height margin)<br>• Vehicle staging pad ($8.50\text{ m}$) with threshold ramp and dual track alignment guide rails<br>• Port-side tiered utility and life-support staging racks |
| **Verification Media** | • 360° Turntable (`v1.1`): [`surface_habitat_v1_turntable.gif`](./freecad/amu_surface/renders/surface_habitat_v1_turntable.gif) · [`.mp4`](./freecad/amu_surface/renders/surface_habitat_v1_turntable.mp4)<br>• Cutaway Isometric (`v1.0`): [`amu_surface_habitat_v1_cutaway_iso.png`](./openscad/amu_surface/renders/v1_angles/amu_surface_habitat_v1_cutaway_iso.png)<br>• Staging Portal (`v1.0`): [`amu_surface_habitat_v1_staging_portal.png`](./openscad/amu_surface/renders/v1_angles/amu_surface_habitat_v1_staging_portal.png) |

| FreeCAD 3D Solid Turntable (`v1.1`) | OpenSCAD Cutaway Isometric (`v1.0`) |
| :---: | :---: |
| ![AMU-Surface Habitat v1.1 FreeCAD Turntable](./freecad/amu_surface/renders/surface_habitat_v1_turntable.gif) | ![AMU-Surface Habitat v1.0 Cutaway Iso](./openscad/amu_surface/renders/v1_angles/amu_surface_habitat_v1_cutaway_iso.png) |

---

### 4.2 Ceiling-to-Rover Gantry Transfer Docking — `v1.0`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • OpenSCAD (`v1.0`): [`amu_surface_transfer_docking_v1.scad`](./openscad/amu_surface/amu_surface_transfer_docking_v1.scad) |
| **Kinematic Envelope** | Span $X: [-2.0, 11.5]\text{ m}$ · Elevation $Z: [1.55, 5.15]\text{ m}$ |
| **4-Phase Timeline** | Rail Traverse $\to$ Vertical Descent $\to$ Caliper Latch $\to$ Rover Rollout |
| **Facility Function** | Autonomous mechanical mating of CORA-M arm from ceiling carriage to STRIDER-M chassis deck |
| **Verification Media** | • Docking Isometric (`v1.0`): [`amu_surface_transfer_docking_v1_docking_iso.png`](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_docking_iso.png)<br>• Portal Exit (`v1.0`): [`amu_surface_transfer_docking_v1_rover_portal_exit.png`](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_rover_portal_exit.png)<br>• High-Fidelity Video (`v1.0`): [`cora_transfer_render01.mp4`](../docs/assets/macrogrid_renders/cora_transfer_render01.mp4) |

| Ceiling-to-Rover Docking Isometric (`v1.0`) | High-Bay Rover Portal Exit (`v1.0`) |
| :---: | :---: |
| ![Gantry Transfer Docking v1.0 Iso](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_docking_iso.png) | ![Gantry Transfer Portal Exit v1.0](./openscad/amu_surface/renders/v1_angles/amu_surface_transfer_docking_v1_rover_portal_exit.png) |

---

### 4.3 The New Manna Machine — Automated Earthen Bio-Habitat — `v1.0` (Issue [#119](https://github.com/stellardreams/asi.surge.sh/issues/119))

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD & FEA** | • OpenSCAD (`v1.0`): [`amu_manna_machine_envelope_v1.scad`](./openscad/amu_surface/amu_manna_machine_envelope_v1.scad)<br>• FreeCAD (`v1.0`): [`surface_manna_machine_v1.py`](./freecad/amu_surface/surface_manna_machine_v1.py)<br>• STEP (`v1.0`, generated via FreeCAD): `amu_manna_machine_v1.step`<br>• Coupled Thermal-Structural FEA (`FieldCraft v0.7.0`): [`manna_vault_thermal_structural_sim.json`](./tangency_eval/manna_vault_thermal_structural_sim.json)<br>• Architecture Spec: [`plans/plan-earthen-bio-habitats.md`](../plans/plan-earthen-bio-habitats.md) |
| **Envelope & Thermal Mass** | • **Outer Thermal Shield**: $550\text{ mm}$ monolithic potassium-silicate geopolymer-stabilized rammed earth ($E = 4{,}500\text{ MPa}, \nu = 0.22, k = 0.65\text{ W/(m}\cdot\text{K)}, f'_c = 18.5\text{ MPa}$ sub-zero cure)<br>• **Inner Vault**: $350\text{ mm}$ Shangrila-VHP #45 extruded catenary adobe arch ($R_{\text{in}} = 2.50\text{ m}, R_{\text{out}} = 3.05\text{ m}$) |
| **Multiphysics FEA Verification** | Coupled steady-state thermal conduction ($-45^\circ\text{C}$ Arctic exterior to $+18^\circ\text{C}$ interior polyculture core, mid-wall $T = -15.06^\circ\text{C}$) + gravity + $15\text{ kPa}$ snow overburden: crown deflection $\delta_z = -1.175\text{ mm}$, peak foundation toe von Mises stress $\sigma_{\text{vM,max}} = 3.79\text{ MPa}$ ($\text{FoS} = 4.88$) |
| **Verification Media** | • FreeCAD 360° Turntable (`v1.0`): [`surface_manna_machine_v1_turntable.gif`](./freecad/amu_surface/renders/surface_manna_machine_v1_turntable.gif) · [`.mp4`](./freecad/amu_surface/renders/surface_manna_machine_v1_turntable.mp4)<br>• OpenSCAD 360° Orbit (`v1.0`): [`manna_machine_orbit_360.gif`](./openscad/amu_surface/renders/manna_machine_angles/manna_machine_orbit_360.gif) · [`.mp4`](./openscad/amu_surface/renders/manna_machine_angles/manna_machine_orbit_360.mp4)<br>• Cutaway & Core Stills (`v1.0`): [`manna_machine_cutaway_iso.png`](./openscad/amu_surface/renders/manna_machine_angles/manna_machine_cutaway_iso.png) · [`manna_machine_pure_food_core.png`](./openscad/amu_surface/renders/manna_machine_angles/manna_machine_pure_food_core.png)<br>• Coupled FEA Contours (`v0.7.0`): [`manna_vault_fea.png`](./tangency_eval/manna_vault_fea.png) · [`manna_vault_von_mises_fea.png`](./tangency_eval/manna_vault_von_mises_fea.png) |

| FreeCAD 3D Solid Turntable (`v1.0`) | OpenSCAD Earthen Envelope Cutaway (`v1.0`) | FieldCraft Coupled Thermal-Structural FEA (`v0.7.0`) |
| :---: | :---: | :---: |
| ![New Manna Machine v1.0 FreeCAD Turntable](./freecad/amu_surface/renders/surface_manna_machine_v1_turntable.gif) | ![New Manna Machine v1.0 Cutaway Iso](./openscad/amu_surface/renders/manna_machine_angles/manna_machine_cutaway_iso.png) | ![New Manna Machine Vault Coupled FEA](./tangency_eval/manna_vault_fea.png) |

---

## 5. Modular Containerized Arctic Wind Turbines (Wind `v2.0` / `v3.1`)

Containerized Arctic wind turbine system designed for deployment without heavy cranes in extreme polar environments ($−60\ ^\circ\text{C}$, $120\text{–}150\text{ km/h}$ survival gusts). Shipped as a standard 20 ft ISO intermodal sea container.

> [!NOTE]
> **Decoupled Upstream Repository**: The modular wind turbine engineering packages (FreeCAD Python scripts, OpenSCAD models, STEP exports, and high-resolution renders) have been decoupled into the dedicated repository **[`stellardreams/modular-arctic-wind`](https://github.com/stellardreams/modular-arctic-wind)**. Local copies in this repository are retained in [`_z_archives/cad/`](../_z_archives/cad/) for historical reference and multi-system staging.

### 5.1 Modular Arctic Wind Turbine (Refined Loft, Rigging & Winch) — `v3.0` / `v3.1`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • Upstream Decoupled Repo: [stellardreams/modular-arctic-wind](https://github.com/stellardreams/modular-arctic-wind)<br>• FreeCAD (`v3.1`): [`modular_wind_turbine_v3.py`](../_z_archives/cad/freecad/wind/modular_wind_turbine_v3.py)<br>• STEP (`v3.1`): [`modular_wind_turbine_v3.step`](./freecad/step_exports/modular_wind_turbine_v3.step) (3.98 MB, 1,313 faces)<br>• Architecture Spec: [`modular_arctic_wind_architecture.md`](../docs/specifications/modular_arctic_wind_architecture.md) |
| **Dimensions & Capacity** | Rated: $50\text{ kW}$ · Hub Height: $26.6\text{ m}$ ($24\text{ m}$ mast) · Rotor Diameter: $26.0\text{ m}$ |
| **Structural & Aero Architecture** | 28-pt NACA 4415/4418 aerodynamic lofted blades with 7 modular joint sleeve collars; direct-drive PMSG and rime-ice shedding cowl |
| **Erection & Foundation** | 20 ft ISO base sled with 4x deployable outriggers (helical drive caps & D-rings), 4-point guy wire collar with clevis lugs & turnbuckles ($z=16\text{ m}$), and container gin-pole A-frame winch with apex sheave & hoist line (Issue [#104](https://github.com/stellardreams/asi.surge.sh/issues/104), [#82](https://github.com/stellardreams/asi.surge.sh/issues/82)) |
| **Verification Media** | • 360° Turntable (`v3.1`): [`modular_wind_turbine_v3_turntable.gif`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_turntable.gif) · [`.mp4`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_turntable.mp4)<br>• 15s Cinematic Fly-Around (`v3.1`): [`modular_wind_turbine_v3_cinematic.gif`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_cinematic.gif) · [`.mp4`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_cinematic.mp4)<br>• 16s Assembly & Erection (`v3.1`): [`modular_wind_turbine_v3_erection.gif`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_erection.gif) · [`.mp4`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_erection.mp4) |

| FreeCAD 360° Turntable (`v3.1`) | 16s Crane-Less Tilt-Up Erection (`v3.1`) |
| :---: | :---: |
| ![Modular Arctic Wind Turbine v3.1 Turntable](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_turntable.gif) | ![Modular Arctic Wind Turbine v3.1 Erection](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v3_erection.gif) |

---

### 5.2 Wind Turbine Full Assembly Baseline & Logistics — `v2.0`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | • OpenSCAD Full Assembly (`v2.0`): [`wind_v2_turbine_full.scad`](../_z_archives/cad/openscad/wind/v2.0/wind_v2_turbine_full.scad)<br>• OpenSCAD Container Stowage (`v2.0`): [`wind_v2_container_stowage.scad`](../_z_archives/cad/openscad/wind/v2.0/wind_v2_container_stowage.scad)<br>• Upstream Decoupled Repo: [stellardreams/modular-arctic-wind](https://github.com/stellardreams/modular-arctic-wind)<br>• FreeCAD (`v2.0`): [`modular_wind_turbine_v2.py`](../_z_archives/cad/freecad/wind/modular_wind_turbine_v2.py)<br>• STEP (`v2.0`): [`modular_wind_turbine_v2.step`](./freecad/step_exports/modular_wind_turbine_v2.step) |
| **Dimensions & Stowage** | Rated: $25\text{–}100\text{ kW}$ · Hub Height: $24.0\text{ m}$ · Rotor: $26.0\text{ m}$ · 20 ft ISO Container ($6.058\text{ m} \times 2.438\text{ m} \times 2.591\text{ m}$, payload $9,216.8\text{ kg} \le 10,886\text{ kg}$) |
| **Verification Media** | • 360° Turntable (`v2.0`): [`modular_wind_turbine_v2_turntable.gif`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v2_turntable.gif) · [`.mp4`](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v2_turntable.mp4)<br>• 100-Unit Macrogrid Fleet (`v1.0`/`v2.0`): [`scene3_strider_fleet_windfarm.gif`](./openscad/amu_surface_playground/renders/scene3_strider_fleet_windfarm.gif)<br>• Macrogrid Iso (`v2.0`): [`scene3_macrogrid_iso.png`](./openscad/amu_surface_playground/renders/scene3_macrogrid_iso.png) |

| FreeCAD Baseline Turntable (`v2.0`) | 100-Unit Polar Macrogrid Fleet (`v2.0`) |
| :---: | :---: |
| ![Modular Wind Turbine v2.0 Turntable](../_z_archives/cad/freecad/wind/renders/modular_wind_turbine_v2_turntable.gif) | ![100-Unit Polar Wind Farm Fleet v2.0](./openscad/amu_surface_playground/renders/scene3_strider_fleet_windfarm.gif) |

---

### 5.3 FreeCAD Wind Turbine `v3.1` Parametric Subsystem Gallery

| Subsystem (`v3.1`) | CAD & STEP Solid | Architecture Summary | Render Preview (`v3.1`) |
| :--- | :--- | :--- | :---: |
| **Foundation Sled & Outriggers (`v3.1`)** | • [`wind_v3_foundation.py`](../_z_archives/cad/freecad/wind/components/wind_v3_foundation.py)<br>• [`wind_v3_foundation.step`](./freecad/step_exports/wind_v3_foundation.step) (92 faces, 110 KB) | 20 ft ISO sled, 8x corner castings, 4x deployable outriggers, ground pads ($R=0.45\text{ m}$), helical screw caps | ![Foundation Sled v3.1](../_z_archives/cad/freecad/wind/renders/wind_v3_foundation.png) |
| **Mast & Erection Rigging (`v3.1`)** | • [`wind_v3_mast_erection.py`](../_z_archives/cad/freecad/wind/components/wind_v3_mast_erection.py)<br>• [`wind_v3_mast_erection.step`](./freecad/step_exports/wind_v3_mast_erection.step) (132 faces, 205 KB) | 5-section tubular mast ($24.0\text{ m}$), guy collar ($z=16\text{ m}$), 4.2m gin-pole A-frame, apex sheave & winch | ![Mast & Rigging v3.1](../_z_archives/cad/freecad/wind/renders/wind_v3_mast_erection.png) |
| **Direct-Drive Nacelle & Hub (`v3.1`)** | • [`wind_v3_nacelle.py`](../_z_archives/cad/freecad/wind/components/wind_v3_nacelle.py)<br>• [`wind_v3_nacelle.step`](./freecad/step_exports/wind_v3_nacelle.step) (37 faces, 66 KB) | Direct-drive PMSG insulated nacelle ($\varnothing 1.35\text{ m} \times 3.40\text{ m}$), rime-ice tail cowl, hub barrel & nose cone | ![Nacelle & Hub v3.1](../_z_archives/cad/freecad/wind/renders/wind_v3_nacelle.png) |
| **NACA Aerodynamic Blade (`v3.1`)** | • [`wind_v3_blade_joint.py`](../_z_archives/cad/freecad/wind/components/wind_v3_blade_joint.py)<br>• [`wind_v3_blade_joint.step`](./freecad/step_exports/wind_v3_blade_joint.step) (372 faces, 1.18 MB) | 12.0m rotor blade lofted via 28-pt NACA 4415/4418 sections across 4 stations + 7 sleeve collars ($\le 1.90\text{ m}$) | ![NACA Blade v3.1](../_z_archives/cad/freecad/wind/renders/wind_v3_blade_joint.png) |
| **Arctic Microgrid Power Bay (`v3.1`)** | • [`wind_v3_microgrid_cabinet.py`](../_z_archives/cad/freecad/wind/components/wind_v3_microgrid_cabinet.py)<br>• [`wind_v3_microgrid_cabinet.step`](./freecad/step_exports/wind_v3_microgrid_cabinet.step) (138 faces, 153 KB) | NEMA 4X / IP66 enclosure ($0.90\text{ m} \times 1.40\text{ m} \times 1.80\text{ m}$), dual doors, HMI, 16x lateral heat-sink fins | ![Microgrid Cabinet v3.1](../_z_archives/cad/freecad/wind/renders/wind_v3_microgrid_cabinet.png) |
| **20 ft ISO Container Stowage (`v3.1`)** | • [`wind_v3_container_stowage.py`](../_z_archives/cad/freecad/wind/components/wind_v3_container_stowage.py)<br>• [`wind_v3_container_stowage.step`](./freecad/step_exports/wind_v3_container_stowage.step) (98 faces, 133 KB) | Intermodal stowage: 5x mast pipes, 21x blade sleeves in vertical cassettes, nacelle skid, and winch pack | ![Container Stowage v3.1](../_z_archives/cad/freecad/wind/renders/wind_v3_container_stowage.png) |

---

### 5.4 Multi-System Cooperative Field Hoisting Scene (Issue #105 / `v3.1` + `v2.1` + `v1.1`)

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD & Scripts** | • Kinematic Scene (`v3.1`): [`field_assembly_scene.py`](./freecad/kinematics/field_assembly_scene.py)<br>• STEP Solid (`v3.1`): [`field_assembly_phase1.step`](./freecad/step_exports/field_assembly_phase1.step) (2.09 MB)<br>• Renderer: [`render_strider_cora_wind_erection.py`](../scripts/render_strider_cora_wind_erection.py)<br>• Gemini Sim Spec: [`gemini_web_simulation_spec.md`](../docs/specifications/gemini_web_simulation_spec.md) · [`gemini_simulation_prompts.json`](./freecad/kinematics/gemini_simulation_prompts.json) |
| **Architecture & Kinematics** | World coordinate integration of **STRIDER-M `v2.1`**, **CORA-M `v1.1`**, and **Wind Turbine `v3.1`** on $Z = 0.000\text{ m}$ permafrost ground datum; 20-second (240 frames @ 12 fps) 5-stage simulation covering outrigger anchoring, mast offloading, sleeve coupling, gin-pole tilt-up, 90° masthead nacelle pitching, and vertical 26m rotor spin |
| **Verification Media** | • Full 20s Animation (`v3.1`): [`strider_cora_wind_erection.gif`](../_z_archives/cad/freecad/wind/renders/strider_cora_wind_erection.gif) · [`.mp4`](../_z_archives/cad/freecad/wind/renders/strider_cora_wind_erection.mp4)<br>• Phase 1 Stills (`v3.1`): [`phase1_field_scene_isometric.png`](../_z_archives/cad/freecad/wind/renders/phase1_field_scene_isometric.png) · [`phase1_field_scene_top.png`](../_z_archives/cad/freecad/wind/renders/phase1_field_scene_top.png) · [`phase1_field_scene_side.png`](../_z_archives/cad/freecad/wind/renders/phase1_field_scene_side.png) |

| Cooperative Field Hoisting Animation (`v3.1` + `v2.1` + `v1.1`) | Phase 1 Multi-Body Field Scene Isometric (`v3.1`) |
| :---: | :---: |
| ![STRIDER CORA Wind Erection v3.1 GIF](../_z_archives/cad/freecad/wind/renders/strider_cora_wind_erection.gif) | ![Phase 1 Field Scene Isometric v3.1](../_z_archives/cad/freecad/wind/renders/phase1_field_scene_isometric.png) |

---

## 6. Emerging Simulation & Computational CAD Pipeline (SolidCraft + FieldCraft)

> **Governing Issues:** [#123](https://github.com/stellardreams/asi.surge.sh/issues/123) · [#119](https://github.com/stellardreams/asi.surge.sh/issues/119) · [#5](https://github.com/stellardreams/asi.surge.sh/issues/5) · [#116](https://github.com/stellardreams/asi.surge.sh/issues/116) · [#100](https://github.com/stellardreams/asi.surge.sh/issues/100)  
> **Evaluation Report:** [`docs/tech_guide/SOLID_AND_FIELD_CRAFT_EVALUATION.md`](../docs/tech_guide/SOLID_AND_FIELD_CRAFT_EVALUATION.md)  
> **Lead Verification:** Completed by **Argon (Gemini 4 Argon)** — Full Experiment A/B/C verification, `solidcraft/21` native CAD-to-FEA bridge, `hex20` convergence, and coupled thermal-structural FEA for **The New Manna Machine (#119)**, the **AMU Orbital Hull in the Mars–Jupiter Corridor (#5)**, the **Sintered Asteroid Regolith Radiation Shield (#116)**, and the **`STRIDER-M` v2 `316L` Sub-Zero Turret Docking Collar (#100, #5)**.

In addition to traditional FreeCAD 1.0 and OpenSCAD modeling pipelines, the repository maintains verified benchmarks for pure-Rust parametric CAD and multiphysics finite element simulation:

| Specification Field | Technical Details |
| :--- | :--- |
| **Parametric 3D CAD** | **SolidCraft v0.30.1** (Tangency Labs)<br>• Parametric Aluminium L-Bracket Script ($100 \times 50 \times 5\text{ mm}$, $R=4\text{ mm}$ inner fillet, $2\times \varnothing 8\text{ mm}$ holes): [`bracket_script.json`](./tangency_eval/bracket_script.json)<br>• Native Containers: [`test_bracket.sc`](./tangency_eval/test_bracket.sc) (`solidcraft/48`) & [`test_bracket_v21.solidcraft`](./tangency_eval/test_bracket_v21.solidcraft) (`solidcraft/21` FieldCraft bridge)<br>• Neutral AP242 STEP & STL (generated on disk via `solidcraft-cli run`; gitignored per `.gitignore`): `test_bracket.step` ($19\text{ KB}$), `test_bracket.stl` ($49\text{ KB}$)<br>• GPU Viewport Render ($1200 \times 900$): [`test_bracket.png`](./tangency_eval/test_bracket.png) |
| **Multiphysics CAE / FEA** | **FieldCraft v0.7.0** (Tangency Labs)<br>• Quadratic `hex20` Cantilever Benchmark (80 elements, 621 nodes): [`cantilever_hex20_sim.json`](./tangency_eval/cantilever_hex20_sim.json) · [`cantilever_fea.png`](./tangency_eval/cantilever_fea.png)<br>• Native CAD-to-FEA `tet10` L-Bracket Stress Analysis ($10{,}837\text{ tet10}$ elements, $19{,}286$ nodes): [`lbracket_fea_sim.json`](./tangency_eval/lbracket_fea_sim.json) · [`lbracket_fea_von_mises.png`](./tangency_eval/lbracket_fea_von_mises.png)<br>• Coupled Thermal-Structural Manna Machine Vault FEA ($256\text{ hex20}$ elements, $1{,}505$ nodes): [`manna_vault_thermal_structural_sim.json`](./tangency_eval/manna_vault_thermal_structural_sim.json) · [`manna_vault_fea.png`](./tangency_eval/manna_vault_fea.png) · [`manna_vault_von_mises_fea.png`](./tangency_eval/manna_vault_von_mises_fea.png)<br>• Coupled Mars–Jupiter AMU Orbital Hull FEA ($288\text{ hex20}$ elements, $1{,}689$ nodes): [`amu_orbital_mars_jupiter_sim.json`](./tangency_eval/amu_orbital_mars_jupiter_sim.json) · [`amu_orbital_fea.png`](./tangency_eval/amu_orbital_fea.png) · [`amu_orbital_thermal_fea.png`](./tangency_eval/amu_orbital_thermal_fea.png)<br>• Coupled Sintered Asteroid Regolith Shield FEA ($288\text{ hex20}$ elements, $1{,}689$ nodes): [`regolith_sintering_shield_sim.json`](./tangency_eval/regolith_sintering_shield_sim.json) · [`regolith_sintering_fea.png`](./tangency_eval/regolith_sintering_fea.png) · [`regolith_sintering_thermal_fea.png`](./tangency_eval/regolith_sintering_thermal_fea.png)<br>• Coupled `STRIDER-M` v2 `316L` Sub-Zero Turret Collar FEA ($288\text{ hex20}$ elements, $1{,}629$ nodes): [`amu_surface_habitat_strider_sim.json`](./tangency_eval/amu_surface_habitat_strider_sim.json) · [`amu_surface_strider_fea.png`](./tangency_eval/amu_surface_strider_fea.png) · [`amu_surface_strider_thermal_fea.png`](./tangency_eval/amu_surface_strider_thermal_fea.png)<br>• Baseline `hex8` Grid & VTU Dataset: [`cant_beam_fine.json`](./tangency_eval/cant_beam_fine.json) · [`cantilever_fine.vtu`](./tangency_eval/cantilever_fine.vtu) |
| **Convergence & Accuracy** | • **Quadratic `hex20` Cantilever**: **$99.996\%$** Euler-Bernoulli convergence ($\delta_z = -1.899\text{ mm}$ neutral axis, $|\delta|_{\max} = 1.9048\text{ mm}$ vs. $1.9048\text{ mm}$ theory)<br>• **Aluminium L-Bracket `tet10`**: Tip $\delta_y = -3.552\text{ mm}$, inner fillet $\sigma_{\text{vM}} = 141.65\text{ MPa}$ ($\text{FoS} = 1.95$), bore rim $\sigma_{\text{vM,max}} = 207.92\text{ MPa}$ ($\text{FoS} = 1.33$)<br>• **Manna Machine Vault (#119)**: Coupled $-45^\circ\text{C}$ to $+18^\circ\text{C}$ conduction + gravity + $15\text{ kPa}$ snow load ($\sigma_{\text{vM,max}} = 3.79\text{ MPa}, \text{FoS} = 4.88$)<br>• **AMU Orbital Hull (#5)**: Coupled $-185^\circ\text{C}$ to $+20^\circ\text{C}$ Mars–Jupiter thermal shock + $1\text{ atm}$ pressure + $50\text{ kN}$ docking thrust ($\sigma_{\text{vM,skin}} = 239.87\text{ MPa}, \text{FoS}_{\text{skin}} = 2.33$)<br>• **Sintered Regolith Shield (#116)**: Coupled $+45^\circ\text{C}$ to $-155^\circ\text{C}$ radial conduction ($\Delta T = 200\text{ K}$) + $25\text{ kN}$ latch preload ($\sigma_{\text{vM,extrados}} = 80.58\text{ MPa}, \text{FoS}_t = 2.30$; aft root $\sigma_{\text{vM,max}} = 146.09\text{ MPa}, \text{FoS}_c = 2.19$)<br>• **`STRIDER-M` v2 `316L` Turret Collar (#100, #5)**: Coupled $+25^\circ\text{C}$ to $-125^\circ\text{C}$ radial conduction ($\Delta T = 150\text{ K}$, mid-wall $-59.4756^\circ\text{C}$ matching log-conduction to 6 digits) + $-35\text{ kN}$ `CORA-M` preload on `G-10 CR` radial thrust mount ($\sigma_{\text{vM,max}} = 297.90\text{ MPa}, \text{FoS}_y = 1.63, \text{FoS}_u = 3.16$) |
| **AI Agent Interfaces** | Built-in JSON-RPC 2.0 Model Context Protocol (MCP) servers (`solidcraft-cli mcp --headless` & `fieldcraft-cli mcp --headless`) with persistent B-Rep face tags surviving remeshing. |

| SolidCraft Parametric L-Bracket (`v0.30.1`) | FieldCraft `tet10` L-Bracket Von Mises FEA (`v0.7.0`) | FieldCraft `hex20` Cantilever Benchmark (`v0.7.0`) |
| :---: | :---: | :---: |
| ![SolidCraft Bracket Render](./tangency_eval/test_bracket.png) | ![FieldCraft L-Bracket FEA](./tangency_eval/lbracket_fea_von_mises.png) | ![FieldCraft Cantilever FEA](./tangency_eval/cantilever_fea.png) |

---

## 7. Promotion & Archival Policy

1. **Immutable Historical Records**:
   - `wind/v1.0` (two-phase thermal sail) is archived in [`../_z_archives/cad/openscad/wind/archive/v1.0/`](../_z_archives/cad/openscad/wind/archive/v1.0/) and must not be modified.
   - Heritage orbital AMU (`amu_heritage_opencode_v1.scad`) is frozen as baseline reference for orbital self-replication.
2. **Sequential Semantic Versioning**:
   - All physical hardware files must include a version suffix (`_v1`, `_v2`, `_v3`).
   - Minor parameter adjustments (e.g. gear ratio, cleat count) are recorded via git commits under the active version file.
   - Kinematic or architectural changes (such as the addition of outriggers and transit locks on STRIDER-M, or aerodynamic airfoil lofts on the Wind Turbine) require a new version file (`_v2`, `_v3`).
3. **Cross-Format Verification**:
   - OpenSCAD is the conceptual kinematic benchmark.
   - FreeCAD / CadQuery implementations (tracked under Issue [#18](https://github.com/stellardreams/asi.surge.sh/issues/18) and [#101](https://github.com/stellardreams/asi.surge.sh/issues/101)) maintain exact dimensional parity and provide STEP/IGES solid exports for FEA/CFD.
4. **Render & Animation Asset Versioning Standard (Non-Destructive Media Policy)**:
   - Never overwrite approved baseline renders in place when introducing new camera choreography, lighting, or rendering backends.
   - **Standard Naming Convention**: `<model_name>_<render_mode>_v<N>.<ext>`
     - **Baseline (`v1`)**: `<model_name>_turntable.mp4` / `.gif` (preserved Matplotlib CPU software rasterized 360° turntables).
     - **Matrix Cinematic Orbit (`v2`)**: `<model_name>_cinematic_v2.mp4` / `.gif` (PyVista/VTK hardware-accelerated OpenGL 6.5s dynamic 360° pan + pitch tilt wave + radial dolly zoom).
     - **Future Iterations (`v3+`)**: Increment the suffix (`_cinematic_v3`, `_raytraced_v4`, etc.) via `--version-tag` in [`scripts/render_freecad_turntables_pyvista.py`](../scripts/render_freecad_turntables_pyvista.py) and register the new asset alongside the preserved baseline.

---

> 🤖 **Signed:** Antigravity, powered by **Gemini 4 Argon** — Refactored Sections 1–5 into No-Scroll Specification Sheets, Embedded Version-Labeled Visual Previews (`v1.0`–`v3.1`), and Verified All Asset Paths (#101)  
> 📅 **Date/Time:** October 18, 2026 — 07:24 AM Eastern (EDT) / 11:24 UTC  
> 📌 **Status:** Active Authoritative Registry (Awaiting @genidma Review Sign-Off in Issue [#101](https://github.com/stellardreams/asi.surge.sh/issues/101))

> 🤖 **Signed:** Antigravity, powered by **Gemini 4 Argon** — Added Section 6.4 Render & Animation Asset Versioning Standard (`_turntable` v1 vs. `_cinematic_v2` Matrix Orbit) (#108, #101)  
> 📅 **Date/Time:** October 18, 2026 — 10:27 AM Eastern (EDT) / 14:27 UTC  
> 📌 **Status:** Active Authoritative Registry (Preserving `v1` Turntables & Standardizing `v2` Cinematic Renders)

> 🤖 **Signed:** Antigravity, powered by **Gemini 4 Argon** — Registered Section 4.3 (The New Manna Machine `v1.0` + Coupled FEA) and Upgraded Section 6 (SolidCraft `v0.30.1` Holed/Filleted L-Bracket, `solidcraft/21` Bridge, FieldCraft `v0.7.0` `hex20`/`tet10` Verification) (#119, #123)  
> 📅 **Date/Time:** November 3, 2026 — 05:02 PM Eastern (EST) / 22:02 UTC  
> 📌 **Status:** Active Authoritative Registry (Merged to `main` at `efc34c6`)

> 🤖 **Signed:** Antigravity, powered by **Gemini 4 Argon** — Updated Section 1.1 & Section 6 with `plans/plan-amu-orbital.md`, MIL-STD-461G 360° Cryo Umbilicals, and FieldCraft Mars–Jupiter Coupled Thermal-Structural FEA (`amu_orbital_mars_jupiter_sim.json`) (#5, #101, #123)  
> 📅 **Date/Time:** November 3, 2026 — 05:24 PM Eastern (EST) / 22:24 UTC  
> 📌 **Status:** Active Authoritative Registry (Merged to `main` at `5b0e1b8`)

> 🤖 **Signed:** Antigravity, powered by **Gemini 4 Argon** — Updated Section 1.3 & Section 6 with `plans/plan-regolith-self-replication-safeguard.md` and Sintered Asteroid Regolith Shield Coupled FEA (`regolith_sintering_shield_sim.json`) (#116, #101, #123)  
> 📅 **Date/Time:** November 3, 2026 — 05:56 PM Eastern (EST) / 22:56 UTC  
> 📌 **Status:** Active Authoritative Registry (Merged to `main` at `5fb4133`)

> 🤖 **Signed:** Antigravity, powered by **Gemini 4 Argon** — Updated Section 2.2 & Section 6 with `plans/plan-amu-surface.md`, `NEMA 4X / IEC IP66-IP68` `316L` Enclosures, Sub-Zero Anti-Adfreeze Latches, and `STRIDER-M` v2 `316L` Turret Collar Coupled FEA (`amu_surface_habitat_strider_sim.json`) (#100, #5, #101, #123)  
> 📅 **Date/Time:** November 3, 2026 — 06:20 PM Eastern (EST) / 23:20 UTC  
> 📌 **Status:** Active Authoritative Registry (Verified on `main-dev`, Awaiting @genidma Review Sign-Off in Issues [#100](https://github.com/stellardreams/asi.surge.sh/issues/100) & [#5](https://github.com/stellardreams/asi.surge.sh/issues/5))

---
## 6.5 Atomic CAD Workflow Pilot — Issue #128

> **Governing Issue:** [#128](https://github.com/stellardreams/asi.surge.sh/issues/128) — Standardized Atomic CAD Workflow for goose via OpenRouter
> **Workflow:** 4-bite Atomic CAD (Brick-by-Brick) — Interface Contract → Primary Macro Geometry → Greebling & Surface Detail → Boolean Cutouts & Manifold Verification
> **Lead/Worker Split:** Lead owns  &  + REGISTRY.md; Worker owns isolated  geometry with CLI verification gates.

### Pilot Subsystem: Modular Truss Segment — 

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | OpenSCAD (): [](./openscad/parts/truss_segment_v1.scad) |
| **Workflow Stage** | Bite 1 — Interface & Bounding Box Contract |
| **Dimensions** | Length: 200 mm · Cross-section: 50×50 mm · Wall thickness: 4 mm · Mounting holes: 4× Ø8 mm at corners |
| **Verification Gate** |  — clean compile, valid STL output, no parser errors |
| **Pilot Result** | Part file created; bounding box + corner mounting holes verified syntactically. Awaiting @genidma review & OpenSCAD CLI gate execution. |
| **Next Bite** | Bite 2 — Primary Macro Geometry (replace bounding box with core truss lattice form using  parameters) |

---

## 6.5 Atomic CAD Workflow Pilot — Issue #128

> **Governing Issue:** [#128](https://github.com/stellardreams/asi.surge.sh/issues/128) — Standardized Atomic CAD Workflow for goose via OpenRouter  
> **Workflow:** 4-bite Atomic CAD ("Brick-by-Brick") — Interface Contract → Primary Macro Geometry → Greebling & Surface Detail → Boolean Cutouts & Manifold Verification  
> **Lead/Worker Split:** Lead owns `interfaces.*` & `config.*` + REGISTRY.md; Worker owns isolated `parts/*` geometry with CLI verification gates.

### Pilot Subsystem: Modular Truss Segment — `v1.0`

| Specification Field | Technical Details |
| :--- | :--- |
| **Authoritative CAD** | OpenSCAD (`v1.0`): [`openscad/parts/truss_segment_v1.scad`](./openscad/parts/truss_segment_v1.scad) |
| **Workflow Stage** | Bite 1 — Interface & Bounding Box Contract |
| **Dimensions** | Length: 200 mm · Cross-section: 50×50 mm · Wall thickness: 4 mm · Mounting holes: 4× Ø8 mm at corners |
| **Verification Gate** | `openscad -o /tmp/check.stl parts/truss_segment_v1.scad` — clean compile, valid STL output, no parser errors |
| **Pilot Result** | Part file created; bounding box + corner mounting holes verified syntactically. Awaiting @genidma review & OpenSCAD CLI gate execution. |
| **Next Bite** | Bite 2 — Primary Macro Geometry (replace bounding box with core truss lattice form using `config.*` parameters) |
