"""
gripper_keys.py: control the gripper from the keyboard only. No EOG, no plot window.
Use it as the backup if eog_live.py will not run, or to test the gripper on its own.

Needs eog_stream.ino on the Arduino (the same sketch eog_live.py uses).
Run:  python gripper_keys.py
Then press a key in this terminal (no Enter needed):

  g  grasp: close slowly to the bead-size angle
  r  release: open fully
  c  close 10 degrees
  w  open (widen) 10 degrees
  1 / 2 / 3  bead size small / medium / large (choose BEFORE grasping)
  k  lock / unlock (while locked every key except k is ignored)
  q  quit
"""
import sys
import time

import serial

from eog_common import BAUD, PORT, find_port

SEND = {"g": "G", "r": "R", "c": "C", "w": "W", "1": "1", "2": "2", "3": "3"}
NAMES = {"g": "GRASP", "r": "RELEASE", "c": "CLOSE 10", "w": "OPEN 10",
         "1": "size small", "2": "size medium", "3": "size large"}


def getkey():
    try:
        import termios, tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            return sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:                       # Windows: type the key and press Enter
        return (input() or " ")[0]


def main():
    port = PORT or find_port()
    ser = serial.Serial(port, BAUD, timeout=0)
    time.sleep(2.0)                         # Arduino restarts when the port opens
    print(f"Connected to {port}. Gripper is OPEN.")
    print(__doc__.split("Then press")[1].split("\n", 1)[1])
    locked = False
    try:
        while True:
            k = getkey().lower()
            ser.reset_input_buffer()        # throw away the EOG numbers, we do not need them
            if k == "q":
                break
            if k == "k":
                locked = not locked
                print("LOCKED (press k to unlock)" if locked else "UNLOCKED")
                continue
            if k not in SEND:
                continue
            if locked:
                print(f"{k} ignored: LOCKED")
                continue
            ser.write(SEND[k].encode())
            print(NAMES[k])
    except KeyboardInterrupt:
        pass
    finally:
        ser.close()
        print("Stopped.")


if __name__ == "__main__":
    main()
