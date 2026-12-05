"""
eog_blink_record.py: guided recordings for the double-tight-blink (LIFT) detector.

Run all four sessions in a row (about 4 minutes):
    python3 eog_blink_record.py

Or one session at a time:
    python3 eog_blink_record.py --only double_blink
    (choices: double_blink, normal_blink, talking, mixed)

Follow the prompts in the Terminal. Keep your head still and look at the screen
center except when a prompt tells you to glance.

For each session it saves two files in this folder:
    blink_<session>_<time>.csv        every sample (same columns as eog_record.py)
    blink_<session>_<time>_cues.csv   when each prompt was shown

Send all of these files to Claude.
"""
import argparse
import csv
import time

from eog_common import FS, Stream

# Each session: (name, what to do overall, list of (seconds_after_start, prompt))
def plan(name):
    if name == "double_blink":
        cues = [(4 + 5 * i, f"[{i + 1}/10]  DOUBLE TIGHT BLINK  (squeeze hard, release, squeeze hard)")
                for i in range(10)]
        return ("10 double tight blinks. Between prompts, look at the screen center and relax.",
                cues, 4 + 5 * 10 + 2)
    if name == "normal_blink":
        cues = [(3 + 3 * i, f"[{i + 1}/10]  normal blink") for i in range(10)]
        return ("10 ordinary, relaxed blinks.", cues, 3 + 3 * 10 + 2)
    if name == "talking":
        cues = [(2, "READ SOMETHING OUT LOUD now, in your normal voice (keep going until told)"),
                (22, "STOP talking.  CLENCH your jaw hard"),
                (25, "relax"),
                (27, "CLENCH your jaw hard again"),
                (30, "relax"),
                (32, "pretend to CHEW gum for 5 seconds"),
                (37, "stop, relax")]
        return ("Talking, jaw clenches and chewing. Do NOT do any tight blinks.", cues, 40)
    if name == "mixed":
        cues, t = [], 3
        for i in range(4):
            cues += [(t, f"[round {i + 1}/4]  glance RIGHT, hold 1 s, back"),
                     (t + 4, f"[round {i + 1}/4]  DOUBLE TIGHT BLINK"),
                     (t + 8, f"[round {i + 1}/4]  glance LEFT, hold 1 s, back")]
            t += 12
        return ("The full command sequence, 4 times.", cues, t + 2)
    raise ValueError(name)


def run_session(name):
    intro, cues, total = plan(name)
    print("\n" + "=" * 64)
    print(f"SESSION: {name}")
    print(intro)
    print("=" * 64)
    input("Electrodes on, sitting still? Press Enter to start this session...")

    stamp = time.strftime("%Y%m%d_%H%M%S")
    path = f"blink_{name}_{stamp}.csv"
    st = Stream(csv_path=path)
    st.label = name
    shown = []
    try:
        print("Recording. Look at the screen center...")
        t0 = time.time()
        for when, text in cues:
            while time.time() - t0 < when:
                time.sleep(0.01)
            shown.append((st.count / FS, text))
            print(f"\a   >>> {text}")
        while time.time() - t0 < total:
            time.sleep(0.05)
    finally:
        st.close()

    with open(f"blink_{name}_{stamp}_cues.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "prompt"])
        for t, text in shown:
            w.writerow([f"{t:.2f}", text])
    print(f"Saved {path} ({st.count / FS:.0f} s) and its _cues.csv")
    if st.count < 0.8 * total * FS:
        print("WARNING: fewer samples than expected. Check the Arduino connection.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["double_blink", "normal_blink", "talking", "mixed"])
    args = ap.parse_args()
    sessions = [args.only] if args.only else ["double_blink", "normal_blink", "talking", "mixed"]
    print(__doc__)
    for s in sessions:
        run_session(s)
    print("\nAll done. Send every blink_*.csv file in this folder to Claude.")


if __name__ == "__main__":
    main()
