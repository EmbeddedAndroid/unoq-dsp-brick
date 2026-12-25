# Steady Beat

The **Steady Beat** example is a race that nobody wins by being fast: Linux and the DSP both try to do something exactly once per millisecond.

## Description

The page shows the largest timing error of the last 100 beats for each of them. Linux shares its four CPU cores with everything that runs on the board, so a beat can come late. The DSP has only this one job.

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
4. Click **Stress Linux** and watch both lines. Which one stays flat?

**Note:** The DSP normally handles the headphone output of your UNO Q, such as the audio jacks of a UNO Media Carrier. Once the App uses the DSP, that output stops working until you restart the board. Click **Stop** in App Lab to end the App. Only one App can use the DSP at a time.

## How it works

- `dsp/beat.c` runs 1,000 times per second on the DSP and measures its own timing.
- `python/main.py` does the same on Linux in a separate process, and serves the web interface.

The Linux side is a plain Python loop with normal priority. A dedicated program with real-time priority comes closer, but it still shares the CPU cores.

## What next?

Move something that needs exact timing into `frame()`: generate a waveform, or advance an animation by one step.
