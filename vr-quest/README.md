# Position Control with Meta Quest 3

Author: Tony Liu

## Overview

- A Unity app on the Meta Quest 3 uses the headset's passthrough camera to locate the water bead.
- The app sends position commands over Bluetooth Low Energy (BLE) to an Arduino UNO R4 WiFi.
- The Arduino drives the arm servos: base (D5) and shoulder (D3).
- Only the Quest can move the arm, so if the headset disconnects the arm stops.

## How it connects to the EOG module

The EOG module controls the gripper (grasp, release, fine adjustment). The Quest app positions the
arm over the bead. On challenge day, the EOG amplifier and gripper servo can share the R4 board
(`BE5700_R4_BLE_EOG.ino`), which also reports EOG events (`EVT GRASP`, `EVT RELEASE`) to the Quest.

## Files

TODO: add the Unity project and the R4 arm firmware here.
