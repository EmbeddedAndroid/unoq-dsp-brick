# Live LEDs

The **Live LEDs** example draws a moving Mandelbrot set on the LED matrix of your Arduino® UNO™ Q, and lets you rewrite it while it moves.

## Description

The DSP calculates 30 frames per second from the C code in `dsp/pattern.c`. Save a change, and the board compiles it and switches to the new pattern. If your code does not compile, the console shows you the line, and the last working pattern keeps running.

## Bricks Used

- `dsp`: Compiles and runs your C code on the DSP.

## Hardware and Software Requirements

### Hardware

- Arduino UNO Q (x1)

### Software

- Arduino App Lab 0.13 or newer

## How to use the example

1. Open the settings of the **DSP** Brick in this App and set `ONBOARD_SOUND` to `off`. This allows the App to use the DSP.
2. Run the App by clicking the **Run** button in the top right corner of App Lab. The first start takes two to three minutes, because App Lab compiles the sketch. After that, it takes up to a minute.
3. Look at the LED matrix of your board. This App has no web interface.
4. Open `dsp/pattern.c`, change a number and save the file.

**Note:** The DSP normally handles the headphone output of your UNO Q, such as the audio jacks of a UNO Media Carrier. Once the App uses the DSP, that output stops working until you restart the board. Click **Stop** in App Lab to end the App. Only one App can use the DSP at a time.

## How it works

- `dsp/pattern.c` runs on the DSP. It writes one brightness value from 0 to 7 for each LED.
- `python/main.py` passes every frame to the microcontroller.
- `sketch/sketch.ino` shows it with the Arduino LED matrix library.

## What next?

- Zoom in on another part of the Mandelbrot set: change `center_x` and `center_y`. The comment in the code suggests two good spots.
- Replace the Mandelbrot set with a pattern of your own, for example `led[row * COLS + col] = (row + col + ms / 100) % 8;`
- Change a `DSP_PARAM` from Python with `live.set(speed=2)`, where `live` is the return value of `dsp.live()`.
