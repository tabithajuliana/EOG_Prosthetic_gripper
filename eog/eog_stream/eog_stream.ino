// eog_stream.ino
// BE 5700 EOG gripper control: Arduino side.
//
// What it does:
//   1. Reads the EOG amplifier output on A0, 200 times per second.
//   2. Prints each reading as a number (0 to 1023) on its own line.
//      You can watch it live in Arduino IDE: Tools > Serial Plotter (115200 baud).
//   3. Listens for one-letter commands from the laptop:
//        '1' '2' '3' = choose the bead size (small / medium / large) for the next grasp
//        'G' = grasp   (LED on, servo closes SLOWLY to the chosen size's angle)
//        'R' = release (LED off, servo opens to OPEN_ANGLE)
//        'O' = open / cancel (same as release)
//        'C' = close 10 degrees (double blink while OPEN),   stops at 0
//        'W' = open (widen) 10 degrees (double blink while CLOSED), stops at OPEN_ANGLE
//        'L' = lift signal (LED flashes 3 times; not used by eog_live.py any more)
//
// Wiring:
//   Amplifier OUTPUT (LM324 pin 8, row 16 right) -> A0
//   Circuit 5 V rail -> Arduino 5V,  circuit GND rail -> Arduino GND
//   (Power the circuit from the Arduino OR the AD3, never both at once.)
//   Gripper servo signal -> D9. Servo power from the servo supply (never the Arduino 5V pin),
//   with the supply's ground joined to Arduino GND.
//
// Before use: find the real angles with gripper_jog.ino and type them in below.

#include <Servo.h>

const uint8_t EOG_PIN = A0;
const unsigned long SAMPLE_US = 5000;   // 5000 us = 200 Hz
const uint8_t LED_PIN = 13;             // built-in LED
const uint8_t SERVO_PIN = 9;
const bool USE_SERVO = true;            // gripper servo is wired

// ---- Gripper settings: MEASURE THESE with gripper_jog.ino, then edit ----
const int MIN_US = 400;                 // pulse for angle 0 = fully closed (measured Dec 2)
const int MAX_US = 1500;                // pulse for angle 180 = fully open (measured Dec 2)
const int OPEN_ANGLE = 180;             // fully open, wide enough for the largest bead
const int CLOSE_ANGLE[3] = {0, 60, 80};     // holding angle for {small, medium, large}: RE-MEASURE with gripper_jog
const unsigned long STEP_MS = 15;       // close speed: 1 degree every 15 ms (about 67 deg/s)
const int NUDGE_DEG = 10;               // how far one double blink moves the gripper
// -----------------------------------------------------------------------

Servo grip;
int angleToUs(int a) { return map(a, 0, 180, MIN_US, MAX_US); }
unsigned long nextSample;
int flashesLeft = 0;            // LED flashes still to show for a LIFT
unsigned long nextFlash = 0;
int sizeIndex = 1;              // 0 small, 1 medium, 2 large (medium by default)
int servoNow = OPEN_ANGLE;      // angle the servo is at
int servoTarget = OPEN_ANGLE;   // angle it is moving to
unsigned long nextStep = 0;

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  if (USE_SERVO) {
    grip.attach(SERVO_PIN, 300, 2700);   // wide range; our own MIN_US..MAX_US mapping is used below
    grip.writeMicroseconds(angleToUs(OPEN_ANGLE));
  }
  nextSample = micros();
}

void loop() {
  // Fixed-rate sampling
  if ((long)(micros() - nextSample) >= 0) {
    nextSample += SAMPLE_US;
    int v = analogRead(EOG_PIN);
    Serial.println(v);
  }

  // Move the servo one degree at a time toward its target (slow close, no snapping)
  if (USE_SERVO && servoNow != servoTarget && (long)(millis() - nextStep) >= 0) {
    servoNow += (servoTarget > servoNow) ? 1 : -1;
    grip.writeMicroseconds(angleToUs(servoNow));
    nextStep = millis() + STEP_MS;
  }

  // LIFT feedback: toggle the LED every 120 ms, ending ON (still holding the bead)
  if (flashesLeft > 0 && (long)(millis() - nextFlash) >= 0) {
    digitalWrite(LED_PIN, (flashesLeft % 2 == 0) ? LOW : HIGH);
    flashesLeft--;
    nextFlash += 120;
  }

  // Commands from the laptop
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c >= '1' && c <= '3') {
      sizeIndex = c - '1';
    } else if (c == 'G') {
      digitalWrite(LED_PIN, HIGH);
      servoTarget = min(servoTarget, CLOSE_ANGLE[sizeIndex]);   // close to the size's angle (never opens)
    } else if (c == 'R' || c == 'O') {
      flashesLeft = 0;
      digitalWrite(LED_PIN, LOW);
      servoTarget = OPEN_ANGLE;
      servoNow = OPEN_ANGLE;              // open at full speed to let go quickly
      if (USE_SERVO) grip.writeMicroseconds(angleToUs(OPEN_ANGLE));
    } else if (c == 'C' || c == 'W') {
      int t = servoTarget + (c == 'C' ? -NUDGE_DEG : NUDGE_DEG);
      servoTarget = constrain(t, 0, OPEN_ANGLE);   // never past fully closed or the open limit
    } else if (c == 'L') {
      flashesLeft = 6;                    // 3 off/on flashes, without pausing the sampling
      nextFlash = millis();
    }
  }
}
