# 0210: Donna and Gordon get a face on the call screen

Date: 2026-12-12. Written by Claude Code, not Fox. The owner asked that Donna and Gordon show a centre animation while they talk, as Alfred has his orb and Fox his radar.

## Chosen

- **Donna draws her cat's eye** (`phDrawDonna` in `phone/core.js`), the almond of her home page. Iris fibres follow the spectrum (`phBands`, 12 log-spaced bands from 80 Hz to 8 kHz, mirrored left and right). The slit pupil widens with loudness and with onsets. The lid blinks briefly on a pause, from `phBlink`: her voice was speaking and goes quiet, never a timer. A white ring is the owner's own voice (the mic level), as on Alfred's orb.
- **Gordon draws his sight** (`phDrawGordon`) inside a faint shield. Twelve ring segments, one band each, light with his speech. A scan sweep turns only while the call state is "thinking". The crosshair opens with loudness and settles to the centre on a pause. The same white ring for the owner.
- Both use the one canvas and the one `phListen` loop: `PHV.bands` is a smoothed spectrum (zeros when he is not speaking) and `PHV.blink` the lid. The canvas is shown on their call screen and stays hidden on their own pages (`donna.css`); `phPaint` draws nothing there.
- Under reduced motion the frame is still: no blink, no sweep.

## Why

The owner called them in their own voices (decision 0206) and the call screen was empty for them. Each motion reads a real number from the call's audio, so the animation says something true about the voice.

## Second choice

- **Reuse Alfred's orb in their colours.** Cheap, but it would look like Alfred. Each has a figure of their own on their home page, so the call draws the same figure moving.

## Not done

- The thinking sweep is the only motion not driven by the audio: it follows the call state, as the Fox radar's sweep follows the job board.
- Not tried on a phone yet: the sizes (0.40 and 0.26 of the core box) were chosen by arithmetic, not by eye.
