"""
eog_calibrate.py: guided calibration, about 2 minutes.

Run:  python eog_calibrate.py
      python eog_calibrate.py --redo   (re-analyze the last calibration_raw.csv, no new recording)
Follow the prompts in the terminal. Keep your head still and only move your eyes.

It records:
  1. 8 s of rest (looking straight ahead)    -> noise level
  2. 5 glances RIGHT and back                -> which direction is "right", smallest command size
  3. 5 glances LEFT and back
  4. 3 FAR glances RIGHT and back            -> so far glances never look like a double blink
  5. 3 FAR glances LEFT and back
  6. 5 double tight blinks

Then it saves eog_calibration.json (used by eog_live.py), the raw data
(calibration_raw.csv) and a picture of the recording (calibration_plot.png).

"Glance" = your normal command glance (about 20 cm to the side of the screen).
"Far"    = as far to the side as is comfortable. Any glance size works as a command:
           right = GRASP, left = RELEASE. There is no CANCEL.
Each glance: look, hold about 1 second, come back to the center.
"""
import csv
import json
import sys
import time

import numpy as np

from eog_common import PulseDoubleBlink, CAL_FILE, FS, BuzzDoubleBlink, BuzzMeter, DoubleBlink, Detector, Stream, robust_std

REST_S = 8
NOISE_MULT = 4.0    # detection threshold = this x rest noise (was 6; 4 catches weaker glances)
GAP_S = 3.5         # seconds between prompts
HOLD_S = 1.0
TRIALS = [("small_right", 5), ("small_left", 5), ("big_right", 3), ("big_left", 3), ("double_blink", 5)]
BLINK_GAP_S = 5.0   # seconds between double-blink prompts
WORDS = {"double_blink": "DOUBLE TIGHT BLINK (squeeze hard, release, squeeze hard)",
         "small_right": "glance RIGHT",
         "small_left": "glance LEFT",
         "big_right": "FAR glance RIGHT (as far as comfortable)",
         "big_left": "FAR glance LEFT (as far as comfortable)"}


def analyze(volts, rest, trials):
    """
    volts:  1-D array of the whole recording (volts at the amplifier output)
    rest:   (t0, t1) seconds of the rest period
    trials: list of (label, t_prompt) for every glance prompt
    Returns (cal_dict, report_lines, glances, vel).
    """
    report = []
    volts = np.array(volts, dtype=float)
    volts[:int(0.25 * FS)] = np.median(volts[int(0.25 * FS):int(2 * FS)])   # hide start-up glitches
    # 1. noise level from the rest period
    det = Detector(None)
    vel = np.array([det.step(v)[0] for v in volts])
    i0, i1 = int((rest[0] + 2) * FS), int(rest[1] * FS)   # skip 2 s of settling
    noise = robust_std(vel[i0:i1])
    vel_thresh = max(NOISE_MULT * noise, 0.3)
    report.append(f"Rest noise (velocity): {noise:.3f} V/s -> threshold {vel_thresh:.2f} V/s")

    # 2. detect glances over the whole recording
    det = Detector(vel_thresh, skip_long_looks=False)
    glances = []
    for v in volts:
        _, evs = det.step(v)
        glances += evs

    # 3. match each prompt with the biggest glance in its window
    found = {k: [] for k, _ in TRIALS}
    for label, tp in trials:
        win = [g for g in glances if tp < g["t"] < tp + GAP_S + 0.5
               and g["hold"] >= Detector.MIN_HOLD]
        if win:
            found[label].append(max(win, key=lambda g: g["size"]))
    for k, n in TRIALS:
        if k == "double_blink":
            continue
        sizes = [round(float(g["size"]), 3) for g in found[k]]
        report.append(f"{k:12s}: detected {len(found[k])}/{n}, sizes (V) {sizes}")

    if len(found["small_right"]) < 3 or len(found["small_left"]) < 3:
        report.append("PROBLEM: too few small glances detected. Check the electrodes "
                      "and make the glances a bit bigger, then run calibration again.")
        return None, report, glances, vel

    signs_r = [g["sign"] for g in found["small_right"]]
    signs_l = [g["sign"] for g in found["small_left"]]
    right_sign = int(np.sign(np.sum(signs_r))) or 1
    if np.sum(signs_l) * right_sign > 0:
        report.append("WARNING: right and left glances gave the SAME direction. "
                      "Check that the red and white electrodes are on opposite sides.")
    report.append(f"Right glances go {'UP' if right_sign > 0 else 'DOWN'} on the plot.")

    small = [g["size"] for k in ("small_right", "small_left") for g in found[k]]
    m_small = float(np.median(small))
    small_min = 0.6 * m_small   # rejects casual eye movements smaller than this
    big_min = None              # no CANCEL: any glance at least small_min is GRASP / RELEASE
    report.append(f"Glance ~{m_small:.3f} V -> any glance above {small_min:.3f} V held 0.3 s "
                  "is a command (right = GRASP, left = RELEASE)")

    cal = {"vel_thresh": float(vel_thresh), "right_sign": right_sign,
           "small_min": float(small_min), "big_min": big_min,
           "small_median": m_small, "created": time.strftime("%Y-%m-%d %H:%M")}
    cal.update(calibrate_blink(vel, noise, trials, report, volts))
    cal.update(calibrate_burst(trials, report, volts))
    cal.update(calibrate_pulse(trials, report, glances, found))
    return cal, report, glances, vel


def calibrate_pulse(trials, report, glances, found):
    """Squeeze-size double blink: works when a hard squeeze moves the signal far more than a glance."""
    wins = [(tp, tp + BLINK_GAP_S - 0.3) for label, tp in trials if label == "double_blink"]
    if not wins:
        return {}
    g_max = max(g["size"] for k, v in found.items() if k != "double_blink" for g in v)
    sq = []
    for a, z in wins:
        s = sorted((g["size"] for g in glances if a <= g["t"] <= z), reverse=True)[:2]
        sq += s
    if len(sq) < 4:
        report.append("Squeeze-size double blink: squeezes too small to see. Off (use the b key).")
        return {"blink_pulse_min": None}
    m_sq = float(np.median(sq))
    if m_sq < 1.5 * g_max:
        report.append(f"Squeeze-size double blink: squeezes ({m_sq:.2f} V) not clearly bigger than "
                      f"glances ({g_max:.2f} V). Off. Squeeze harder or use the b key.")
        return {"blink_pulse_min": None}
    thr = float(max(np.sqrt(g_max * m_sq), 1.25 * g_max))
    det = PulseDoubleBlink(thr)
    hits = [b["t"] for g in sorted(glances, key=lambda g: g["t"]) for b in [det.step(g)] if b]
    inside = sum(any(a <= h <= z + 1.5 for a, z in wins) for h in hits)
    report.append(f"Squeeze-size double blink: glances up to {g_max:.2f} V, squeezes ~{m_sq:.2f} V "
                  f"-> squeeze above {thr:.2f} V; detected {inside}/{len(wins)}, {len(hits) - inside} false")
    report.append("TIP: in eog_live, glance normally (not extra far) so a glance never looks like a squeeze.")
    return {"blink_pulse_min": thr}


def calibrate_blink(vel, noise, trials, report, volts):
    """Learn the double-blink direction, squeeze size and muscle buzz from the double_blink prompts."""
    wins = [(tp, tp + BLINK_GAP_S - 0.3) for label, tp in trials if label == "double_blink"]
    if not wins:
        return {}
    thresh = float(max(1.0, 4 * noise))
    bm = BuzzMeter()
    buzz = np.array([bm.step(x) for x in volts])

    def run(sign, min_area, buzz_min):
        b = DoubleBlink(sign, min_area=min_area, thresh=thresh, buzz_min=buzz_min)
        hits = []
        for x, z in zip(vel, buzz):
            e = b.step(x, z)
            if e:
                hits.append(e["second"])
        return b, hits

    cands = []
    for sign in (1, -1):
        b, _ = run(sign, 0.0, None)
        tops, firsts = [], []
        for a, z in wins:
            inwin = [(ar, st) for ar, st, en, bz in b.squeeze_log if a <= st <= z]
            big = sorted(inwin, reverse=True)[:2]
            if len(big) == 2:
                tops += [ar for ar, st in big]
                firsts.append(min(st for ar, st in big) - a)
        score = float(np.median(tops)) if tops else 0.0
        first = float(np.median(firsts)) if firsts else 99.0
        cands.append((sign, score, len(tops) // 2, first))
    # the squeeze direction is the larger pulse; if both are similar, the one that comes first
    p, q = cands
    if min(p[1], q[1]) > 0.8 * max(p[1], q[1]):
        best = p if p[3] <= q[3] else q
    else:
        best = p if p[1] > q[1] else q
    sign, med, n_pairs, _ = best
    if n_pairs < 3 or med <= 0:
        report.append("PROBLEM: double tight blinks not clear (fewer than 3 of 5). "
                      "LIFT keeps its default settings. Squeeze harder, then calibrate again.")
        return {}
    min_area = float(max(0.1, 0.25 * med))   # sensitive; LIFT is only accepted right after a GRASP

    # muscle buzz: glances are quiet, squeezes buzz
    rest_buzz = float(np.median(buzz[int(2 * FS):int(min(len(buzz), 8 * FS))]))
    blink_peaks = [float(buzz[int(a * FS):int(z * FS)].max()) for a, z in wins]
    glance_wins = [(tp, tp + GAP_S) for label, tp in trials if label != "double_blink"]
    glance_peaks = [float(buzz[int(a * FS):int(z * FS)].max()) for a, z in glance_wins]
    buzz_min = float(max(4 * rest_buzz, 0.4 * np.median(blink_peaks)))
    if glance_peaks and buzz_min <= 1.2 * max(glance_peaks):
        buzz_min = None             # buzz does not separate them on this setup: do not use it
        report.append("Note: squeeze muscle buzz not clearly above glances; using size only.")

    _, hits = run(sign, min_area, buzz_min)
    inside = sum(any(a <= h <= z + 1.0 for a, z in wins) for h in hits)
    outside = len(hits) - inside
    btxt = f", buzz >= {buzz_min:.4f}" if buzz_min else ""
    report.append(f"Double tight blink: squeeze size ~{med:.2f} V -> minimum {min_area:.2f} V{btxt}; "
                  f"detected {inside}/{len(wins)}, {outside} false during glances")
    if inside < len(wins) - 1 or outside > 0:
        report.append("WARNING: double blink not fully reliable yet. Squeeze harder and keep "
                      "glances smooth, then calibrate again.")
    return {"blink_sign": sign, "blink_min_area": min_area, "blink_thresh": thresh,
            "blink_buzz": buzz_min}


def calibrate_burst(trials, report, volts):
    """Buzz-burst double-blink detector (the one eog_live.py uses): set its threshold."""
    wins = [(tp, tp + BLINK_GAP_S - 0.3) for label, tp in trials if label == "double_blink"]
    if not wins:
        return {}
    bm = BuzzMeter()
    buzz = np.array([bm.step(x) for x in volts])
    rest = float(np.median(buzz[int(2 * FS):int(min(len(buzz), 8 * FS))]))
    gl = [float(buzz[int(a * FS):int((a + GAP_S) * FS)].max())
          for label, a in trials if label != "double_blink"]
    thr = float(max(4 * rest, 2.5 * max(gl) if gl else 0.0, 0.004))
    b = BuzzDoubleBlink(thr)
    hits = []
    for z in buzz:
        e = b.step(0.0, z)
        if e:
            hits.append(e["t"])
    inside = sum(any(a <= h <= z + 1.5 for a, z in wins) for h in hits)
    outside = len(hits) - inside
    report.append(f"LIFT (double blink, muscle buzz): threshold {thr:.4f}; "
                  f"detected {inside}/{len(wins)}, {outside} false")
    if inside < len(wins) - 1:
        report.append("WARNING: some double blinks were missed. Make both squeezes firm "
                      "and about 1 s apart, then calibrate again.")
    return {"blink_burst": thr}


def save_plot(volts, vel, cal, trials, glances, path="calibration_plot.png"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = np.arange(len(volts)) / FS
    fig, ax = plt.subplots(2, 1, figsize=(14, 6), sharex=True)
    ax[0].plot(t, volts, lw=0.8)
    ax[0].set_ylabel("Amplifier output (V)")
    for label, tp in trials:
        ax[0].axvline(tp, color="gray", lw=0.5)
        ax[0].text(tp, ax[0].get_ylim()[1], label.replace("_", " "), fontsize=7,
                   rotation=90, va="top")
    ax[1].plot(t, vel, lw=0.8)
    if cal:
        for s in (1, -1):
            ax[1].axhline(s * cal["vel_thresh"], color="r", lw=0.6, ls="--")
    for g in glances:
        ax[1].plot(g["t"], 0, "v" if g["sign"] < 0 else "^", color="k")
    ax[1].set_ylabel("Eye velocity (V/s)")
    ax[1].set_xlabel("Time (s)")
    fig.tight_layout()
    fig.savefig(path, dpi=130)


def redo(path="calibration_raw.csv"):
    """Rebuild rest and prompt times from the labels in a saved recording."""
    volts, labels = [], []
    with open(path) as f:
        for r in csv.DictReader(f):
            volts.append(float(r["volts_out"]))
            labels.append(r["label"])
    first = {}
    for i in range(1, len(labels)):
        if labels[i] != labels[i - 1]:
            first.setdefault(labels[i], i / FS)
    rest = (first.get("rest", 0.0), first["small_right"] - 2.0 - 1.0)   # rest ended 2 s before the first prompt
    trials = []
    for label, n in TRIALS:
        gap = BLINK_GAP_S if label == "double_blink" else GAP_S
        trials += [(label, first[label] + i * gap) for i in range(n)]
    return np.array(volts), rest, trials


def main():
    if "--redo" in sys.argv:
        volts, rest, trials = redo()
        finish(volts, rest, trials)
        return
    print(__doc__)
    input("Electrodes on, sitting still, looking at the screen center? Press Enter to start...")
    st = Stream(csv_path="calibration_raw.csv")
    st.keep_all = True
    t_now = lambda: st.count / FS
    trials = []
    try:
        print("\n>>> REST: look straight ahead and relax. Try not to blink much.")
        st.label = "rest"
        r0 = t_now()
        time.sleep(REST_S)
        rest = (r0, t_now())
        for label, n in TRIALS:
            print(f"\n=== Next: {n} x {WORDS[label]} ===")
            time.sleep(2)
            for i in range(n):
                st.label = label
                how = "" if label == "double_blink" else ", hold, come back"
                print(f"  [{i + 1}/{n}]  NOW: {WORDS[label]}{how} \a")
                trials.append((label, t_now()))
                time.sleep(BLINK_GAP_S if label == "double_blink" else GAP_S)
        st.label = "end"
        time.sleep(1)
    finally:
        st.close()

    finish(np.array(st.all), rest, trials)


def finish(volts, rest, trials):
    cal, report, glances, vel = analyze(volts, rest, trials)
    print("\n".join(["", "---- Calibration results ----"] + report))
    save_plot(volts, vel, cal, trials, glances)
    print("Saved calibration_plot.png and calibration_raw.csv")
    if cal:
        with open(CAL_FILE, "w") as f:
            json.dump(cal, f, indent=2)
        print(f"Saved {CAL_FILE}. Next: python eog_live.py")
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
