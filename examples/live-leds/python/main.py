from arduino.app_utils import App, Bridge
from embeddedandroid.dsp import DSP

LEDS = 8 * 13

dsp = DSP()

# frame() in dsp/pattern.c draws 30 pictures a second on the DSP. Save the file and the new one takes over.
dsp.live("dsp/pattern.c", fps=30, size=LEDS, on_frame=lambda picture: Bridge.notify("draw", picture))

App.run()
