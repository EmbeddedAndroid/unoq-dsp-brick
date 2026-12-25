// Shows pictures from Python on the LED matrix: one byte per LED, 0 to 7.
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <vector>

Arduino_LED_Matrix matrix;

void draw(std::vector<uint8_t> leds) {
  if (leds.size() == 8 * 13) {
    matrix.draw(leds.data());
  }
}

void setup() {
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();
  Bridge.begin();
  Bridge.provide("draw", draw);
}

void loop() {
  delay(1000);
}
