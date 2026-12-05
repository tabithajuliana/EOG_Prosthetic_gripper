// gripper_jog.ino: find the gripper's limits and holding angles. No EOG needed.
//
// Wiring: servo signal -> D9, servo power from the servo supply (or the Arduino 5V for a
// micro servo, for this test only), servo ground joined to Arduino GND.
//
// Serial Monitor: 115200 baud, line ending "Newline". Type a command and press Enter:
//   90        go to angle 90 (0-180, using MIN_US..MAX_US below)
//   u1500     go to a raw pulse width in microseconds (300-2700), to find the servo's true ends
//   +  or  -  step 2 degrees (or 20 us after a "u" command)
//   ?         print where the servo is now
// The servo always moves slowly (no snapping). Keep a hand on the servo power switch:
// if the servo BUZZES or strains, it is at a stop; back off at once.
//
// When done, copy MIN_US, MAX_US, OPEN_ANGLE and the three hold angles into eog_stream.ino.

#include <Servo.h>

const uint8_t SERVO_PIN = 9;
int MIN_US = 400;      // pulse for angle 0 = fully closed (measured Dec 2)
int MAX_US = 1500;     // pulse for angle 180 = fully open (measured Dec 2)

Servo grip;
int nowUs = 1500;      // where the servo is
int targetUs = 1500;   // where it is going
bool usMode = false;   // last command was a raw "u" pulse
unsigned long nextStep = 0;

int angleToUs(int a) { return map(a, 0, 180, MIN_US, MAX_US); }
int usToAngle(int us) { return map(us, MIN_US, MAX_US, 0, 180); }

void report(const char *what) {
  Serial.print(what);
  Serial.print(" angle ");
  Serial.print(usToAngle(nowUs));
  Serial.print("  (");
  Serial.print(nowUs);
  Serial.println(" us)");
}

void setup() {
  Serial.begin(115200);
  grip.attach(SERVO_PIN, 300, 2700);   // allow the full test range; limits are set in software
  grip.writeMicroseconds(nowUs);
  Serial.println("gripper_jog ready. Type an angle (0-180), u<microseconds>, + / -, or ?");
  report("now at");
}

void loop() {
  // slow motion: 10 us (about 1 degree) every 15 ms
  if (nowUs != targetUs && (long)(millis() - nextStep) >= 0) {
    int step = min(10, abs(targetUs - nowUs));
    nowUs += (targetUs > nowUs) ? step : -step;
    grip.writeMicroseconds(nowUs);
    nextStep = millis() + 15;
    if (nowUs == targetUs) report("at");
  }

  if (Serial.available() > 0) {
    String s = Serial.readStringUntil('\n');
    s.trim();
    if (s.length() == 0) return;
    if (s == "?") { report("now at"); return; }
    if (s == "+") targetUs += usMode ? 20 : (MAX_US - MIN_US) / 90;
    else if (s == "-") targetUs -= usMode ? 20 : (MAX_US - MIN_US) / 90;
    else if (s[0] == 'u' || s[0] == 'U') { usMode = true; targetUs = s.substring(1).toInt(); }
    else { usMode = false; targetUs = angleToUs(constrain(s.toInt(), 0, 180)); }
    targetUs = constrain(targetUs, 300, 2700);
    Serial.print("moving to ");
    Serial.print(targetUs);
    Serial.print(" us (angle ");
    Serial.print(usToAngle(targetUs));
    Serial.println(")");
  }
}
