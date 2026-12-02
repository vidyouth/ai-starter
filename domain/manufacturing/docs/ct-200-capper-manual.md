# CT-200 Capper Manual

> SYNTHETIC: generated for demo purposes. Not a real vendor document. Fictional values.

Applies to: Capper 1/2/3 (CAP-101, CAP-201, CAP-301), model CT-200, rotary chuck capper, 600 bpm rated.

## 1. Overview

The CT-200 is a rotary capper with 12 magnetic-clutch torque chucks. Each chuck spins a closure onto the container neck and slips at a preset torque, so every cap is applied with the same tightness. Supply air at 6.0 bar drives the cap sorter, the pick-and-place head and the chuck lift cylinders.

Rated speed is 600 bpm. Motor is a 3.0 kW induction drive with a nominal current of 8-14 A under load. Do not run the machine above 650 bpm.

## 2. Specifications

| Parameter | Nominal | Alarm / limit |
|---|---|---|
| Application torque | 1.8-2.2 Nm | below 1.6 Nm or above 2.4 Nm rejects the container |
| Supply air pressure | 6.0 bar | minimum 5.5 bar, alarm below 5.5 bar |
| Gearbox vibration | 2.5-4.0 mm/s | alarm 7.1 mm/s |
| Motor temperature | 55-70 C | alarm 85 C |
| Motor current | 8-14 A | trip 18 A |
| Clutch pad thickness | 4.0 mm new | replace at 2.5 mm or less |
| Chuck count | 12 | |

## 3. Daily checks

3.1 Check the supply air gauge reads 6.0 bar (+/- 0.2) at the capper regulator while running.

3.2 Check the cap sorter chute is free of debris and the photo-eye lens is clean.

3.3 Review the torque trend on the HMI. A drift of more than 0.15 Nm from the 2.0 Nm target over a shift needs inspection under section 4.2.

## 4. Troubleshooting

### 4.1 Fault code table

| Code | Fault | Likely cause | First action |
|---|---|---|---|
| TRQ-02 | Capper torque drift | worn clutch pads, low supply air | see 4.2 |
| PNE-01 | Pneumatic leak | cracked tube, loose fitting, failed seal | see 4.3 |
| MOT-01 | Motor overheat | blocked fan, overload, worn bearing | see 4.4 |
| BRG-01 | Bearing wear | chuck spindle or gearbox bearing worn | see 4.5 |
| SEN-01 | Dirty photo-eye | cap sorter sensor lens contaminated | clean lens with lint-free cloth |
| PLC-01 | Comms timeout | loose network cable, PLC watchdog | reseat cable, power-cycle the I/O rack |

### 4.2 Torque drift

Fault code TRQ-02. The measured application torque moves outside the 1.8-2.2 Nm band, or drifts steadily by more than 0.15 Nm per shift. Typical mean time to repair is 20-90 minutes.

Two causes account for nearly all cases. First, worn clutch pads: when pad thickness falls to 2.5 mm or less the clutch slips unevenly and torque becomes erratic. Second, low supply air: when pressure at the capper regulator dips below 5.5 bar the chuck lift cylinders lose force and the closure seats poorly, which looks like low torque.

Procedure:
1. Read supply air pressure at the regulator. If it is below 5.5 bar, follow the Line Troubleshooting Guide section 3.4 first and recheck torque.
2. If air is normal, stop the machine and apply lockout/tagout per the Line Troubleshooting Guide section 5.
3. Measure the torque of three chucks with the calibrated torque tester. Any chuck outside 1.8-2.2 Nm is suspect.
4. Inspect clutch pads on the suspect chucks. Replace at 2.5 mm or less following section 6.1.
5. Restart, run 50 containers and confirm every reading is within 1.8-2.2 Nm.

A rising vibration trend together with falling air pressure over the preceding 2-6 hours is the usual precursor of TRQ-02.

### 4.3 Pneumatic leak

Fault code PNE-01. Pressure falls more than 0.3 bar below the 6.0 bar nominal with no demand change. Listen for leaks at chuck lift cylinders and sorter blow-off nozzles, then apply leak detection fluid to fittings. Replace cracked 6 mm tubing and tighten fittings to 8 Nm. Typical repair time is 15-60 minutes.

### 4.4 Motor overheat

Fault code MOT-01. Motor temperature above 85 C trips the drive. Check the cooling fan and clear the air inlet screen. Confirm current is within 8-14 A. If current is high, check the gearbox for binding before restart. Allow the motor to cool below 60 C.

### 4.5 Bearing wear

Fault code BRG-01. Gearbox vibration above 7.1 mm/s indicates bearing wear. Plan a bearing replacement; repair takes 90-240 minutes. Do not run above 7.1 mm/s for more than one shift.

## 5. Preventive maintenance

| Interval | Task |
|---|---|
| Daily | air pressure check, lens cleaning |
| Weekly | torque tester verification of all 12 chucks |
| Monthly | grease spindle bearings, inspect clutch pad thickness |
| Every 6 months | replace clutch pads regardless of wear |

## 6. Procedures

### 6.1 Clutch pad replacement

Estimated time: 45 minutes per chuck set. Tools: 4 mm hex key, torque wrench (0.5-5 Nm), clutch pad kit CT-200-CP.

1. Stop the machine and apply lockout/tagout (Line Troubleshooting Guide section 5). Bleed the supply air to 0 bar.
2. Remove the chuck cover (4 screws, 1.2 Nm).
3. Unscrew the clutch retaining nut and lift out the clutch stack.
4. Measure each pad with a caliper. New pads are 4.0 mm. Replace pads at 2.5 mm or less, always as a full set per chuck.
5. Fit the new pads, lightly oil the clutch faces with the supplied oil only (2 drops), and reassemble. Torque the retaining nut to 3.5 Nm.
6. Refit the cover, restore air to 6.0 bar, remove locks and restart.
7. Set the target torque to 2.0 Nm, run 50 containers, and verify 1.8-2.2 Nm on the torque tester.

### 6.2 Torque calibration

Calibrate with the handheld torque tester at 2.0 Nm every week. The tester must carry a calibration sticker younger than 12 months.

## 7. Safety: do not

- Do not clear a jam or reach into the chuck area while the machine is energised. Apply lockout/tagout first.
- Do not bypass the guard door interlock.
- Do not set torque above 2.4 Nm; closures and containers can crack.
- Do not use oil other than the supplied clutch oil on clutch faces.
- Do not run the machine with supply air below 5.5 bar.
