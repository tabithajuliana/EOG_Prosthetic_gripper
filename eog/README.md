# EOG Module: Eye-Controlled Gripper (BE 5700)

Eye movements control the iris gripper. Electrodes beside the eyes pick up the eye's
electrical signal (EOG). The amplifier boosts it, the Arduino reads it 200 times a second,
and `eog_live.py` on the laptop detects eye commands and sends one-letter commands back to
the Arduino, which moves the gripper servo.

```
Electrodes -> EOG amplifier (AD620 + LM324) -> Arduino A0 -> USB -> laptop (eog_live.py)
Gripper servo <- Arduino D9 <- one-letter commands (G, R, C, W, 1, 2, 3) <- laptop
```

## Controls

| Eyes | Key | Gripper |
|---|---|---|
| Glance RIGHT (any size), hold about 1 s, back to center | `g` | GRASP: closes slowly to the angle for the chosen bead size (only when open) |
| Glance LEFT (any size), hold about 1 s, back to center | `r` | RELEASE: opens fully (only when closed) |
| Two tight blinks (squeeze, release, squeeze) | `b` | Gripper open: close 10 degrees (stops at 0). Gripper closed: open 10 degrees (stops at fully open) |
| | `1` `2` `3` | Bead size small / medium / large (only while open) |
| | `k` | LOCK / UNLOCK. While locked nothing is sent and the gripper holds still |

Keys work in the plot window or in the terminal (no Enter needed) and follow the same rules as the eyes.

## Files

| File | What it is |
|---|---|
| `eog_stream/eog_stream.ino` | Arduino sketch for normal use: streams A0, drives the gripper |
| `gripper_jog/gripper_jog.ino` | Arduino sketch for finding servo limits and angles |
| `gripper_tuner.html` | Web page (Chrome) with sliders to find the hold angle for each bead size. Needs gripper_jog on the Arduino |
| `eog_common.py` | Shared settings and detectors. Edit `PORT` here if the Arduino is not found |
| `eog_calibrate.py` | Guided calibration, about 2 minutes. Saves `eog_calibration.json` |
| `eog_live.py` | Live control with plot window |
| `eog_test.py` | Scored test: random prompts, counts correct / missed / wrong (`--lift` adds double blinks, `--idle 120` counts false triggers) |
| `eog_record.py` | Live plot of the raw signal, saved to CSV |
| `eog_blink_record.py` | Guided double blink recordings |
| `gripper_keys.py` | Keyboard-only gripper control, no EOG (backup) |

## One-time setup (Mac)

1. Install the Arduino IDE.
2. In Terminal: `pip3 install pyserial numpy scipy matplotlib`

## Wiring

- Amplifier output (LM324 pin 8, row 16 right) to Arduino **A0**.
- Breadboard 5 V and GND rails to Arduino **5V** and **GND** (AD3 supplies off and disconnected).
- Servo signal to **D9**. Servo power from the bench supply, never the Arduino 5V.
- Bench supply minus joined to Arduino GND.
- Electrodes: one beside each eye (horizontal), reference on the forehead or behind the ear.

Quick check: Arduino IDE > Tools > Serial Plotter (115200). With electrodes on, the line sits
near 550 and jumps when you glance.

## Safety

- Laptop on **battery** (charger unplugged) while the electrodes are on.
- No wall adapter on the Arduino. Laptop USB powers the Arduino and the amplifier.
- Bench supply minus must not be strapped to its earth terminal.
- Take the electrodes off before changing any wiring.

## Gripper settings (top of `eog_stream.ino`)

```cpp
const bool USE_SERVO = true;
const int MIN_US = 400;        // pulse at angle 0   = fully closed
const int MAX_US = 1500;       // pulse at angle 180 = fully open
const int OPEN_ANGLE = 180;
const int CLOSE_ANGLE[3] = {small, medium, large};   // from gripper_tuner.html
const int NUDGE_DEG = 10;      // one double blink
```

Closing is slow (1 degree every 15 ms); opening is fast. To re-tune: upload `gripper_jog.ino`,
find the angles with `gripper_tuner.html`, paste them into `eog_stream.ino`, upload it again.

## How to run

```
cd ~/Desktop/eog_code
python3 eog_calibrate.py        # follow the prompts
python3 eog_test.py --lift      # optional accuracy check
python3 eog_live.py             # live control (--no-send to watch only)
```

1. Upload `eog_stream.ino`, then close the Serial Monitor and Plotter.
2. Clean skin, gel electrodes on, wait a minute for them to settle.
3. Calibrate, then run `eog_live.py`.
4. For each bead: `1`/`2`/`3` for its size, glance right to grasp, double blink to adjust,
   `k` to lock while moving, `k` to unlock, glance left to release.

Each run saves `live_raw_<time>.csv` (every sample) and `live_events_<time>.csv` (every command).

## Backup plan

1. Eyes unreliable: keep `eog_live.py` running and use the keys.
2. `eog_live.py` will not start: `python3 gripper_keys.py` (g, r, c, w, 1, 2, 3, k, q).
3. Python not working: Arduino IDE Serial Monitor at 115200, type `G`, `R`, `C`, `W`, `1`, `2`, `3`.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Could not find the Arduino" | Set `PORT = "/dev/cu.usbmodemXXXX"` in `eog_common.py` |
| "Resource busy" | Close the Serial Monitor, Plotter, gripper_tuner or another Python script |
| Upload: "cannot open port" | Unplug and replug USB, pick the port again under Tools > Port |
| Upload: "not in sync" | Unplug the servo red wire during upload |
| `eog_calibration.json` not found | Run `eog_calibrate.py` in the same folder |
| Line stuck at 0 or very high | Check the power and A0 wires and electrode contact |
| Glances detected the wrong way | Recalibrate (electrodes may be swapped) |
| Double blinks missed | Squeeze harder on both blinks, recalibrate |
| Many false commands / hum | Keep the head still, press electrodes down, tape the leads, recalibrate |
| Gripper does not move | `USE_SERVO = true`, servo power on, grounds joined, new sketch uploaded |
| Terminal looks strange after a crash | Type `reset` and press Enter |

## How detection works

- **Glances:** the signal is filtered (60 Hz notch, 10 Hz low-pass) and turned into eye velocity.
  A glance is a fast "out" pulse then a "back" pulse the other way. It counts as a command if
  held at least 0.3 s and bigger than the calibrated minimum. The first pulse's direction gives left or right.
- **Double blink:** two detectors run side by side, and either one can trigger it.
  (1) Squeeze size: a hard squeeze moves the signal much more than a glance (about 1 V vs
  0.3 to 0.6 V), so two big pulses 0.35 to 1.8 s apart count. Big pulses are never used as glances.
  (2) Muscle buzz: a tight squeeze makes a burst of eyelid muscle signal (25 to 55 Hz); two bursts
  0.35 to 1.8 s apart count. After a double blink there is a 2 s wait before the next.

## Results and amplifier settings

- Dec 2 test: 19 of 20 correct, 8 of 8 double blinks, 0 wrong commands.
- Gain about 1080. High-pass time constant about 0.75 s (`TAU` in `eog_common.py`).
- 1 Arduino count = 4.9 mV at the output = about 4.5 uV at the electrodes.

## Folder layout

```
eog_stream/            Arduino sketch for normal use
gripper_jog/           Arduino sketch for finding servo limits
*.py                   Python: calibration, live control, testing, recording
gripper_tuner.html     Slider page for tuning the gripper angles (Chrome)
```

Results figures and the amplifier schematic are in [`../docs`](../docs).
Recordings (`*.csv`) and the personal calibration file are not stored in the repo;
run `eog_calibrate.py` to make your own.

## Team

BE 5700 (Biomechatronics), University of Pennsylvania, Fall 2026.
EOG module: Tabitha Juliana Sathish. Arm, Quest 3 and firmware: Tony Liu. Team: Hedwig Tang.
