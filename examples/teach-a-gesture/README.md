# Teach a Gesture

The **Teach a Gesture** example lets you teach your Arduino® UNO™ Q a shape by drawing it. Draw it two or three times, then see whether the DSP recognizes it.

## Description

There is no training on a computer and no model file. The examples you draw are all the DSP knows.

## Bricks Used

- `dsp`: Compiles and runs your C code on the DSP.
- `web_ui`: Serves the web interface.

## Hardware and Software Requirements

### Hardware

- Arduino UNO Q (x1)

### Software

- Arduino App Lab 0.13 or newer

## How to use the example

1. Open the settings of the **DSP** Brick in this App and set `ONBOARD_SOUND` to `off`. This allows the App to use the DSP.
2. Run the App by clicking the **Run** button in the top right corner of App Lab. The first start takes two to three minutes, because App Lab compiles the sketch. After that, it takes up to a minute.
3. The App opens automatically in your web browser. You can also open it yourself: at [http://localhost:7000](http://localhost:7000) on the board, or at `http://<board-name>.local:7000` on a computer or phone on the same network. The name of your board is in the bottom left corner of App Lab.
4. Draw a shape two or three times and give it a name. Do the same with a second shape.
5. Switch to **Guess** and draw one of them again.

**Note:** The DSP normally handles the headphone output of your UNO Q, such as the audio jacks of a UNO Media Carrier. Once the App uses the DSP, that output stops working until you restart the board. Click **Stop** in App Lab to end the App. Only one App can use the DSP at a time.

## How it works

- `dsp/gesture.c` turns each drawing into 32 points, scales them, and compares them with every example using dynamic time warping. The result tells how different the drawing is from the best example of each name.
- `python/main.py` serves the web interface and assigns names to the results.

The App can learn up to 8 names and keeps the last 40 drawings. It forgets them when you stop it.

## What next?

- Draw a circle in the opposite direction. Why is that a different shape?
- Change `CLOSE_ENOUGH` in `python/main.py`, and make the DSP stricter or more generous.
- Use something other than a drawing. Any list of pairs works, such as two axes of an accelerometer.
