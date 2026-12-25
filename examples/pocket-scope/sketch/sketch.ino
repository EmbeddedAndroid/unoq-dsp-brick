// Reads pin A0 as fast as asked, sends the samples to Python and shows the picture that comes back.
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <vector>

const int SAMPLES = 200;
const int TEST_PIN = 9; // puts out a square wave: connect it to A0 to try the scope

// Set this to true to try the scope without a wire. Only do this with nothing connected to A0.
const bool SELF_TEST = false;

Arduino_LED_Matrix matrix;
uint8_t samples[SAMPLES];
volatile uint32_t interval_us = 100; // a reading can take longer, up to 170 us: then as fast as it goes

void draw(std::vector<uint8_t> leds) {
  if (leds.size() == 8 * 13) {
    matrix.draw(leds.data());
  }
}

void set_interval(int us) {
  interval_us = constrain(us, 100, 10000);
}

uint8_t read_pin(int n) {
  if (SELF_TEST) {
    // Charge the open pin or empty it, 20 samples each. The reading holds for a moment.
    pinMode(A0, OUTPUT);
    digitalWrite(A0, n / 20 % 2);
  }
  return analogRead(A0) >> 2;
}

void setup() {
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();
  analogReadResolution(10);
  analogWrite(TEST_PIN, 128);
  Bridge.begin();
  Bridge.provide("draw", draw);
  Bridge.provide("set_interval", set_interval);
}

void loop() {
  uint32_t interval = interval_us;
  uint32_t start = micros();

  for (int i = 0; i < SAMPLES; i++) {
    while (micros() - start < i * interval) {
    }
    samples[i] = read_pin(i);
  }
  uint32_t took = micros() - start;

  Bridge.notify("samples", took, std::vector<uint8_t>(samples, samples + SAMPLES));
  delay(20);
}
