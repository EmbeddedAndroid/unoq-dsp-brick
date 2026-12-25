// Shows pictures from Python on the LED matrix: one byte per LED, 0 to 7.
// Until the first one comes, one lamp breathes: the microcontroller waits for the DSP.
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <vector>

const int LEDS = 8 * 13;
const int MIDDLE = 4 * 13 + 6;

Arduino_LED_Matrix matrix;
unsigned long lastPicture = 0;

void draw(std::vector<uint8_t> leds) {
  if (leds.size() == LEDS) {
    matrix.draw(leds.data());
    lastPicture = millis();
  }
}

void setup() {
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();
  Bridge.begin();
  Bridge.provide_safe("draw", draw);  // draw() runs between two loops, never in the middle of one
}

void loop() {
  if (millis() - lastPicture > 3000) {
    uint8_t leds[LEDS] = {0};
    int breath = millis() / 200 % 14;
    leds[MIDDLE] = breath < 7 ? breath : 14 - breath;
    matrix.draw(leds);
    delay(50);
  }
  delay(5);
}
