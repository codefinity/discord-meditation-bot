"""The guide's sounds: a recorded file for each line and the bell, and make_audio.py, which makes them."""

import asyncio
import math
import wave
from array import array
from pathlib import Path

import pytest

from bot.adapters.driven.audio.bell import write_bell
from bot.adapters.driven.audio.library import BELL, AudioLibrary, file_name
from bot.adapters.driven.audio.making import SoftenedSpeech, SynthesisedBell, make_sounds
from bot.adapters.driven.recording.mixdown import decode
from bot.core.domain.script import spoken_lines
from main import DEFAULT_AUDIO_FOLDER

# AudioLibrary: where the bot finds each sound.


def test_a_line_s_file_is_named_after_its_words():
    assert file_name("Breathe in.") == "breathe-in.mp3"
    assert file_name("Make sure you're comfortable and relaxed.") == "make-sure-youre-comfortable-and-relaxed.mp3"
    assert file_name("Heavier or shallower.") == "heavier-or-shallower.mp3"


def test_every_line_of_the_script_has_a_file_of_its_own():
    names = [file_name(line) for line in spoken_lines()]

    assert len(set(names)) == len(names)
    assert BELL not in names


def test_the_audio_folder_that_comes_with_the_code_has_every_sound():
    # Fails when a word of the script changes: run `uv run make_audio.py`.
    assert AudioLibrary(DEFAULT_AUDIO_FOLDER).missing(spoken_lines()) == []


def test_a_sound_is_found_by_its_words(tmp_path):
    (tmp_path / "breathe-in.mp3").write_bytes(b"in")
    (tmp_path / BELL).write_bytes(b"bell")
    library = AudioLibrary(tmp_path)

    assert library.speech("Breathe in.").read_bytes() == b"in"
    assert library.bell().read_bytes() == b"bell"


def test_a_missing_sound_is_an_error_naming_its_file(tmp_path):
    library = AudioLibrary(tmp_path)

    with pytest.raises(FileNotFoundError, match="breathe-out.mp3"):
        library.speech("Breathe out.")
    with pytest.raises(FileNotFoundError, match=BELL):
        library.bell()


def test_lists_the_missing_and_the_unused_sounds(tmp_path):
    (tmp_path / "breathe-in.mp3").write_bytes(b"in")
    (tmp_path / "breathe-in-slowly.mp3").write_bytes(b"old words")
    library = AudioLibrary(tmp_path)

    lines = ["Breathe in.", "Breathe out.", "Breathe in."]
    assert [p.name for p in library.missing(lines)] == [BELL, "breathe-out.mp3"]
    assert [p.name for p in library.unused(lines)] == ["breathe-in-slowly.mp3"]


# make_sounds: making the files, for make_audio.py.


class FakeSynthesizer:
    def __init__(self, voice: str = "calm") -> None:
        self.voice = voice
        self.said: list[str] = []
        self.failing: set[str] = set()

    async def synthesize(self, text: str, path: Path) -> None:
        self.said.append(text)
        if text in self.failing:
            path.write_bytes(b"half a file")
            raise ConnectionError("The speech service is down")
        path.write_bytes(f"{self.voice}: {text}".encode())


async def fake_bell(path: Path) -> None:
    path.write_bytes(b"bell")


def make(folder: Path, lines: list[str], speech: FakeSynthesizer, *, remake: bool = False) -> list[str]:
    return asyncio.run(make_sounds(AudioLibrary(folder), lines, speech=speech, bell=fake_bell, remake=remake))


def test_makes_the_bell_and_each_line_once(tmp_path):
    speech = FakeSynthesizer()

    failures = make(tmp_path / "audio", ["Breathe in.", "Breathe out.", "Breathe in."], speech)

    assert failures == []
    assert speech.said == ["Breathe in.", "Breathe out."]
    assert sorted(p.name for p in (tmp_path / "audio").iterdir()) == [BELL, "breathe-in.mp3", "breathe-out.mp3"]
    assert (tmp_path / "audio" / "breathe-in.mp3").read_bytes() == b"calm: Breathe in."


def test_keeps_the_files_already_there_such_as_your_own_recordings(tmp_path):
    (tmp_path / "breathe-in.mp3").write_bytes(b"my own voice")
    speech = FakeSynthesizer()

    make(tmp_path, ["Breathe in.", "Breathe out."], speech)

    assert speech.said == ["Breathe out."]
    assert (tmp_path / "breathe-in.mp3").read_bytes() == b"my own voice"


def test_remaking_replaces_every_file(tmp_path):
    (tmp_path / "breathe-in.mp3").write_bytes(b"old")
    speech = FakeSynthesizer("warm")

    make(tmp_path, ["Breathe in."], speech, remake=True)

    assert (tmp_path / "breathe-in.mp3").read_bytes() == b"warm: Breathe in."
    assert (tmp_path / BELL).read_bytes() == b"bell"


def test_a_line_that_could_not_be_made_leaves_no_file_and_is_made_next_time(tmp_path):
    speech = FakeSynthesizer()
    speech.failing.add("Breathe in.")

    failures = make(tmp_path, ["Breathe in.", "Breathe out."], speech)

    assert failures == ["'Breathe in.'"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [BELL, "breathe-out.mp3"]
    speech.failing.clear()
    make(tmp_path, ["Breathe in.", "Breathe out."], speech)
    assert speech.said == ["Breathe in.", "Breathe out.", "Breathe in."]


# The bell, and the voice softened with FFmpeg.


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


def test_the_bell_is_saved_as_an_mp3_file(tmp_path):
    ffmpeg = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
    path = tmp_path / BELL

    asyncio.run(SynthesisedBell(ffmpeg=ffmpeg).write(path))

    seconds = len(decode(ffmpeg, path, sample_rate=RATE)) / 2 / RATE
    assert 8.9 < seconds < 9.2
    assert [p.name for p in tmp_path.iterdir()] == [BELL]  # no WAV left


class ToneSynthesizer:
    """Says every line as one second of a bright 8 kHz tone, as a WAV file."""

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
    path = tmp_path / "breathe-in.mp3"

    asyncio.run(SoftenedSpeech(ToneSynthesizer(), ffmpeg=ffmpeg).synthesize("Breathe in.", path))

    softened = decode(ffmpeg, path, sample_rate=RATE)
    assert rms(softened) < 0.5 * rms(array("h", tone(8000, seconds=1.0, peak=0.5)).tobytes())
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # no plain file left


def test_a_line_ffmpeg_cannot_read_is_not_made(tmp_path):
    ffmpeg = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
    speech = SoftenedSpeech(FakeSynthesizer(), ffmpeg=ffmpeg)  # writes text, not audio

    failures = asyncio.run(make_sounds(AudioLibrary(tmp_path), ["Breathe in."], speech=speech, bell=fake_bell))

    assert failures == ["'Breathe in.'"]
    assert [p.name for p in tmp_path.iterdir()] == [BELL]
