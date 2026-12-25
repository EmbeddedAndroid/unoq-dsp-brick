# Pocket Scope

The **Pocket Scope** example turns your Arduino® UNO™ Q into a small oscilloscope. It shows the voltage at pin A0 on the LED matrix and, with measurements, in your web browser.

## Description

The App takes 6,000 to 10,000 samples per second, depending on the version of the UNO Q board package. That is enough for signals up to about 1 kHz.

**Warning:** never connect more than 3.3 V to A0.

## Bricks Used

- `dsp`: Compiles and runs your C code on the DSP.
- `web_ui`: Serves the web interface.

## Hardware and Software Requirements

### Hardware

- Arduino UNO Q (x1)
- Jumper wire (x1)

### Software

- Arduino App Lab 0.13 or newer

## How to use the example

First, connect pin 9 to A0. The sketch generates a square wave on pin 9, so you do not need a signal source.

1. Open the settings of the **DSP** Brick in this App and set `ONBOARD_SOUND` to `off`. This allows the App to use the DSP.
2. Run the App by clicking the **Run** button in the top right corner of App Lab. The first start takes two to three minutes, because App Lab compiles the sketch. After that, it takes up to a minute.
3. The App opens automatically in your web browser. You can also open it yourself: at [http://localhost:7000](http://localhost:7000) on the board, or at `http://<board-name>.local:7000` on a computer or phone on the same network. The name of your board is in the bottom left corner of App Lab.

**Note:** The DSP normally handles the headphone output of your UNO Q, such as the audio jacks of a UNO Media Carrier. Once the App uses the DSP, that output stops working until you restart the board. Click **Stop** in App Lab to end the App. Only one App can use the DSP at a time.

## How it works

1. The sketch reads A0 200 times and sends the samples to Python.
2. `dsp/scope.c` finds the start of a wave, so that the image does not move. It measures frequency and voltage, and draws the image for the LED matrix.
3. Python sends the image back to the sketch and serves the web interface.

## What next?

- Measure your own signal: connect it to A0 and its ground to GND. Never connect more than 3.3 V to A0.
- Change `waves` in `python/main.py` to show more or fewer waves on the LED matrix.
- No wire at hand? Set `SELF_TEST` to `true` in the sketch, and leave A0 unconnected.
- Draw bars instead of a line in `dsp/scope.c`.
