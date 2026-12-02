# Line Troubleshooting LOTO Guide

> SYNTHETIC: generated for demo purposes. Generic content modelled on public-domain OSHA lockout/tagout guidance. Not legal or safety advice.

Applies to: all three bottling lines (filler, capper, labeler, conveyor, case packer, inspection camera).

## 1. Purpose

This guide gives a common first-response method for line stops and the lockout/tagout (LOTO) procedure to apply before any hands-on work. Machine-specific steps are in the individual manuals.

## 2. First response to a stop

2.1 Read the fault code on the HMI and note machine id and time.

2.2 Check the recent trend of the precursor signal (vibration, temperature, current or pressure).

2.3 Look up the code in the fault table in section 4 and the machine manual.

2.4 Record the incident, the root cause and the resolution, citing the manual section used.

## 3. Common causes

### 3.1 Sensors

Dirty photo-eyes (SEN-01) account for many short stops of 5-30 minutes. Clean the lens with a lint-free cloth.

### 3.2 Electrical and control

Comms timeouts (PLC-01) clear with a cable reseat or I/O rack power-cycle. Motor overheat (MOT-01) trips at 85 C; normal motor temperature is 55-70 C.

### 3.3 Mechanical

Bearing wear (BRG-01) shows as vibration above 7.1 mm/s against a normal 2.5-4.0 mm/s. Belt and chain jams (JAM-01) show as a current spike above 14 A.

### 3.4 Compressed air supply

Line supply air must hold 6.0 bar at the machine regulators. Pressure below 5.5 bar causes weak actuation, which shows as torque drift at cappers (TRQ-02), slow filler valves and pneumatic leak alarms (PNE-01).

Procedure when pressure is low:
1. Read the gauge at the machine regulator and at the line header. A difference of more than 0.3 bar means a restriction or leak between them.
2. Check the header compressor is loaded and the receiver is at 7.0-8.0 bar.
3. Drain the water traps and replace the filter element if the pressure drop across it is above 0.5 bar.
4. Listen and spray for leaks at fittings; fix and re-check.
5. Restore 6.0 bar and confirm the machine fault clears. If the capper still drifts, see CT-200 Capper Manual section 4.2.

Do not adjust regulators above 6.5 bar to compensate; this damages seals.

## 4. Fault code reference

| Code | Fault | Typical repair time | Precursor | Manual |
|---|---|---|---|---|
| BRG-01 | Bearing wear | 90-240 min | vibration | machine manual 4.x |
| MOT-01 | Motor overheat | 30-120 min | temperature, current | machine manual 4.x |
| JAM-01 | Belt/chain jam | 10-45 min | current spike | CV-100 manual 4.2 |
| SEN-01 | Dirty photo-eye | 5-30 min | none | clean lens |
| PNE-01 | Pneumatic leak | 15-60 min | pressure | section 3.4 |
| TRQ-02 | Capper torque drift | 20-90 min | pressure, vibration | CT-200 manual 4.2 |
| VLV-01 | Filler valve clog | 30-120 min | none | FX-300 manual 4.2 |
| GLU-01 | Labeler glue or web break | 10-40 min | none | rethread web, clean glue pot |
| VFD-01 | Drive overload | 20-90 min | current | CV-100 manual 4.3 |
| PLC-01 | Comms timeout | 5-30 min | none | reseat cable |

## 5. Lockout/tagout procedure

Apply to every task where unexpected energisation, release of stored energy or startup could injure a person.

1. Notify all affected operators that the machine will be locked out.
2. Shut down the machine with the normal stop control.
3. Isolate every energy source: electrical disconnect, air supply valve, and any product or hydraulic line.
4. Apply your personal lock and tag to each isolation point. Each person working on the machine applies their own lock.
5. Release stored energy: bleed air to 0 bar, let flywheels stop, block raised parts.
6. Verify isolation. Attempt a start at the control station and confirm nothing moves, then return the control to off.
7. After the work, check tools are removed, guards refitted and everyone clear, then remove your own lock and re-energise.

Only the person who applied a lock may remove it.

## 6. Safety: do not

- Do not remove another person's lock or tag.
- Do not rely on the stop button alone as isolation.
- Do not work inside guards without verified isolation.
- Do not restart after a trip without finding the cause.
- Do not use compressed air to blow dust from skin or clothing.
