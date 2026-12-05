"""
eog_test.py: self-scoring tests for the report. No friend needed.

Accuracy test (about 2 minutes):
    python3 eog_test.py
  Terminal shows RIGHT or LEFT in random order (20 prompts, 10 each).
  For each prompt: glance that way, hold about 1 second, come back to center.
  At the end it prints a results table and saves test_accuracy_<time>.csv.

Accuracy test including LIFT (double tight blink), about 2 minutes:
    python3 eog_test.py --lift
  Prompts are RIGHT, LEFT or BLINK (= double tight blink) in random order.

False-trigger test (2 minutes):
    python3 eog_test.py --idle 120
  Do NOT make commands. Read, talk, blink, look around the screen normally.
  It counts every glance that would have fired a command.

Keep your eyes on the screen center between prompts.
"""
import argparse
import csv
import random
import time

from eog_common import FS, BuzzMeter, DoubleBlink, Detector, Stream, classify, load_cal

WINDOW_S = 3.5     # time allowed to do each glance or double blink
GAP_S = 1.0        # pause after each window
LATE_S = 0.4       # extra wait so a glance finishing at the end of the window still counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20, help="number of prompts (accuracy test)")
    ap.add_argument("--idle", type=float, default=0, help="seconds of false-trigger test")
    ap.add_argument("--lift", action="store_true", help="also prompt double tight blinks (LIFT)")
    args = ap.parse_args()

    cal = load_cal()
    det = Detector(cal["vel_thresh"])
    blink = DoubleBlink.from_cal(cal)
    buzz = BuzzMeter()
    hits = []                              # (t, direction, command, size, hold)

    def on_sample(t, v):
        vel, glances = det.step(v)
        b = blink.step(vel, buzz.step(v))
        if b:
            hits.append((b["t"], "BLINK", "LIFT", 0.0, 0.0))
        for g in glances:
            cmd = classify(g, cal)
            if cmd:
                d = "RIGHT" if g["sign"] == cal["right_sign"] else "LEFT"
                hits.append((g["t"], d, cmd, g["size"], g["hold"]))
        return vel

    stamp = time.strftime("%Y%m%d_%H%M%S")
    kind = "idle" if args.idle else "accuracy"
    st = Stream(csv_path=f"test_{kind}_raw_{stamp}.csv", on_sample=on_sample)
    now = lambda: st.count / FS

    try:
        print("Settling... look at the screen center.")
        time.sleep(4)
        hits.clear()

        if args.idle:
            print(f"\nFALSE-TRIGGER TEST: {args.idle:.0f} s. Behave normally, make NO commands.")
            t0 = now()
            time.sleep(args.idle)
            n = len(hits)
            per_min = n / (args.idle / 60)
            print(f"\nCommands fired by accident: {n} in {args.idle:.0f} s "
                  f"= {per_min:.2f} per minute")
            for h in hits:
                print(f"  t={h[0] - t0:6.1f}s  {h[1]:5s} size={h[3]:.3f} V hold={h[4]:.2f}s")
            with open(f"test_idle_{stamp}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["duration_s", "false_commands", "per_minute"])
                w.writerow([args.idle, n, f"{per_min:.2f}"])
            return

        if args.lift:
            k = args.n // 3
            prompts = ["RIGHT"] * k + ["LEFT"] * k + ["BLINK"] * (args.n - 2 * k)
        else:
            prompts = ["RIGHT"] * (args.n // 2) + ["LEFT"] * (args.n - args.n // 2)
        random.shuffle(prompts)
        rows = []
        for i, want in enumerate(prompts, 1):
            how = "double tight blink" if want == "BLINK" else "glance, hold 1 s, back"
            print(f"\n[{i:2d}/{len(prompts)}]   >>> {want} <<<   ({how}) \a")
            t0 = now()
            time.sleep(WINDOW_S + LATE_S)
            got = [h for h in hits if t0 < h[0] <= t0 + WINDOW_S + LATE_S]
            if not got:
                result, d, lat = "MISSED", "-", ""
            else:
                d = got[0][1]
                lat = f"{got[0][0] - t0:.2f}"
                result = "OK" if d == want else "WRONG"
                if len(got) > 1:
                    result += f" (+{len(got) - 1} extra)"
            print(f"         detected: {d:5s} -> {result}")
            rows.append([i, want, d, result, lat])
            time.sleep(GAP_S - LATE_S)

        ok = sum(r[3].startswith("OK") for r in rows)
        wrong = sum(r[3].startswith("WRONG") for r in rows)
        missed = sum(r[3] == "MISSED" for r in rows)
        extra = sum(int(r[3].split("+")[1].split()[0]) for r in rows if "+" in r[3])
        lats = [float(r[4]) for r in rows if r[4]]
        print("\n========== RESULTS ==========")
        for side in ("RIGHT", "LEFT", "BLINK"):
            s = [r for r in rows if r[1] == side]
            if not s:
                continue
            print(f"{side:5s}: {sum(r[3].startswith('OK') for r in s)}/{len(s)} correct")
        print(f"Total: {ok}/{len(rows)} correct ({100 * ok / len(rows):.0f}%), "
              f"{wrong} wrong direction, {missed} missed, {extra} extra")
        if lats:
            print(f"Time from prompt to command: median {sorted(lats)[len(lats) // 2]:.2f} s")
        with open(f"test_accuracy_{stamp}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["trial", "asked", "detected", "result", "seconds_to_command"])
            w.writerows(rows)
        print(f"Saved test_accuracy_{stamp}.csv")
    finally:
        st.close()


if __name__ == "__main__":
    main()
