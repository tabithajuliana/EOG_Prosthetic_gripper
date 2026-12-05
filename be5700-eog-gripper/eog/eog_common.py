"""
eog_common.py: shared pieces for the one-channel EOG gripper control.

Used by eog_record.py, eog_calibrate.py and eog_live.py. You normally only
edit the SETTINGS block below.
"""
import collections
import csv
import json
import threading
import time

import numpy as np
from scipy.signal import bessel, butter, iirnotch, sosfilt, sosfilt_zi, tf2sos

# ---------------- SETTINGS ----------------
PORT = None          # None = find the Arduino automatically. Or e.g. "/dev/cu.usbmodem1101" or "COM5"
BAUD = 115200
FS = 200             # samples per second (must match the Arduino sketch)
TAU = 0.75           # high-pass time constant of YOUR board, in seconds (from the 0.1 Hz test)
GAIN = 1080          # amplifier gain (from the 2 Hz bench test)
CAL_FILE = "eog_calibration.json"
# ------------------------------------------

COUNTS_TO_VOLTS = 5.0 / 1023.0


def find_port():
    """Return the serial port the Arduino is on."""
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    keys = ("usbmodem", "usbserial", "ttyACM", "ttyUSB", "Arduino", "wchusbserial")
    for p in ports:
        text = f"{p.device} {p.description}"
        if any(k.lower() in text.lower() for k in keys):
            return p.device
    if len(ports) == 1:
        return ports[0].device
    names = ", ".join(p.device for p in ports) or "none"
    raise RuntimeError(f"Could not find the Arduino. Ports seen: {names}. "
                       "Set PORT in eog_common.py.")


# ---------------- signal processing ----------------
class Detector:
    """
    Turns the amplifier output (volts) into glance events.

    Steps for every sample:
      1. Notch out 60 Hz mains hum, then low-pass at 10 Hz (Bessel, no overshoot).
      2. Undo the board's high-pass: eye velocity = dy/dt + (y - rest)/TAU.
         A glance becomes one velocity pulse going out and an opposite pulse
         coming back.
      3. Find pulses where |velocity| > vel_thresh, and measure each pulse's
         area (= how far the eye moved, in volts at the output).
      4. Pair an "out" pulse with an opposite "back" pulse within MAX_HOLD
         seconds. The pair is one glance with a direction and a size.
    """
    MAX_HOLD = 2.5      # s, longest hold between going out and coming back
    MIN_HOLD = 0.12     # s, shorter pairs are blinks or twitches
    REST_TC = 4.0       # s, time constant of the slow rest-level tracker
    REBOUND_S = 0.10    # s, an opposite pulse this soon after a pulse is a rebound, not a return
    MAX_RATIO = 2.5     # out and back pulses must be similar in size to count as one glance

    def __init__(self, vel_thresh=None, skip_long_looks=False):
        self.vel_thresh = vel_thresh
        self.skip_long_looks = skip_long_looks   # live use: ignore the eyes coming back after looking away > MAX_HOLD      # V/s; None = not calibrated yet
        # 60 Hz mains notch, then a 10 Hz low-pass with no overshoot
        notch = tf2sos(*iirnotch(60, 20, FS))
        self.sos = np.vstack([notch, bessel(2, 10, fs=FS, output="sos", norm="phase")])
        self.zi = None
        self.prev = None
        self.rest = None
        self.n = 0
        # pulse tracking
        self.in_pulse = False
        self.p_sign = 0
        self.p_area = 0.0
        self.p_start = 0.0
        self.below = 0
        # pairing
        self.pending = None   # (sign, area, start, end)
        self.skip_sign = 0    # sign of a "coming back" pulse to ignore after a long look away
        self.skip_size = 0.0
        self.last_vel = 0.0

    def step(self, volts):
        """Feed one sample. Returns (velocity, list_of_glances)."""
        t = self.n / FS
        self.n += 1
        if self.zi is None:
            self.zi = sosfilt_zi(self.sos) * volts
            self.prev = volts
            self.rest = volts
        y, self.zi = sosfilt(self.sos, [volts], zi=self.zi)
        y = float(y[0])

        a = 1.0 / (self.REST_TC * FS)
        # only let the rest level follow the signal when the eye is still
        if self.vel_thresh is None or abs(self.last_vel) < 0.5 * self.vel_thresh:
            self.rest += a * (y - self.rest)

        vel = (y - self.prev) * FS + (y - self.rest) / TAU
        self.prev = y
        self.last_vel = vel

        events = []
        if self.vel_thresh is None:
            return vel, events

        th = self.vel_thresh
        if not self.in_pulse:
            if abs(vel) > th:
                self.in_pulse = True
                self.p_sign = 1 if vel > 0 else -1
                self.p_area = vel / FS
                self.p_start = t
                self.below = 0
        else:
            self.p_area += vel / FS
            if abs(vel) < 0.5 * th or np.sign(vel) != self.p_sign:
                self.below += 1
            else:
                self.below = 0
            if self.below >= 3:   # pulse over
                self.in_pulse = False
                pulse = (self.p_sign, abs(self.p_area), self.p_start, t)
                ev = self._pair(pulse)
                if ev:
                    events.append(ev)

        # drop an out-pulse that never came back within MAX_HOLD (a long look away),
        # and remember to ignore the matching "coming back" movement later
        if self.pending and t - self.pending[3] > self.MAX_HOLD:
            if self.skip_long_looks:
                self.skip_sign = -self.pending[0]
            self.skip_size = self.pending[1]
            self.pending = None
        return vel, events

    def _pair(self, pulse):
        sign, area, start, end = pulse
        if (self.skip_sign and sign == self.skip_sign and not self.pending
                and max(area, self.skip_size) / max(min(area, self.skip_size), 1e-9) <= self.MAX_RATIO):
            self.skip_sign = 0                  # eyes coming back after a long look away: ignore
            return None
        self.skip_sign = 0
        p = self.pending
        if p and sign == -p[0]:
            if start - p[3] < self.REBOUND_S and area < p[1]:
                return None                     # small rebound right after the out pulse: skip it
            if start - p[3] < self.MIN_HOLD and area > p[1]:
                self.pending = pulse            # a twitch right before a bigger glance: start over
                return None
            ratio = max(area, p[1]) / max(min(area, p[1]), 1e-9)
            if ratio <= self.MAX_RATIO:
                self.pending = None
                return {"t": end, "sign": p[0], "size": 0.5 * (p[1] + area),
                        "hold": start - p[3], "out_size": p[1], "back_size": area}
        if p and area < p[1] / self.MAX_RATIO:
            return None                         # small blip (e.g. a blink) during a hold: ignore
        self.pending = pulse
        return None


class BuzzMeter:
    """
    Muscle "buzz" level (25-55 Hz) of the raw signal, updated every sample.
    A hard eyelid squeeze fires the muscles around the eye, so it buzzes; a glance does not.
    """
    TC = 0.08           # s, smoothing of the buzz level

    def __init__(self):
        notch = tf2sos(*iirnotch(60, 20, FS))
        self.sos = np.vstack([notch, butter(4, [25, 55], "bandpass", fs=FS, output="sos")])
        self.zi = None
        self.p = 0.0

    def step(self, volts):
        if self.zi is None:
            self.zi = sosfilt_zi(self.sos) * volts
        y, self.zi = sosfilt(self.sos, [volts], zi=self.zi)
        a = 1.0 / (self.TC * FS)
        self.p += a * (float(y[0]) ** 2 - self.p)
        return float(np.sqrt(max(self.p, 0.0)))


class DoubleBlink:
    """
    Detects a DOUBLE TIGHT BLINK (squeeze hard, release, squeeze hard) for the LIFT command.

    Feed it the eye-velocity value that Detector.step() returns, one sample at a time.
    A hard squeeze shows on the horizontal channel as a strong pulse of one sign
    (BLINK_SIGN), lasting about 0.15-0.9 s. Two such squeezes that start 0.4-1.8 s
    apart = one double blink. Normal blinks, talking and jaw clenches are far weaker.
    Tuned on Tabitha's recordings of Dec 1: 10/10 double blinks found, 0 false in
    normal blinks, talking, jaw clenches and chewing.
    """
    BLINK_SIGN = 1      # direction of a squeeze pulse (positive on Tabitha's setup)
    THRESH = 1.0        # V/s, velocity that starts a squeeze pulse
    MIN_AREA = 0.4      # V, minimum size of one squeeze
    MIN_DUR, MAX_DUR = 0.06, 0.9    # s, length of one squeeze pulse
    MERGE_S = 0.25      # s, pieces of one squeeze closer than this are joined
    GAP_MIN, GAP_MAX = 0.4, 1.8     # s, between the starts of the two squeezes
    REFRACTORY_S = 2.0  # s, no second LIFT this soon

    def __init__(self, sign=None, min_area=None, thresh=None, buzz_min=None):
        self.buzz_min = buzz_min  # minimum muscle buzz during a squeeze (None = not checked)
        self.buzz_hist = collections.deque(maxlen=int(2 * FS))
        if sign is not None:
            self.BLINK_SIGN = sign
        if min_area is not None:
            self.MIN_AREA = min_area
        if thresh is not None:
            self.THRESH = thresh
        self.squeeze_log = []     # every finished pulse: (area, start, end), for calibration
        self.n = 0
        self.in_pulse = False
        self.area = 0.0
        self.t0 = 0.0
        self.below = 0
        self.done = None          # finished pulse waiting to see if it continues: (area, start, end)
        self.squeezes = []        # start times of recent squeezes
        self.last_lift = -99.0

    def step(self, vel, buzz=None):
        """Feed velocity (and optionally the BuzzMeter value).
        Returns a dict {"t", "first", "second"} when a double blink completes, else None."""
        t = self.n / FS
        self.n += 1
        self.buzz_hist.append(0.0 if buzz is None else buzz)
        x = vel * self.BLINK_SIGN
        if not self.in_pulse and x > self.THRESH:
            self.in_pulse, self.below = True, 0
            if self.done and t - self.done[2] < self.MERGE_S:      # same squeeze, continue it
                self.area, self.t0, self.done = self.done[0], self.done[1], None
            else:
                self.area, self.t0 = 0.0, t
        if self.in_pulse:
            self.area += x / FS
            self.below = self.below + 1 if x < 0.5 * self.THRESH else 0
            if self.below >= 3:
                self.in_pulse = False
                self.done = (self.area, self.t0, t)
        if self.done and not self.in_pulse and t - self.done[2] >= self.MERGE_S:
            return self._squeeze(*self.done)
        return None

    @classmethod
    def from_cal(cls, cal):
        """Build from eog_calibration.json values (falls back to the defaults)."""
        if cal.get("blink_burst"):
            return BuzzDoubleBlink(cal["blink_burst"])
        return cls(cal.get("blink_sign"), cal.get("blink_min_area"), cal.get("blink_thresh"),
                   cal.get("blink_buzz"))

    def _buzz_during(self, start, end):
        """Highest buzz from just before the pulse to now."""
        now = (self.n - 1) / FS
        k0 = max(0, len(self.buzz_hist) - int((now - start + 0.2) * FS))
        vals = list(self.buzz_hist)[k0:]
        return max(vals) if vals else 0.0

    def _squeeze(self, area, start, end):
        self.done = None
        bz = self._buzz_during(start, end)
        self.squeeze_log.append((area, start, end, bz))
        if area < self.MIN_AREA or not (self.MIN_DUR <= end - start <= self.MAX_DUR):
            return None
        if self.buzz_min is not None and bz < self.buzz_min:
            return None
        self.squeezes = [q for q in self.squeezes if start - q <= self.GAP_MAX]
        if (self.squeezes and start - self.squeezes[-1] >= self.GAP_MIN
                and start - self.last_lift > self.REFRACTORY_S):
            first = self.squeezes[-1]
            self.squeezes, self.last_lift = [], start
            return {"t": start + (end - start), "first": first, "second": start}
        self.squeezes.append(start)
        return None


class PulseDoubleBlink:
    """
    DOUBLE TIGHT BLINK from the signal SIZE: a hard squeeze moves the signal much more than
    any glance (about 1 V vs 0.3-0.6 V on Dec 3). Two such big pulses 0.35-1.8 s apart =
    double blink. Big pulses are never used as glances (see is_squeeze), so a squeeze can
    never cause GRASP or RELEASE. min_size comes from calibration ("blink_pulse_min").
    """
    GAP_MIN, GAP_MAX = 0.35, 1.8
    REFRACTORY_S = 2.0

    def __init__(self, min_size):
        self.min_size = min_size
        self.prev = None
        self.last = -99.0

    def is_squeeze(self, g):
        return self.min_size is not None and g["size"] >= self.min_size

    def step(self, g):
        """Feed one detector event. Returns a double-blink dict or None."""
        if not self.is_squeeze(g):
            return None
        t, p = g["t"], self.prev
        self.prev = t
        if p is not None and self.GAP_MIN <= t - p <= self.GAP_MAX and p - self.last > self.REFRACTORY_S:
            self.last, self.prev = t, None
            return {"t": t, "first": p, "second": t}
        return None


class BuzzDoubleBlink:
    """
    DOUBLE TIGHT BLINK detector based on eyelid muscle buzz (used when the calibration
    has "blink_burst"). Each squeeze makes a short burst of buzz; two bursts that start
    0.35-1.8 s apart = LIFT. Glances make almost no buzz, so they never trigger it.
    Tested on Dec 1-2 recordings: 8/8 test blinks, 5/5 calibration blinks, 10/10 Dec 1
    blinks, 0 false from glances; about 1 false in 40 s of talking (hence LIFT is only
    accepted right after a GRASP in eog_live.py).
    """
    MIN_BURST, MAX_BURST = 0.08, 1.2    # s, length of one squeeze burst
    MERGE_S = 0.12                       # s, gaps shorter than this stay in one burst
    GAP_MIN, GAP_MAX = 0.35, 1.8         # s, between the starts of the two bursts
    REFRACTORY_S = 2.0

    def __init__(self, thresh):
        self.thresh = thresh
        self.n = 0
        self.on = False
        self.start = 0.0
        self.last_on = 0.0
        self.prev_start = None           # start of the previous valid burst
        self.last_lift = -99.0

    def step(self, vel, buzz=None):
        t = self.n / FS
        self.n += 1
        if buzz is None:
            return None
        if buzz > self.thresh:
            if not self.on:
                self.on, self.start = True, t
            self.last_on = t
            return None
        if self.on and t - self.last_on >= self.MERGE_S:      # burst finished
            self.on = False
            dur = self.last_on - self.start
            if not (self.MIN_BURST <= dur <= self.MAX_BURST):
                self.prev_start = None
                return None
            p, self.prev_start = self.prev_start, self.start
            if (p is not None and self.GAP_MIN <= self.start - p <= self.GAP_MAX
                    and p - self.last_lift > self.REFRACTORY_S):
                self.last_lift, self.prev_start = self.start, None
                return {"t": t, "first": p, "second": self.start}
        return None


CMD_MIN_HOLD = 0.3     # s, a command glance must be held at least this long


def classify(glance, cal):
    """Turn a glance into GRASP (right) / RELEASE (left), or None to ignore it. Any size counts."""
    if glance["hold"] < CMD_MIN_HOLD:
        return None
    size = glance["size"]
    if size < cal["small_min"]:
        return None
    right = glance["sign"] == cal["right_sign"]
    return "GRASP" if right else "RELEASE"


def load_cal(path=CAL_FILE):
    with open(path) as f:
        return json.load(f)


def robust_std(x):
    x = np.asarray(x, float)
    return 1.4826 * np.median(np.abs(x - np.median(x)))


# ---------------- serial streaming ----------------
class Stream:
    """
    Reads numbers from the Arduino in a background thread.
    Keeps the last `keep_s` seconds for plotting, writes every sample to CSV
    if csv_path is given, and runs an optional per-sample callback.
    """

    def __init__(self, csv_path=None, keep_s=10, on_sample=None, port=None):
        import serial
        self.port = port or PORT or find_port()
        self.ser = serial.Serial(self.port, BAUD, timeout=1)
        time.sleep(2.0)                 # Arduino resets when the port opens
        self.ser.reset_input_buffer()
        self.ser.readline()             # drop the first, possibly cut-off line (e.g. "37" from "537")
        n = int(keep_s * FS)
        self.volts = collections.deque(maxlen=n)
        self.vel = collections.deque(maxlen=n)
        self.count = 0
        self.label = ""
        self.keep_all = False           # set True to keep every sample in self.all
        self.all = []
        self.on_sample = on_sample
        self.lock = threading.Lock()
        self.running = True
        self.csv_file = open(csv_path, "w", newline="") if csv_path else None
        self.csv = csv.writer(self.csv_file) if self.csv_file else None
        if self.csv:
            self.csv.writerow(["t_s", "counts", "volts_out", "uV_at_electrodes", "label"])
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while self.running:
            line = self.ser.readline()
            try:
                c = int(line.strip())
            except ValueError:
                continue
            v = c * COUNTS_TO_VOLTS
            t = self.count / FS
            self.count += 1
            vel = None
            if self.on_sample:
                vel = self.on_sample(t, v)
            with self.lock:
                if self.keep_all:
                    self.all.append(v)
                self.volts.append(v)
                self.vel.append(vel if vel is not None else 0.0)
            if self.csv:
                uv = (v - 2.5) / GAIN * 1e6
                self.csv.writerow([f"{t:.3f}", c, f"{v:.4f}", f"{uv:.1f}", self.label])

    def send(self, cmd):
        self.ser.write(cmd.encode())

    def snapshot(self):
        with self.lock:
            return np.array(self.volts), np.array(self.vel)

    def close(self):
        self.running = False
        time.sleep(0.1)
        self.ser.close()
        if self.csv_file:
            self.csv_file.close()
