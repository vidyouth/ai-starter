"""Manufacturing seed content: machines, failure codes and incident text templates.

Failure codes, MTTR ranges and manual sections mirror the synthetic manuals in ../docs/.
Every cited section ("CT-200 Manual §6.1") exists in those manuals (tests check this).
"""

# type -> (id prefix, display name, vendor, model, criticality)
MACHINE_TYPES: dict[str, tuple[str, str, str, str, int]] = {
    "filler": ("FIL", "Filler", "Aldermere Systems", "FX-300", 3),
    "capper": ("CAP", "Capper", "Aldermere Systems", "CT-200", 3),
    "labeler": ("LBL", "Labeler", "Brightwell Packaging", "LB-150", 2),
    "conveyor": ("CNV", "Conveyor", "Corvane Motion", "CV-100", 2),
    "case_packer": ("CPK", "Case Packer", "Brightwell Packaging", "CP-400", 2),
    "inspection_camera": ("CAM", "Inspection Camera", "Optivue", "VC-500", 1),
}

# code -> (machine_type | None, category, description, mttr_min, mttr_max, precursor, manual_ref)
FAILURE_CODES: dict[str, tuple[str | None, str, str, int, int, str | None, str]] = {
    "BRG-01": (
        None,
        "mechanical",
        "Bearing wear",
        90,
        240,
        "vibration_mm_s",
        "line-troubleshooting-loto-guide#3.3",
    ),
    "MOT-01": (
        None,
        "electrical",
        "Motor overheat",
        30,
        120,
        "motor_temp_c",
        "line-troubleshooting-loto-guide#3.2",
    ),
    "JAM-01": (
        None,
        "mechanical",
        "Belt or chain jam",
        10,
        45,
        "current_a",
        "cv-100-conveyor-vfd-manual#4.2",
    ),
    "SEN-01": (
        None,
        "sensor",
        "Dirty photo-eye",
        5,
        30,
        None,
        "line-troubleshooting-loto-guide#3.1",
    ),
    "PNE-01": (
        None,
        "pneumatic",
        "Pneumatic leak",
        15,
        60,
        "pressure_bar",
        "line-troubleshooting-loto-guide#3.4",
    ),
    "TRQ-02": (
        "capper",
        "mechanical",
        "Capper torque drift",
        20,
        90,
        "pressure_bar,vibration_mm_s",
        "ct-200-capper-manual#4.2",
    ),
    "VLV-01": (
        "filler",
        "mechanical",
        "Filler valve clog",
        30,
        120,
        None,
        "fx-300-rotary-filler-manual#4.2",
    ),
    "GLU-01": (
        "labeler",
        "quality",
        "Labeler glue or web break",
        10,
        40,
        None,
        "line-troubleshooting-loto-guide#4",
    ),
    "VFD-01": (
        "conveyor",
        "electrical",
        "Drive overload",
        20,
        90,
        "current_a",
        "cv-100-conveyor-vfd-manual#4.3",
    ),
    "PLC-01": (
        None,
        "control",
        "Comms timeout",
        5,
        30,
        None,
        "line-troubleshooting-loto-guide#3.2",
    ),
}

# machine type -> {code: weight} for the random incident mix
CODE_WEIGHTS: dict[str, dict[str, int]] = {
    "filler": {
        "VLV-01": 5,
        "PNE-01": 2,
        "SEN-01": 3,
        "PLC-01": 2,
        "MOT-01": 1,
        "BRG-01": 1,
    },
    "capper": {
        "TRQ-02": 2,
        "PNE-01": 2,
        "SEN-01": 3,
        "PLC-01": 2,
        "MOT-01": 1,
        "BRG-01": 1,
    },
    "labeler": {"GLU-01": 5, "SEN-01": 3, "PLC-01": 2, "MOT-01": 1},
    "conveyor": {
        "JAM-01": 5,
        "VFD-01": 2,
        "SEN-01": 3,
        "PLC-01": 2,
        "BRG-01": 1,
        "MOT-01": 1,
    },
    "case_packer": {"JAM-01": 3, "SEN-01": 3, "PLC-01": 2, "MOT-01": 1, "PNE-01": 2},
    "inspection_camera": {"SEN-01": 4, "PLC-01": 2},
}
MACHINE_WEIGHTS: dict[str, int] = {
    "filler": 3,
    "capper": 3,
    "labeler": 3,
    "conveyor": 4,
    "case_packer": 2,
    "inspection_camera": 1,
}

# Text templates: str.format fields {machine} {n} {p} {t} {amp} {temp} {vib} {vol} {drift}.
DESCRIPTIONS: dict[str, list[str]] = {
    "TRQ-02": [
        "{machine} rejecting containers: application torque drifting outside 1.8-2.2 Nm.",
        "Operator reports loose caps on line 3; torque trend on the HMI drifted {drift} Nm over the shift.",
        "{machine} torque tester shows chuck {n} at 1.5 Nm; line stopped for inspection.",
    ],
    "VLV-01": [
        "Valve {n} underfilling ({vol} ml against 500 ml target) on {machine}.",
        "{machine} valve {n} shows no flow; fill rejects rising.",
    ],
    "JAM-01": [
        "Belt stopped on {machine}; current spike to {amp} A with falling belt speed.",
        "Containers piled up at the transfer on {machine}; jam fault raised.",
    ],
    "VFD-01": [
        "Drive overload trip on {machine}; current held above 16 A.",
        "{machine} drive tripped under load and the belt coasted to a stop.",
    ],
    "SEN-01": [
        "{machine} photo-eye reading stuck blocked; line stopped on a false 'no container'.",
        "Intermittent sensor stops on {machine}; lens looks fouled.",
    ],
    "PNE-01": [
        "Pressure on {machine} fell to {p} bar with no demand change; hissing heard near the actuators.",
        "{machine} raised a pneumatic leak alarm at {p} bar.",
    ],
    "MOT-01": [
        "{machine} main motor tripped on overheat at {temp} C.",
        "Motor temperature on {machine} climbed past {temp} C and the drive tripped.",
    ],
    "BRG-01": [
        "Vibration on {machine} reached {vib} mm/s against an alarm of 7.1 mm/s.",
        "Rising bearing noise on {machine}; vibration alarm at {vib} mm/s.",
    ],
    "GLU-01": [
        "Label web broke on {machine}; unlabelled bottles reached the case packer.",
        "Glue starvation on {machine}: labels lifting at the edges.",
    ],
    "PLC-01": [
        "{machine} lost communication with the PLC; HMI shows comms timeout.",
        "Watchdog timeout on {machine}; the line stopped itself.",
    ],
}

ROOT_CAUSES: dict[str, list[str]] = {
    "TRQ-02": [
        "Worn clutch pads (below 2.5 mm) combined with supply air dipping below 5.5 bar.",
        "Clutch pads at {t} mm and line supply air at {p} bar, below the 5.5 bar minimum.",
    ],
    "VLV-01": [
        "Product residue in the seat of valve {n}.",
        "Fibres lodged in the valve {n} seat.",
    ],
    "JAM-01": [
        "Fallen containers wedged at the transfer plate.",
        "Debris caught in the belt transfer.",
    ],
    "VFD-01": [
        "Over-tight belt after a jam raised motor current.",
        "Jam upstream overloaded the drive.",
    ],
    "SEN-01": [
        "Lens contaminated by splash and dust.",
        "Dirt film on the photo-eye lens.",
    ],
    "PNE-01": [
        "Loose fitting on the supply line.",
        "Cracked 6 mm tube or failed actuator seal.",
    ],
    "MOT-01": [
        "Blocked fan inlet screen.",
        "Sustained overload with a restricted cooling path.",
    ],
    "BRG-01": [
        "Bearing worn after long service interval.",
        "Insufficient lubrication of the bearing.",
    ],
    "GLU-01": [
        "Web tension lost after a splice; glue pot partly empty.",
        "Glue pot blocked.",
    ],
    "PLC-01": [
        "Loose network cable at the I/O rack.",
        "PLC watchdog timeout on the fieldbus.",
    ],
}

# code -> {machine_type or "*": [resolution templates]}. Each cites a real manual section.
RESOLUTIONS: dict[str, dict[str, list[str]]] = {
    "TRQ-02": {
        "*": [
            "Supply air read {p} bar at the capper regulator; restored header pressure to 6.0 bar "
            "(Line Troubleshooting Guide §3.4). Torque-tested three chucks per CT-200 Manual §4.2 "
            "and replaced the clutch pad set on chuck {n} per CT-200 Manual §6.1 (pads measured "
            "{t} mm, limit 2.5 mm). 50 containers verified at 1.8-2.2 Nm.",
            "Applied lockout/tagout, found chuck {n} pads at {t} mm and replaced the set per "
            "CT-200 Manual §6.1; air had dipped to {p} bar so the header was brought back to "
            "6.0 bar (Line Troubleshooting Guide §3.4). Torque confirmed within 1.8-2.2 Nm "
            "(CT-200 Manual §4.2).",
        ]
    },
    "VLV-01": {
        "*": [
            "Cleaned valve {n} per FX-300 Manual §5.1 (15 min soak, O-ring inspected); 10 test "
            "fills within 500 ml +/- 3 ml (FX-300 Manual §4.2).",
            "Replaced the cracked O-ring and cleaned valve {n} per FX-300 Manual §5.1; underfill "
            "cleared (FX-300 Manual §4.2).",
        ]
    },
    "JAM-01": {
        "conveyor": [
            "Locked out per Line Troubleshooting Guide §5, cleared fallen containers and "
            "checked the transfer plates for burrs per CV-100 Manual §4.2; belt restarted.",
        ],
        "*": [
            "Locked out per Line Troubleshooting Guide §5 and cleared the jam; current back "
            "below 14 A (Line Troubleshooting Guide §3.3).",
        ],
    },
    "VFD-01": {
        "*": [
            "Waited 2 minutes, checked belt tension (120-150 N) and removed the cause before "
            "resetting the drive per CV-100 Manual §4.3.",
        ]
    },
    "SEN-01": {
        "*": [
            "Cleaned the photo-eye lens with a lint-free cloth (Line Troubleshooting Guide §3.1); "
            "sensor reading restored.",
        ]
    },
    "PNE-01": {
        "capper": [
            "Located the leak at a chuck lift cylinder fitting, replaced the tubing and tightened "
            "to 8 Nm per CT-200 Manual §4.3; pressure back to 6.0 bar (Line Troubleshooting "
            "Guide §3.4).",
        ],
        "filler": [
            "Replaced the actuator seal on valve {n} (FX-300 Manual §4.1); pressure back to "
            "6.0 bar (Line Troubleshooting Guide §3.4).",
        ],
        "*": [
            "Found and fixed the fitting leak; pressure restored to 6.0 bar per Line "
            "Troubleshooting Guide §3.4.",
        ],
    },
    "MOT-01": {
        "capper": [
            "Cleared the fan inlet screen and confirmed current within 8-14 A per CT-200 "
            "Manual §4.4; motor cooled below 60 C before restart.",
        ],
        "filler": [
            "Cleared the fan and checked current 8-14 A (FX-300 Manual §4.1); restarted after "
            "cooldown.",
        ],
        "conveyor": [
            "Cleared blocked cooling and checked fan and current (CV-100 Manual §4.1).",
        ],
        "*": [
            "Motor tripped at 85 C; cleared the fan and checked current (Line Troubleshooting "
            "Guide §3.2).",
        ],
    },
    "BRG-01": {
        "capper": [
            "Replaced the gearbox bearing per CT-200 Manual §4.5; vibration back to "
            "2.5-4.0 mm/s."
        ],
        "filler": [
            "Replaced the main drive bearing (FX-300 Manual §4.1); vibration back below "
            "4.0 mm/s."
        ],
        "conveyor": [
            "Replaced the roller bearing (CV-100 Manual §4.1); vibration back to normal "
            "(Line Troubleshooting Guide §3.3)."
        ],
        "*": [
            "Replaced the worn bearing; vibration back to normal (Line Troubleshooting "
            "Guide §3.3)."
        ],
    },
    "GLU-01": {
        "*": [
            "Rethreaded the label web and cleaned the glue pot (Line Troubleshooting Guide §4).",
        ]
    },
    "PLC-01": {
        "conveyor": [
            "Checked the cable and power-cycled the drive (CV-100 Manual §4.1)."
        ],
        "*": [
            "Reseated the network cable and power-cycled the I/O rack (Line Troubleshooting "
            "Guide §3.2)."
        ],
    },
}
