"""The meditation bell, made from sine waves, so the project needs no recording of one.

The sound is that of a struck singing bowl: a low hum with a few higher,
inharmonic partials that die away faster, each made of two slightly different
tones whose beating makes the sound shimmer.
"""

import array
import math
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 24_000  # Hz, ample for partials up to about 3.5 kHz. FFmpeg resamples it for Discord.
LENGTH = 9.0  # seconds
FUNDAMENTAL = 264.0  # Hz

# (frequency, as a multiple of FUNDAMENTAL; loudness; seconds to fade to about a third)
PARTIALS = (
    (1.00, 1.00, 3.0),
    (2.76, 0.45, 1.8),
    (5.40, 0.22, 0.9),
    (8.93, 0.10, 0.45),
    (13.34, 0.05, 0.15),
)
SHIMMER = 0.6  # Hz between the two tones of each partial
ATTACK = 0.004  # seconds for the strike to reach full volume, which avoids a click
FADE_OUT = 0.5  # seconds at the end, so the sound does not stop abruptly
PEAK = 0.55  # of full scale: a little quieter than the voice


def bell_samples(sample_rate: int = SAMPLE_RATE, length: float = LENGTH) -> array.array:
    """The bell as 16-bit mono samples."""
    count = int(sample_rate * length)
    values = [0.0] * count
    for ratio, loudness, decay in PARTIALS:
        frequency = FUNDAMENTAL * ratio
        step_low = 2 * math.pi * frequency / sample_rate
        step_high = 2 * math.pi * (frequency + SHIMMER) / sample_rate
        fade = math.exp(-1 / (decay * sample_rate))
        level = loudness / 2
        for i in range(count):
            values[i] += level * (math.sin(step_low * i) + math.sin(step_high * i))
            level *= fade

    attack = max(1, int(ATTACK * sample_rate))
    fade_out = max(1, int(FADE_OUT * sample_rate))
    for i in range(min(attack, count)):
        values[i] *= i / attack
    for i in range(min(fade_out, count)):
        values[count - 1 - i] *= i / fade_out

    loudest = max((abs(value) for value in values), default=0.0) or 1.0
    scale = PEAK * 32767 / loudest
    return array.array("h", (round(value * scale) for value in values))


def write_bell(path: Path, sample_rate: int = SAMPLE_RATE, length: float = LENGTH) -> None:
    """Write the bell to a WAV file."""
    samples = bell_samples(sample_rate, length)
    if sys.byteorder == "big":
        samples.byteswap()  # WAV files are little-endian.
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(sample_rate)
        file.writeframes(samples.tobytes())
