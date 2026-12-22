"""Makes the guide's sounds with text to speech, for make_audio.py. The bot never uses this.

Each line is spoken by one of Microsoft Edge's online neural voices (edge-tts),
softened with FFmpeg for a meditative voice, and saved as an MP3 file under the
name the bot looks for (AudioLibrary). The bell is synthesised (bell.py) and
saved as an MP3 file beside them. edge-tts is a dev dependency: the bot is
installed without it, so nothing the bot runs may import this module.
"""

import asyncio
import logging
import subprocess
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Protocol

import edge_tts

from bot.adapters.driven.audio.bell import write_bell
from bot.adapters.driven.audio.library import AudioLibrary

log = logging.getLogger(__name__)

# How many sounds are made at once.
MAKE_CONCURRENTLY = 4

VOICE_BITRATE = "64k"
BELL_BITRATE = "96k"  # The bell's long, quiet fade needs a little more than the voice.


class SpeechSynthesizer(Protocol):
    async def synthesize(self, text: str, path: Path) -> None:
        """Write the line, spoken, to an audio file that FFmpeg can read."""
        ...


class EdgeSpeechSynthesizer:
    """Text to speech with Microsoft Edge's online neural voices, through edge-tts."""

    def __init__(self, *, voice: str, rate: str, pitch: str) -> None:
        self._voice = voice
        self._rate = rate  # such as "-15%": slower than normal
        self._pitch = pitch  # such as "-2Hz": a little lower than normal

    async def synthesize(self, text: str, path: Path) -> None:
        speech = edge_tts.Communicate(text, self._voice, rate=self._rate, pitch=self._pitch)
        await speech.save(str(path))


# Softens the guide's voice for meditation (the user asked for a softer,
# meditative voice): turns the brightness and the hiss of "s" sounds down by
# 8 dB above 4 kHz, adds a little warmth around 200 Hz, and evens out the
# louder syllables. The gain after the compressor sets the voice about 3 dB
# softer than edge-tts makes it, about as loud as the bell (-24 LUFS).
# Only filters that the FFmpeg of Ubuntu 20.04 (4.2) has.
SOFT_VOICE = (
    "bass=g=2:f=200,"
    "treble=g=-8:f=4000,"
    "acompressor=threshold=0.063:ratio=2:attack=20:release=250,"  # 0.063: -24 dB
    "volume=3dB"
)


class SoftenedSpeech:
    """Another synthesizer's lines, run through FFmpeg filters and saved as MP3, so every line sounds the same."""

    def __init__(self, synthesizer: SpeechSynthesizer, *, ffmpeg: str, filters: str = SOFT_VOICE) -> None:
        self._synthesizer = synthesizer
        self._ffmpeg = ffmpeg
        self._filters = filters

    async def synthesize(self, text: str, path: Path) -> None:
        plain = path.with_name(path.name + ".plain")
        try:
            await self._synthesizer.synthesize(text, plain)
            await asyncio.to_thread(
                to_mp3, self._ffmpeg, plain, path, filters=self._filters, bitrate=VOICE_BITRATE
            )
        finally:
            plain.unlink(missing_ok=True)


class SynthesisedBell:
    """The bell from bell.py, saved as MP3."""

    def __init__(self, *, ffmpeg: str) -> None:
        self._ffmpeg = ffmpeg

    async def write(self, path: Path) -> None:
        wav = path.with_name(path.name + ".wav")
        try:
            await asyncio.to_thread(write_bell, wav)
            await asyncio.to_thread(to_mp3, self._ffmpeg, wav, path, bitrate=BELL_BITRATE)
        finally:
            wav.unlink(missing_ok=True)


def to_mp3(ffmpeg: str, source: Path, path: Path, *, filters: str | None = None, bitrate: str) -> None:
    """Convert an audio file to MP3 with FFmpeg, through the filters if there are any."""
    command = [ffmpeg, "-v", "error", "-i", str(source)]
    if filters:
        command += ["-af", filters]
    command += ["-c:a", "libmp3lame", "-b:a", bitrate, "-f", "mp3", "-y", str(path)]
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg could not make {path.name}: {result.stderr.decode(errors='replace').strip()}")


async def make_sounds(
    library: AudioLibrary,
    lines: Iterable[str],
    *,
    speech: SpeechSynthesizer,
    bell: Callable[[Path], Awaitable[None]],
    remake: bool = False,
) -> list[str]:
    """Make the bell and every line whose file is not in the library's folder, or all of them if `remake`.

    A file already there is kept unless `remake`, so recordings of someone's
    own voice are not replaced. Return the sounds that could not be made.
    Each file is written under another name first, so a sound that fails
    leaves no half-made file where the bot would find it.
    """
    limit = asyncio.Semaphore(MAKE_CONCURRENTLY)
    failures: list[str] = []

    async def make(what: str, path: Path, work: Callable[[Path], Awaitable[None]]) -> None:
        if path.exists() and not remake:
            return
        async with limit:
            partial = path.with_name(path.name + ".part")
            try:
                await work(partial)
                partial.replace(path)
                log.info("Made %s", path.name)
            except Exception:
                failures.append(what)
                log.warning("Could not make %s", what, exc_info=True)
            finally:
                partial.unlink(missing_ok=True)

    library.folder.mkdir(parents=True, exist_ok=True)
    await asyncio.gather(
        make("the bell", library.bell_file(), bell),
        *(
            make(repr(line), library.speech_file(line), lambda path, line=line: speech.synthesize(line, path))
            for line in dict.fromkeys(lines)
        ),
    )
    return failures
