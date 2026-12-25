// Shows the pictures of the DSP on the LED matrix, one byte for each LED, 0 to 7.
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <vector>

Arduino_LED_Matrix matrix;

void draw(std::vector<uint8_t> leds) {
  if (leds.size() == 8 * 13) {
    matrix.draw(leds.data());
  }
}

void bye() {
  matrix.clear();
}

void setup() {
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();
  Bridge.begin();
  Bridge.provide_safe("draw", draw);  // runs between two loops, never in the middle of one
  Bridge.provide_safe("bye", bye);
}

void loop() {
  delay(5);
}
