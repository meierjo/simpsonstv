# PWM audio wiring and whistle troubleshooting

The Waveshare build routes Pi Zero PWM audio to BCM GPIO 19 (physical header
pin 35). The original build guide connects it directly to the amplifier. For
this build, the filter documented in the troubleshooting session uses a
**1.2 kΩ series resistor** and a **10 nF (0.01 µF) shunt capacitor** at the
Adafruit PAM8302A input.

```text
Pi GPIO 19 (pin 35) ──[1.2 kΩ]── PAM8302A A+
PAM8302A A+ ──────────[10 nF]──── PAM8302A A−
PAM8302A A− ────────── jumper ─── PAM8302A GND
Pi GND ────────────────────────── PAM8302A GND
Pi 5 V ────────────────────────── PAM8302A VIN
PAM8302A OUT+ ──────── speaker ── PAM8302A OUT−
```

- A standard ¼ W resistor is sufficient. A four-band 1.2 kΩ ±5% resistor has
  brown–red–red–gold bands. Measure it with one end isolated if the bands are
  unclear.
- Use one nonpolarized 10 nF capacitor. The orange ceramic disc in the build
  photo is marked `103M` (`103` is 10,000 pF, and `M` is ±20%). A 10 nF
  polyester film (Mylar) capacitor is also suitable.
- Unplug the Pi before soldering. Place the capacitor directly across
  **A+ and A−**. The separate **A− to GND jumper** makes A− ground for the
  filter and keeps the wiring to a maximum of two connections per pad.
  Insulate the inline resistor joints.
  - **A+** receives the signal lead after the resistor and one capacitor leg.
  - **A−** receives the other capacitor leg and one end of the jumper.
  - **GND** receives Pi ground and the other end of the jumper.
  - **VIN** receives Pi 5 V.
- The amp uses a bridge-tied speaker output. Keep both speaker leads isolated
  from ground.

This is a first-order low-pass filter. The nominal cutoff is
`1 / (2πRC)`, about **13.3 kHz** with 1.2 kΩ and 10 nF before amplifier or
volume-control loading. A 1 kΩ resistor with the same capacitor gives about
**15.9 kHz**. A whistle well below the cutoff will see little direct
attenuation, so further diagnosis may be needed if it persists.

## What the build test showed

The whistle persisted with playback paused. Adding the 10 nF capacitor at
A+ reduced its volume. The amp's onboard trim also affected the noise, but
trim adjustment on its own did not solve it at a usable dialogue level.
Those observations make the input path worth checking, but do not establish
whether the interference originated in PWM audio or coupled in from elsewhere.
The shared transcript records the 1.2 kΩ / 10 nF wiring, but gives no
explicit before-and-after listening result for the completed filter.

## If it still whistles

1. Compare playback and pause, and listen at a usable dialogue level after
   adjusting the amp's onboard trim.
2. With the Pi unplugged, disconnect the GPIO 19 signal from the amp input
   path. Temporarily jumper A+ to amp GND for the test. Power up with the
   amp and speaker connected. A grounded input avoids noise pickup from a
   floating lead.
3. If the whistle disappears, check the GPIO 19 signal path, filter junction,
   and ground routing. If it persists with the input grounded, check the
   amp's 5 V supply and ground connections. A known-good regulated 5 V supply
   is a useful comparison. Unplug again before removing the test jumper and
   reconnecting GPIO 19.

References: [Build troubleshooting thread](https://chatgpt.com/share/6b270a7c-b3b4-83ea-99c4-a002ed3f2b72),
[Withrow's Waveshare build guide](https://withrow.io/simpsons-tv-build-guide-waveshare),
[Adafruit Pi Zero PWM audio guide](https://learn.adafruit.com/adding-basic-audio-ouput-to-raspberry-pi-zero),
and [Adafruit PAM8302 pinout](https://learn.adafruit.com/adafruit-pam8302-mono-2-5w-class-d-audio-amplifier/pinouts).
