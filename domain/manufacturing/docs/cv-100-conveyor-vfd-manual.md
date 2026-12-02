# CV-100 Conveyor VFD Manual

> SYNTHETIC: generated for demo purposes. Not a real vendor document. Fictional values.

Applies to: Conveyors (CNV-101, CNV-201, CNV-301), model CV-100, modular belt conveyor with a variable frequency drive (VFD).

## 1. Overview

The CV-100 carries containers between filler, capper, labeler and case packer. A 1.5 kW motor driven by a VFD sets belt speed so the line stays synchronised at about 600 bpm.

## 2. Specifications

| Parameter | Nominal | Alarm / limit |
|---|---|---|
| Belt speed | 0.5-1.2 m/s | |
| Motor current | 8-14 A | VFD overload trip 16 A for 60 s |
| Motor temperature | 55-70 C | alarm 85 C |
| Vibration | 2.5-4.0 mm/s | alarm 7.1 mm/s |
| Belt tension | 120-150 N | retension below 100 N |
| Belt tracking offset | 0-3 mm | adjust above 5 mm |
| VFD carrier frequency | 4 kHz | |

## 3. Belt tracking

- Run the belt empty at 0.8 m/s for 5 minutes.
- Measure the belt edge offset against the frame marks. Acceptable offset is 0-3 mm; above 5 mm the belt must be adjusted.
- Adjust the tail roller screws in quarter-turn steps, one side only, and rerun for 5 minutes. Retension to 120-150 N.

## 4. Troubleshooting

### 4.1 Fault code table

| Code | Fault | Likely cause | First action |
|---|---|---|---|
| JAM-01 | Belt/chain jam | fallen containers, debris in the transfer | see 4.2 |
| VFD-01 | Drive overload | jam, over-tight belt, failing motor | see 4.3 |
| MOT-01 | Motor overheat | blocked cooling, sustained overload | check fan and current |
| BRG-01 | Bearing wear | roller or motor bearing | check vibration, plan replacement |
| SEN-01 | Dirty photo-eye | accumulation sensor fouled | clean lens |
| PLC-01 | Comms timeout | VFD fieldbus link lost | check cable, power-cycle drive |

### 4.2 Belt or chain jam

Fault code JAM-01. A current spike above 14 A with falling belt speed signals a jam. Typical repair time is 10-45 minutes. Apply lockout/tagout, clear fallen containers and check the transfer plates for burrs.

### 4.3 VFD overload

Fault code VFD-01. The drive trips when current exceeds 16 A for 60 seconds. Typical repair time is 20-90 minutes. After a trip, wait 2 minutes, then check belt tension (120-150 N), look for a jam, and measure motor winding resistance. Reset only after the cause is removed.

## 5. VFD parameters

| Parameter | Setting |
|---|---|
| Acceleration ramp | 3.0 s |
| Deceleration ramp | 4.0 s |
| Maximum frequency | 50 Hz |
| Overload current | 16 A |

Do not change these settings without the maintenance supervisor.

## 6. Preventive maintenance

| Interval | Task |
|---|---|
| Weekly | check belt tracking and tension |
| Monthly | lubricate roller bearings |
| Every 6 months | inspect VFD terminals, torque to 1.2 Nm |

## 7. Safety: do not

- Do not clear a jam while the belt is energised. Apply lockout/tagout first.
- Do not wear loose clothing near the belt.
- Do not reset a VFD-01 trip repeatedly without finding the cause.
- Do not retension the belt above 150 N.
- Do not bypass the emergency stop cord.
