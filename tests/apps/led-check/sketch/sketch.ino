// The sketch of Live LEDs plus a counter, to prove from Linux what the matrix was given.
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <vector>

Arduino_LED_Matrix matrix;
static std::vector<uint8_t> last(8 * 13);
static volatile int count, gap_max;
static unsigned long before;

void draw(std::vector<uint8_t> leds) {
  if (leds.size() == 8 * 13) {
    unsigned long now = micros();
    matrix.draw(leds.data());
    if (count++ && (int)(now - before) > gap_max) gap_max = now - before;
    before = now;
    last = leds;
  }
}

int drawn() { return count; }
int gap() { int g = gap_max; gap_max = 0; return g; }
std::vector<uint8_t> shown() { return last; }

void setup() {
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();
  Bridge.begin();
  Bridge.provide("draw", draw);
  Bridge.provide("drawn", drawn);
  Bridge.provide("gap", gap);
  Bridge.provide("shown", shown);
}

void loop() {
  delay(1000);
}
