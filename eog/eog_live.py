"""
eog_live.py: live EOG gripper control.

Run:  python eog_live.py            (sends commands to the Arduino)
      python eog_live.py --no-send  (only shows and prints, sends nothing)
      python eog_live.py --sens 0.6 (more sensitive: thresholds x 0.6, smaller glances count)

Needs eog_calibration.json from eog_calibrate.py.

Keys: type them in the PLOT WINDOW or in this TERMINAL (no Enter needed in the terminal):
  1 / 2 / 3  choose the bead size (small / medium / large) BEFORE grasping
  g / b / r  backup keyboard control: grasp / double blink / release (same rules as the eyes)
  k          LOCK / UNLOCK. While locked, the gripper holds where it is: every eye command
             and every other key is ignored and nothing is sent to the Arduino.

Commands (one channel, horizontal eye movement):
  small glance RIGHT, hold ~1 s, back  -> GRASP   (only when the gripper is open)
  small glance LEFT,  hold ~1 s, back  -> RELEASE (only when the gripper is closed)
  DOUBLE TIGHT BLINK, gripper OPEN     -> close the gripper 10 deg (stops at 0)
  DOUBLE TIGHT BLINK, gripper CLOSED   -> open the gripper 10 deg  (stops at OPEN_ANGLE)

The window shows the raw signal (top) and the eye-velocity signal with the
detection threshold (bottom). Every command is printed and saved to
live_events_<time>.csv; all samples go to live_raw_<time>.csv.
Close the window or press Ctrl+C to stop.
"""
import argparse
import atexit
import csv
import queue
import sys
import threading
import time

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation

from eog_common import (FS, BuzzMeter, DoubleBlink, Detector, PulseDoubleBlink, Stream,
                        classify, load_cal)

REFRACTORY_S = 0.8      # ignore new commands for this long after one fires
# Double blink nudges the gripper 10 degrees. The step size and the limits live in eog_stream.ino.
KEYS = set("gbrk123")


def terminal_keys(out_q):
    """Read single key presses from the terminal (no Enter needed) and queue them."""
    try:
        import termios, tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)                       # one key at a time; Ctrl+C still works
        atexit.register(termios.tcsetattr, fd, termios.TCSADRAIN, old)
        read = lambda: sys.stdin.read(1)
    except Exception:                           # Windows or no real terminal: type key + Enter
        read = lambda: (sys.stdin.readline().strip() or " ")[0]
    while True:
        try:
            k = read()
        except Exception:
            return
        if not k:
            return
        if k.lower() in KEYS:
            out_q.put({"key": k.lower()})


CMD_CHAR = {"GRASP": "G", "RELEASE": "R", "CANCEL": "O",
            "CLOSE_10": "C", "OPEN_10": "W"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-send", action="store_true", help="do not send commands")
    ap.add_argument("--sens", type=float, default=1.0,
                    help="multiply the detection thresholds by this (0.5 to 1; smaller = more sensitive)")
    args = ap.parse_args()

    cal = load_cal()
    if args.sens != 1.0:
        cal["vel_thresh"] *= args.sens
        cal["small_min"] *= args.sens
        print(f"Sensitivity x{args.sens}: thresholds lowered")
    print(f"Calibration from {cal.get('created', '?')}: threshold {cal['vel_thresh']:.2f} V/s, "
          f"glance >= {cal['small_min']:.3f} V (any bigger glance counts too)")

    det = Detector(cal["vel_thresh"])
    blink = DoubleBlink.from_cal(cal)
    pulse = PulseDoubleBlink(cal.get("blink_pulse_min"))
    buzz = BuzzMeter()
    events = queue.Queue()
    last_db = [-99.0]
    if cal.get("blink_pulse_min"):
        print(f"Double blink: two squeezes bigger than {cal['blink_pulse_min']:.2f} V (or muscle buzz)")

    def double_blink(b):
        if b["t"] - last_db[0] > PulseDoubleBlink.REFRACTORY_S:   # either detector, once
            last_db[0] = b["t"]
            events.put({"lift": True, **b})

    def on_sample(t, v):
        vel, glances = det.step(v)
        for g in glances:
            if pulse.is_squeeze(g):          # a hard squeeze, never a glance command
                b = pulse.step(g)
                if b:
                    double_blink(b)
            else:
                events.put(g)
        b = blink.step(vel, buzz.step(v))
        if b:
            double_blink(b)
        return vel

    stamp = time.strftime("%Y%m%d_%H%M%S")
    st = Stream(csv_path=f"live_raw_{stamp}.csv", on_sample=on_sample)
    ev_file = open(f"live_events_{stamp}.csv", "w", newline="")
    ev_csv = csv.writer(ev_file)
    ev_csv.writerow(["t_s", "direction", "size_V", "hold_s", "command", "action"])

    state = {"gripper": "OPEN", "last_cmd_t": -10.0, "size": "2", "text": "Gripper: OPEN",
             "locked": False}
    SIZES = {"1": "small", "2": "medium", "3": "large"}
    if not args.no_send:
        st.send(state["size"])

    def label():
        lock = "   |   LOCKED (press k)" if state["locked"] else ""
        return f"Bead: {SIZES[state['size']]}   |   Gripper: {state['gripper']}{lock}"

    def send(cmd, t):
        state["last_cmd_t"] = t
        if not args.no_send:
            st.send(CMD_CHAR[cmd])
        state["text"] = f"{cmd}  ->  {label()}"

    def on_key(e):
        do_key((e.key or "").lower())

    def do_key(k):
        now = st.count / FS
        if k == "k":
            state["locked"] = not state["locked"]
            word = "LOCKED" if state["locked"] else "UNLOCKED"
            state["text"] = f"{word}  ->  {label()}"
            title.set_color("red" if state["locked"] else "black")
            print(f"[key] {word}" + ("  (gripper holds, all commands ignored)" if state["locked"] else ""))
            ev_csv.writerow([f"{now:.2f}", "KEY", "", "", "k", word.lower()])
            ev_file.flush()
            return
        if state["locked"]:
            if k in SIZES or k in ("g", "b", "r"):
                print(f"[key] {k} ignored: LOCKED (press k to unlock)")
            return
        if k in SIZES:
            if state["gripper"] != "OPEN":
                print(f"[key] size {SIZES[k]} ignored: open the gripper first")
                return
            state["size"] = k
            if not args.no_send:
                st.send(k)
            state["text"] = f"size set  ->  {label()}"
            print(f"[key] bead size = {SIZES[k]}")
        elif k == "g" and state["gripper"] == "OPEN":
            state["gripper"] = "CLOSED"; send("GRASP", now); print("[key] GRASP")
        elif k == "b":
            cmd = nudge_cmd(); send(cmd, now); print(f"[key] double blink -> {cmd}")
        elif k == "r" and state["gripper"] == "CLOSED":
            state["gripper"] = "OPEN"; send("RELEASE", now); print("[key] RELEASE")
        else:
            return
        ev_csv.writerow([f"{now:.2f}", "KEY", "", "", k, "keyboard"])
        ev_file.flush()

    def nudge_cmd():
        # OPEN gripper: close 10 deg.  CLOSED gripper: open 10 deg (loosen a tight grip).
        return "CLOSE_10" if state["gripper"] == "OPEN" else "OPEN_10"

    def handle(g):
        if "key" in g:                       # key typed in the terminal
            do_key(g["key"])
            return
        if state["locked"]:                  # safety lock: detect and log, but never send
            what = "DOUBLE_BLINK" if g.get("lift") else ("RIGHT" if g["sign"] == cal["right_sign"] else "LEFT")
            print(f"t={g['t']:7.2f}s  {what}  [ignored: LOCKED]")
            ev_csv.writerow([f"{g['t']:.2f}", what, "", "", "", "ignored (locked)"])
            ev_file.flush()
            return
        if g.get("lift"):                    # the double-blink detector's event
            cmd = nudge_cmd()
            send(cmd, g["t"])
            action = "sent " + CMD_CHAR[cmd]
            print(f"t={g['t']:7.2f}s  DOUBLE BLINK (squeezes at {g['first']:.2f}s, {g['second']:.2f}s)  -> {cmd}  [{action}]")
            ev_csv.writerow([f"{g['t']:.2f}", "DOUBLE_BLINK", "", "", cmd, action])
            ev_file.flush()
            return
        cmd = classify(g, cal)
        direction = "RIGHT" if g["sign"] == cal["right_sign"] else "LEFT"
        action = "ignored"
        if cmd and g["t"] - state["last_cmd_t"] >= REFRACTORY_S:
            if cmd == "GRASP" and state["gripper"] == "OPEN":
                state["gripper"], action = "CLOSED", "sent G"
            elif cmd == "RELEASE" and state["gripper"] == "CLOSED":
                state["gripper"], action = "OPEN", "sent R"
            else:
                action = f"ignored (gripper already {state['gripper']})"
            if action.startswith("sent"):
                send(cmd, g["t"])
        print(f"t={g['t']:7.2f}s  {direction:5s} size={g['size']:.3f} V  "
              f"hold={g['hold']:.2f}s  -> {cmd or '-'}  [{action}]")
        ev_csv.writerow([f"{g['t']:.2f}", direction, f"{g['size']:.4f}",
                         f"{g['hold']:.2f}", cmd or "", action])
        ev_file.flush()

    for name in list(plt.rcParams):          # free g / l / r / 1-3 from matplotlib's own shortcuts
        if name.startswith("keymap."):
            plt.rcParams[name] = [k for k in plt.rcParams[name]
                                  if k.lower() not in ("g", "b", "r", "k", "1", "2", "3")]
    fig, ax = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    fig.canvas.mpl_connect("key_press_event", on_key)
    n = 10 * FS
    t = np.arange(-n, 0) / FS
    l1, = ax[0].plot(t, np.full(n, np.nan), lw=0.8)
    ax[0].set_ylabel("Output (V)")
    ax[0].set_ylim(1.0, 4.0)
    l2, = ax[1].plot(t, np.full(n, np.nan), lw=0.8)
    for s in (1, -1):
        ax[1].axhline(s * cal["vel_thresh"], color="r", ls="--", lw=0.7)
    ax[1].set_ylabel("Eye velocity (V/s)")
    ax[1].set_xlabel("Last 10 seconds")
    state["text"] = label()
    title = fig.suptitle(state["text"], fontsize=16)
    fig.text(0.5, 0.005,
             "Keys (here or in the terminal):  g grasp   |   r release   |   b double blink (close/open 10\u00b0)"
             "   |   1 / 2 / 3 bead size   |   k lock / unlock",
             ha="center", va="bottom", fontsize=9, color="0.35")
    fig.subplots_adjust(bottom=0.12)

    def update(_):
        while not events.empty():
            handle(events.get())
        v, vel = st.snapshot()
        if len(v):
            yv = np.full(n, np.nan); yv[-len(v):] = v
            yd = np.full(n, np.nan); yd[-len(vel):] = vel
            l1.set_ydata(yv)
            l2.set_ydata(yd)
            lim = max(3 * cal["vel_thresh"], np.nanmax(np.abs(yd)) * 1.1)
            ax[1].set_ylim(-lim, lim)
        title.set_text(state["text"])
        return l1, l2, title

    threading.Thread(target=terminal_keys, args=(events,), daemon=True).start()
    print("Keys work in this terminal too: g grasp, r release, b double blink, 1/2/3 size, k lock")
    anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        st.close()
        ev_file.close()
        print("Stopped. Data saved.")


if __name__ == "__main__":
    main()
