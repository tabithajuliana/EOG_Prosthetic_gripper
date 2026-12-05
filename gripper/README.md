# Gripper Design

Iris gripper for picking up soft water beads.

## Design

- Several blades rotate together and close evenly from all sides, like a camera aperture.
- Thicker blades so the edges do not nick the beads.
- One servo drives the iris through a gear.

## Control

The servo is driven by the EOG Arduino (`eog/eog_stream/eog_stream.ino`, signal on D9).
Angle 0 is fully closed and 180 is fully open (servo pulse 400 to 1500 us).
For each bead size the gripper closes slowly to a measured hold angle, so it grips without crushing.

| Bead size | Hold angle |
|---|---|
| Small | TODO |
| Medium | TODO |
| Large | TODO |

## Files

TODO: add the final CAD files (STEP / STL), photos and print settings here.
