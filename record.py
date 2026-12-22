"""Records the guided meditation to MP3 files, one for each length, as the bot guides it in Discord.

    uv run record.py              # every length, into the recordings folder
    uv run record.py 20 45        # only these lengths

This is a second composition root, beside main.py. It runs the bot's own
RunMeditation use case with adapters that need no Discord: a clock that jumps
instead of waiting, a voice channel that exists only in memory, and a
narrator that notes when each line and bell would be heard. FFmpeg then mixes
them into one file. The voice comes from the same .env settings and audio
folder as the bot's, so a recording sounds like the bot.
"""

import argparse
import asyncio
import logging
import os
import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from bot.adapters.driven.recording.clock import VirtualClock
from bot.adapters.driven.recording.mixdown import SAMPLE_RATE, decode, encode_mp3, track
from bot.adapters.driven.recording.narrator import Clip, Decoder, RecordingNarrator, Sounds
from bot.adapters.driven.recording.voice_platform import (
    CHANNEL_ID,
    GUILD_ID,
    LISTENER_ID,
    OfflineVoicePlatform,
)
from bot.adapters.driven.sqlalchemy.meditation_repository import SqlAlchemyMeditationRepository
from bot.adapters.driven.sqlite.schema import create_schema
from bot.core.domain.meditation import DURATION_CHOICES, MeditationSession, new_session
from bot.core.domain.script import spoken_lines
from bot.core.ports.driving.commands.meditation import StartCountdownRequest
from bot.core.use_cases.commands.run_meditation import RunMeditation
from bot.core.use_cases.commands.start_countdown import StartCountdown
from main import audio_library, load_voice_settings

log = logging.getLogger("record")


async def guide(
    duration_minutes: int, *, sounds: Sounds, decode: Decoder, database: Path, sample_rate: int = SAMPLE_RATE
) -> tuple[MeditationSession, list[Clip]]:
    """Guide one meditation with RunMeditation, as the bot does, in moments.

    Return the session and each sound at the time it is heard. Raise
    RuntimeError if a sound could not be made.
    """
    clock = VirtualClock(datetime.now(UTC))
    narrator = RecordingNarrator(sounds, clock, decode, sample_rate=sample_rate)
    await create_schema(database)
    repository = SqlAlchemyMeditationRepository.open(database)
    try:
        session = new_session(
            session_id=uuid.uuid4().hex,
            guild_id=GUILD_ID,
            channel_id=CHANNEL_ID,
            moderator_id=LISTENER_ID,
            duration_minutes=duration_minutes,
            now=clock.now(),
        )
        await repository.add(session)
        # The listener presses Start at once.
        start = StartCountdown(repository=repository, clock=clock)
        await start.execute(StartCountdownRequest(session_id=session.session_id, actor_id=LISTENER_ID))
        run = RunMeditation(platform=OfflineVoicePlatform(), repository=repository, narrator=narrator, clock=clock)
        await run.execute(session.session_id)
        started = await repository.get(session.session_id)
        assert started is not None
        session = started
    finally:
        await repository.close()
    if narrator.failures:
        raise RuntimeError(f"{len(narrator.failures)} sounds could not be made, such as {narrator.failures[0]!r}")
    return session, narrator.clips


async def record(duration_minutes: int, *, sounds: Sounds, decode: Decoder, ffmpeg: str, folder: Path) -> Path:
    """Record one meditation to an MP3 file in the folder, and return the file."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        session, clips = await guide(
            duration_minutes, sounds=sounds, decode=decode, database=Path(temporary) / "recording.db"
        )
    path = folder / f"meditation-{duration_minutes}-minutes.mp3"
    assert session.starts_at is not None  # guide pressed Start
    pieces = track(clips, start=session.starts_at, length=session.duration, sample_rate=SAMPLE_RATE)
    title = f"Guided breathing meditation, {duration_minutes} minutes"
    await asyncio.to_thread(encode_mp3, ffmpeg, pieces, path, sample_rate=SAMPLE_RATE, title=title)
    return path


def find_ffmpeg() -> str:
    """FFMPEG_PATH, or ffmpeg on the PATH, or else the one the imageio-ffmpeg dev dependency brings."""
    configured = os.getenv("FFMPEG_PATH", "").strip()
    if configured and shutil.which(configured):
        return configured
    if configured:
        log.warning("FFMPEG_PATH (%s) was not found, so the recording uses another FFmpeg.", configured)
    if found := shutil.which("ffmpeg"):
        return found
    try:
        import imageio_ffmpeg
    except ImportError:
        raise SystemExit(
            "FFmpeg was not found. Install it, set FFMPEG_PATH, or run `uv sync` to install "
            "the dev dependencies, which bring it."
        ) from None
    return imageio_ffmpeg.get_ffmpeg_exe()


async def record_all(lengths: list[int], *, folder: Path) -> None:
    ffmpeg = find_ffmpeg()
    library = audio_library(load_voice_settings(), ffmpeg)
    # Make every line first, several at once, rather than one by one as the guide reaches it.
    await library.prepare(spoken_lines())

    decoded: dict[Path, bytes] = {}  # Each sound is read once, for every length.

    async def decode_once(path: Path) -> bytes:
        if path not in decoded:
            decoded[path] = await asyncio.to_thread(decode, ffmpeg, path, sample_rate=SAMPLE_RATE)
        return decoded[path]

    for minutes in lengths:
        log.info("Recording the %d-minute meditation...", minutes)
        try:
            path = await record(minutes, sounds=library, decode=decode_once, ffmpeg=ffmpeg, folder=folder)
        except RuntimeError as error:
            raise SystemExit(f"Could not record the {minutes}-minute meditation: {error}") from None
        log.info("Saved %s (%.1f MB)", path, path.stat().st_size / 1_000_000)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Record the guided meditation to MP3 files, as the bot guides it in Discord."
    )
    parser.add_argument(
        "lengths", nargs="*", type=int, metavar="MINUTES",
        help=f"the lengths to record, from {', '.join(map(str, DURATION_CHOICES))} (default: all of them)",
    )  # fmt: skip
    parser.add_argument(
        "--folder", type=Path, default=Path("recordings"),
        help="where to save the files (default: recordings)",
    )  # fmt: skip
    args = parser.parse_args()
    if wrong := [minutes for minutes in args.lengths if minutes not in DURATION_CHOICES]:
        parser.error(f"a meditation lasts {', '.join(map(str, DURATION_CHOICES))} minutes, not {wrong[0]}")

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    load_dotenv()
    asyncio.run(record_all(sorted(set(args.lengths or DURATION_CHOICES)), folder=args.folder))


if __name__ == "__main__":
    main()
