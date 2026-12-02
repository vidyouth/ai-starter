# FX-300 Rotary Filler Manual

> SYNTHETIC: generated for demo purposes. Not a real vendor document. Fictional values.

Applies to: Fillers (FIL-101, FIL-201, FIL-301), model FX-300, 24-valve rotary filler, 600 bpm rated.

## 1. Overview

The FX-300 is a rotary volumetric filler with 24 electro-pneumatic fill valves around a product bowl. Each valve opens for a timed interval, controlled by a flow meter, to dispense the target volume. Valves are actuated by 6.0 bar supply air.

## 2. Specifications

| Parameter | Nominal | Alarm / limit |
|---|---|---|
| Fill volume | 500 ml | tolerance +/- 3 ml |
| Supply air pressure | 6.0 bar | minimum 5.5 bar |
| Product bowl level | 60-80 % | low alarm 40 % |
| Product temperature | 18-24 C | alarm 30 C |
| Main drive vibration | 2.5-4.0 mm/s | alarm 7.1 mm/s |
| Main drive motor temperature | 55-70 C | alarm 85 C |
| Valve count | 24 | |

## 3. Daily checks

3.1 Verify bowl level is between 60 and 80 %.

3.2 Check supply air is 6.0 bar at the filler regulator.

3.3 Weigh 5 filled containers per valve group. All must be 500 ml +/- 3 ml.

## 4. Troubleshooting

### 4.1 Fault code table

| Code | Fault | Likely cause | First action |
|---|---|---|---|
| VLV-01 | Filler valve clog | product residue or fibres in valve seat | see 4.2 |
| PNE-01 | Pneumatic leak | actuator seal or tube leak | find leak, replace seal; supply limits in section 2 |
| SEN-01 | Dirty photo-eye | container sensor lens fouled by splash | clean lens |
| MOT-01 | Motor overheat | main drive overload | check current 8-14 A, clear fan |
| BRG-01 | Bearing wear | main drive or carousel bearing | monitor vibration, schedule replacement |
| PLC-01 | Comms timeout | network or I/O rack fault | reseat cable, power-cycle rack |

### 4.2 Valve clog

Fault code VLV-01. A valve shows underfill (below 497 ml) or no flow. Typical repair time is 30-120 minutes. Apply lockout/tagout, then do the valve cleaning in section 5.1.

### 4.3 Underfill on all valves

If every valve underfills together, check bowl level and supply air before opening any valve. Air below 5.5 bar slows valve opening and reduces volume.

## 5. Procedures

### 5.1 Valve cleaning

1. Stop the filler and apply lockout/tagout (Line Troubleshooting Guide section 5).
2. Drain the product bowl and rinse with warm water at 40 C.
3. Remove the clogged valve by releasing two clamps; torque on refit is 4 Nm.
4. Soak the valve body for 15 minutes in the approved cleaning solution at 2 % concentration.
5. Flush the seat with warm water, inspect the O-ring and replace if cracked.
6. Refit, run a CIP cycle for 10 minutes, and run 10 test fills.

### 5.2 Fill-level calibration

1. Run the machine at 300 bpm, a speed within the stable fill window.
2. Collect 10 containers per valve and weigh them.
3. Adjust the valve open time in steps of 5 ms. A 5 ms change moves volume by about 1.2 ml.
4. Repeat until all valves are within 500 ml +/- 3 ml.
5. Record the settings on the calibration sheet and return speed to 600 bpm.

## 6. Preventive maintenance

| Interval | Task |
|---|---|
| Daily | level check, check weights |
| Weekly | clean all valve seats |
| Monthly | replace valve O-rings, grease carousel |
| Every 12 months | replace actuator seals |

## 7. Safety: do not

- Do not open a valve clamp while the bowl is pressurised or energised.
- Do not use cleaning solution above 2 % concentration.
- Do not enter the carousel area without lockout/tagout.
- Do not mix cleaning chemicals.
- Do not bypass the bowl level sensor.
