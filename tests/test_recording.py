"""record.py: the meditation recorded to a file, with each sound where the bot would play it."""

import asyncio
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bot.adapters.driven.recording.mixdown import decode, encode_mp3, track
from bot.adapters.driven.recording.narrator import Clip
from bot.core.domain.meditation import DURATION_CHOICES
from bot.core.domain.script import SECTIONS
from record import guide

RATE = 100  # samples a second: enough to check the timing, and quick
WIDTH = 2  # bytes a sample


class FakeSounds:
    """A line's file says how many words it has; the bell's says it is the bell."""

    def __init__(self, failing: str | None = None) -> None:
        self.failing = failing

    async def speech(self, text: str) -> Path:
        if text == self.failing:
            raise ConnectionError("The speech service is down")
        return Path("speech") / str(len(text.split()))

    async def bell(self) -> Path:
        return Path("bell")


async def fake_decode(path: Path) -> bytes:
    # A voice a little slower than normal speech, as in the RunMeditation tests; a 9-second bell.
    seconds = 9.0 if path.name == "bell" else int(path.name) / 2.0 + 0.5
    return b"\x01\x00" * round(seconds * RATE)


def record_clips(minutes: int, tmp_path: Path, sounds: FakeSounds | None = None):
    return asyncio.run(
        guide(
            minutes,
            sounds=sounds or FakeSounds(),
            decode=fake_decode,
            database=tmp_path / "recording.db",
            sample_rate=RATE,
        )
    )


def length(clip: Clip) -> timedelta:
    return timedelta(seconds=len(clip.samples) / WIDTH / RATE)


@pytest.mark.parametrize("minutes", DURATION_CHOICES)
def test_every_sound_is_recorded_once_in_order_without_overlapping(tmp_path, minutes):
    session, clips = record_clips(minutes, tmp_path)

    assert len(clips) == sum(len(section.steps) for section in SECTIONS)
    assert clips[0].at == session.starts_at  # The guide speaks as soon as the meditation begins.
    for before, after in zip(clips, clips[1:]):
        assert before.at + length(before) <= after.at
    assert clips[-1].at + length(clips[-1]) <= session.ends_at


@pytest.mark.parametrize("minutes", DURATION_CHOICES)
def test_each_section_starts_when_it_does_in_discord(tmp_path, minutes):
    session, clips = record_clips(minutes, tmp_path)

    first = 0
    for section in SECTIONS:
        assert clips[first].at == session.starts_at + section.starts_after(session.duration), section.title
        first += len(section.steps)


def test_a_sound_that_cannot_be_made_stops_the_recording(tmp_path):
    with pytest.raises(RuntimeError, match="sounds could not be made"):
        record_clips(20, tmp_path, FakeSounds(failing="Breathe in."))


START = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)


def clip_at(seconds: float, samples: int, value: int) -> Clip:
    return Clip(START + timedelta(seconds=seconds), bytes([value, 0]) * samples, "a sound")


def test_the_track_has_each_clip_at_its_time_and_silence_between():
    clips = [clip_at(0, 50, 1), clip_at(2, 100, 2)]

    audio = b"".join(track(clips, start=START, length=timedelta(seconds=5), sample_rate=RATE))

    expected = bytes([1, 0]) * 50 + bytes(150 * WIDTH) + bytes([2, 0]) * 100 + bytes(200 * WIDTH)
    assert audio == expected


def test_the_track_drops_the_overlap_rounding_leaves():
    # The second clip starts a sample before the first one ends.
    clips = [clip_at(0, 100, 1), clip_at(0.99, 10, 2)]

    audio = b"".join(track(clips, start=START, length=timedelta(seconds=2), sample_rate=RATE))

    assert len(audio) == 200 * WIDTH
    assert audio[: 100 * WIDTH] == bytes([1, 0]) * 100
    assert audio[100 * WIDTH : 109 * WIDTH] == bytes([2, 0]) * 9


def test_the_track_runs_on_if_the_last_clip_does():
    audio = b"".join(track([clip_at(0.5, 100, 1)], start=START, length=timedelta(seconds=1), sample_rate=RATE))

    assert len(audio) == 150 * WIDTH


def test_ffmpeg_writes_an_mp3_as_long_as_the_track(tmp_path):
    ffmpeg = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
    rate = 24_000
    tone = bytes([0, 16]) * (rate // 2)  # half a second of a loud, flat signal
    pieces = track(
        [Clip(START, tone, "a tone")], start=START, length=timedelta(seconds=2), sample_rate=rate
    )
    path = tmp_path / "out.mp3"

    encode_mp3(ffmpeg, pieces, path, sample_rate=rate, title="Test")

    assert not (tmp_path / "out.mp3.part").exists()
    samples = len(decode(ffmpeg, path, sample_rate=rate)) / WIDTH
    assert samples / rate == pytest.approx(2.0, abs=0.1)  # MP3 adds a little padding
    tags = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True).stderr
    assert "title           : Test" in tags
