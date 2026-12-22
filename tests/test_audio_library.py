"""The guide's audio files: each line made once in the guide's voice, and the bell."""

import asyncio
import math
import wave
from array import array
from pathlib import Path

import pytest

from bot.adapters.driven.audio.bell import write_bell
from bot.adapters.driven.audio.library import AudioLibrary, SoftenedSpeech
from bot.adapters.driven.recording.mixdown import decode


class FakeSynthesizer:
    def __init__(self, voice: str = "calm") -> None:
        self.voice = voice
        self.said: list[str] = []
        self.failing: set[str] = set()

    @property
    def cache_key(self) -> str:
        return self.voice

    async def synthesize(self, text: str, path: Path) -> None:
        self.said.append(text)
        if text in self.failing:
            path.write_bytes(b"half a file")
            raise ConnectionError("The speech service is down")
        path.write_bytes(f"{self.voice}: {text}".encode())


def test_each_line_is_made_once_and_kept(tmp_path):
    synthesizer = FakeSynthesizer()
    library = AudioLibrary(tmp_path / "audio", synthesizer)

    async def scenario():
        first = await library.speech("Breathe in.")
        again = await library.speech("Breathe in.")
        other = await library.speech("Breathe out.")
        return first, again, other

    first, again, other = asyncio.run(scenario())

    assert first == again != other
    assert first.read_bytes() == b"calm: Breathe in."
    assert synthesizer.said == ["Breathe in.", "Breathe out."]
    # A restart finds the files already made.
    restarted = FakeSynthesizer()
    asyncio.run(AudioLibrary(tmp_path / "audio", restarted).speech("Breathe in."))
    assert restarted.said == []


def test_a_new_voice_makes_new_files(tmp_path):
    calm, warm = FakeSynthesizer("calm"), FakeSynthesizer("warm")

    calm_file = asyncio.run(AudioLibrary(tmp_path, calm).speech("Breathe in."))
    warm_file = asyncio.run(AudioLibrary(tmp_path, warm).speech("Breathe in."))

    assert calm_file != warm_file
    assert warm.said == ["Breathe in."]


def test_a_line_that_could_not_be_made_leaves_no_file_and_is_tried_again(tmp_path):
    synthesizer = FakeSynthesizer()
    synthesizer.failing.add("Breathe in.")
    library = AudioLibrary(tmp_path, synthesizer)

    asyncio.run(library.prepare(["Breathe in.", "Breathe out."]))

    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".mp3", ".wav"]  # Breathe out, and the bell
    synthesizer.failing.clear()
    asyncio.run(library.speech("Breathe in."))
    assert synthesizer.said.count("Breathe in.") == 2


def test_the_same_line_asked_for_twice_at_once_is_made_once(tmp_path):
    synthesizer = FakeSynthesizer()
    library = AudioLibrary(tmp_path, synthesizer)

    async def scenario():
        await asyncio.gather(library.speech("Breathe in."), library.speech("Breathe in."))

    asyncio.run(scenario())

    assert synthesizer.said == ["Breathe in."]


def test_the_bell_is_a_wav_file_that_fades_out(tmp_path):
    path = tmp_path / "bell.wav"

    write_bell(path, sample_rate=8000, length=2.0)

    with wave.open(str(path)) as bell:
        assert (bell.getnchannels(), bell.getsampwidth(), bell.getframerate()) == (1, 2, 8000)
        assert bell.getnframes() == 16000
        frames = bell.readframes(bell.getnframes())
    samples = [int.from_bytes(frames[i : i + 2], "little", signed=True) for i in range(0, len(frames), 2)]
    assert samples[0] == 0 and samples[-1] == 0  # no click at either end
    loudest = max(abs(s) for s in samples)
    assert 0.5 * 32767 < loudest <= 0.56 * 32767
    assert max(abs(s) for s in samples[-1600:]) < loudest / 4  # it has faded


# SoftenedSpeech: every line run through FFmpeg filters as it is made.


def test_changing_the_softening_makes_new_files(tmp_path):
    plain = FakeSynthesizer("calm")
    soft = SoftenedSpeech(FakeSynthesizer("calm"), ffmpeg="ffmpeg")
    softer = SoftenedSpeech(FakeSynthesizer("calm"), ffmpeg="ffmpeg", filters="volume=-6dB")

    assert len({plain.cache_key, soft.cache_key, softer.cache_key}) == 3


class ToneSynthesizer:
    """Says every line as one second of a bright 8 kHz tone, as a WAV file."""

    cache_key = "tone"

    async def synthesize(self, text: str, path: Path) -> None:
        with wave.open(str(path), "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(array("h", tone(8000, seconds=1.0, peak=0.5)).tobytes())


RATE = 24_000


def tone(frequency: float, *, seconds: float, peak: float) -> list[int]:
    return [round(peak * 32767 * math.sin(2 * math.pi * frequency * i / RATE)) for i in range(round(seconds * RATE))]


def rms(samples: bytes) -> float:
    values = array("h", samples)
    return math.sqrt(sum(v * v for v in values) / len(values)) / 32767


def test_a_softened_line_is_quieter_in_the_high_frequencies(tmp_path):
    ffmpeg = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
    library = AudioLibrary(tmp_path, SoftenedSpeech(ToneSynthesizer(), ffmpeg=ffmpeg))

    path = asyncio.run(library.speech("Breathe in."))

    softened = decode(ffmpeg, path, sample_rate=RATE)
    assert rms(softened) < 0.5 * rms(array("h", tone(8000, seconds=1.0, peak=0.5)).tobytes())
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # no plain or partial file left


def test_a_line_ffmpeg_cannot_read_fails_and_leaves_no_file(tmp_path):
    ffmpeg = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
    library = AudioLibrary(tmp_path, SoftenedSpeech(FakeSynthesizer(), ffmpeg=ffmpeg))  # writes text, not audio

    with pytest.raises(RuntimeError, match="could not soften"):
        asyncio.run(library.speech("Breathe in."))

    assert list(tmp_path.iterdir()) == []
