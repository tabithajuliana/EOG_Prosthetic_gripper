# Eye-Controlled Prosthetic Gripper for Water Beads

**BE 5700 Biomechatronics, University of Pennsylvania, Fall 2026**
Team: Tabitha Juliana Sathish, Tony Liu, Hedwig Tang

A prosthetic-style gripper that picks up and places soft water beads without crushing them.
The user steers the arm with a Meta Quest 3 headset and controls the gripper with their
**eyes**: glance right to grasp, glance left to release, double blink to fine-tune the grip.
Eye movements are read with **EOG** (electrooculography), the small voltage the eye
produces as it moves, picked up by electrodes on the skin beside the eyes.

<p align="center">
  <img src="docs/plots/8_final_results_summary.png" width="720" alt="EOG test results summary">
</p>

## How it fits together

```
                 ┌──────────────────────┐
   Eyes  ──EOG──>│ EOG amplifier        │──> Arduino ──USB──> Laptop (Python)
  (electrodes)   │ AD620 + LM324        │       ▲            detects glances
                 └──────────────────────┘       │            and blinks
                                                └── G / R / C / W commands
                                                │
                                                ▼
                                          Iris gripper servo
                                          (close to the angle for the bead size)

   Meta Quest 3 (Unity app) ──Bluetooth LE──> Arduino UNO R4 WiFi ──> Arm servos
   (finds the bead, positions the arm)                              (base, shoulder)
```

The project has three modules:

| Module | What it does | Folder | Owner |
|---|---|---|---|
| **Biosensing (EOG)** | Reads eye movements and turns them into gripper commands | [`eog/`](eog) | Tabitha |
| **Gripper design** | Iris gripper that closes evenly around a bead | [`gripper/`](gripper) | Hedwig |
| **Position control (VR)** | Quest 3 app that locates the bead and moves the arm | [`vr-quest/`](vr-quest) | Tony |

## 1. EOG biosensing module (Tabitha)

The full code, wiring, calibration and troubleshooting are in [`eog/README.md`](eog/README.md).

**Hardware.** Gel electrodes on the outer corners of both eyes (horizontal channel) and a
reference electrode. An AD620 instrumentation amplifier and LM324 op-amp stages give a total
gain of about 1080, with a high-pass filter (time constant about 0.75 s) and a 2.5 V offset so
the signal sits mid-range for the Arduino. The Arduino samples it at 200 Hz.
Schematic: [`docs/amplifier_schematic.png`](docs/amplifier_schematic.png).

**Software.** Python on the laptop:
- filters the signal (60 Hz notch, 10 Hz low-pass) and converts it to eye velocity,
- detects a glance as a fast "out" movement followed by a "back" movement,
- uses the direction for the command and requires a short hold (0.3 s) so casual eye movements are ignored,
- detects a double blink from two hard squeezes in quick succession,
- calibrates the thresholds for each user in about 2 minutes.

**Controls.**

| Eye command | Gripper |
|---|---|
| Glance right, hold about 1 s, look back | Grasp: close slowly to the angle set for the bead size |
| Glance left, hold about 1 s, look back | Release: open fully |
| Double tight blink | Open: close 10 degrees. Closed: loosen 10 degrees |
| Keyboard `k` | Lock the gripper in place (safety) |

Every eye command also has a keyboard backup (`g`, `r`, `b`).

**Avoiding crushed beads.** The gripper closes slowly (about 1 degree every 15 ms) to a
hold angle measured for each bead size (small, medium, large), instead of closing as far as
it can. The angles were tuned with a slider page ([`eog/gripper_tuner.html`](eog/gripper_tuner.html)).

**Results.** In the final scored test (Dec 2): 19 of 20 commands correct, 8 of 8 double blinks
detected, and 0 wrong commands. Plots are in [`docs/plots`](docs/plots).

## 2. Gripper design

An iris gripper: several blades rotate together and close evenly from all sides, like a camera
aperture. The team chose thicker blades so the edges do not nick the beads. One servo drives the
iris through a gear; the hold angle for each bead size is set in the EOG firmware.

Details, CAD files and photos: [`gripper/`](gripper).

## 3. Position control with Meta Quest 3 (Tony)

A Unity app on the Meta Quest 3 uses the headset's passthrough camera to locate the water bead and
sends position commands over Bluetooth Low Energy to an Arduino UNO R4 WiFi, which drives the arm's
base and shoulder servos. This is the project's closed-loop control module.

Details and code: [`vr-quest/`](vr-quest).

## Repository layout

```
README.md            This overview
eog/                 EOG module: Arduino sketches, Python detection and control, tuning page
gripper/             Gripper design: CAD and notes
vr-quest/            Quest 3 position control: Unity app and arm firmware
docs/                Amplifier schematic and results plots
```

## Quick start (EOG module)

```
pip3 install pyserial numpy scipy matplotlib
# upload eog/eog_stream/eog_stream.ino to the Arduino, then:
cd eog
python3 eog_calibrate.py
python3 eog_live.py
```

Safety: run the laptop on battery while the electrodes are on, and do not power the Arduino from a
wall adapter. See [`eog/README.md`](eog/README.md#safety).
