"""
eog_record.py: record and watch the raw EOG signal (no detection).

Run:  python eog_record.py                 (records until you close the window)
      python eog_record.py --label rest    (adds a label column to the CSV)
      python eog_record.py --seconds 30    (stops by itself after 30 s)

Use this first, to check the signal looks right, and to save data for the report.
Saves record_<label>_<time>.csv with columns:
  t_s, counts (0-1023), volts_out, uV_at_electrodes, label
"""
import argparse
import time

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation

from eog_common import FS, Stream


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="session")
    ap.add_argument("--seconds", type=float, default=0, help="0 = until window closed")
    args = ap.parse_args()

    path = f"record_{args.label}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
    st = Stream(csv_path=path)
    st.label = args.label
    print(f"Recording to {path}. Close the window to stop.")

    n = 10 * FS
    fig, ax = plt.subplots(figsize=(11, 4))
    line, = ax.plot(np.arange(-n, 0) / FS, np.full(n, np.nan), lw=0.8)
    ax.set_ylim(1.0, 4.0)
    ax.set_xlabel("Last 10 seconds")
    ax.set_ylabel("Amplifier output (V)")
    title = ax.set_title("")
    t0 = time.time()

    def update(_):
        v, _vel = st.snapshot()
        if len(v):
            y = np.full(n, np.nan); y[-len(v):] = v
            line.set_ydata(y)
            lo, hi = np.nanmin(y), np.nanmax(y)
            pad = max(0.1, 0.1 * (hi - lo))
            ax.set_ylim(lo - pad, hi + pad)
            title.set_text(f"{args.label}: {st.count / FS:.0f} s recorded, now {v[-1]:.3f} V")
        if args.seconds and time.time() - t0 > args.seconds:
            plt.close(fig)
        return line, title

    anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    try:
        plt.show()
    finally:
        st.close()
        print(f"Saved {st.count} samples ({st.count / FS:.1f} s) to {path}")


if __name__ == "__main__":
    main()
