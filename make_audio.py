"""Makes the guide's sounds: each line of the script, spoken, and the bell, as MP3 files in the audio folder.

    uv run make_audio.py             # make only the sounds missing from the folder
    uv run make_audio.py --remake    # make every sound again, replacing the files there

The bot does not use text to speech: it plays these files, which come with
the code. Run this after changing the words of the script
(bot/core/domain/script.py), to make the lines whose words changed. It
needs the internet (Microsoft Edge's online voices, through edge-tts, a dev
dependency) and FFmpeg.

Without --remake it never replaces a file, so recordings of your own voice in
the folder are kept. Files that no line uses any more are listed, not deleted.
"""

import argparse
import asyncio
import logging
import re
from pathlib import Path

from dotenv import load_dotenv

from bot.adapters.driven.audio.library import AudioLibrary
from bot.adapters.driven.audio.making import EdgeSpeechSynthesizer, SoftenedSpeech, SynthesisedBell, make_sounds
from bot.core.domain.script import spoken_lines
from main import load_audio_folder
from record import find_ffmpeg

log = logging.getLogger("make_audio")

# The guide's voice: a gentle female voice (the user chose Michelle after
# hearing samples), at its normal speed (the user's choice) and a little
# lower than normal, for a softer, meditative voice (the user's choice).
# SoftenedSpeech softens it further.
DEFAULT_VOICE = "en-US-MichelleNeural"
DEFAULT_RATE = "+0%"
DEFAULT_PITCH = "-5Hz"


def parse_rate(raw: str) -> str:
    """Parse a speaking rate such as -15% or +10%, or raise ValueError."""
    rate = raw.strip()
    if not re.fullmatch(r"[+-]\d{1,3}%", rate):
        raise ValueError(f"not a rate: {raw!r}")
    return rate


def parse_pitch(raw: str) -> str:
    """Parse a pitch change such as -2Hz or +5Hz, or raise ValueError."""
    pitch = raw.strip()
    if not re.fullmatch(r"[+-]\d{1,3}Hz", pitch):
        raise ValueError(f"not a pitch: {raw!r}")
    return pitch


async def make_all(args: argparse.Namespace) -> None:
    ffmpeg = find_ffmpeg()
    library = AudioLibrary(args.folder)
    lines = spoken_lines()
    speech = SoftenedSpeech(
        EdgeSpeechSynthesizer(voice=args.voice, rate=args.rate, pitch=args.pitch), ffmpeg=ffmpeg
    )

    log.info("Making the guide's sounds in %s, with the voice %s...", library.folder, args.voice)
    failures = await make_sounds(
        library, lines, speech=speech, bell=SynthesisedBell(ffmpeg=ffmpeg).write, remake=args.remake
    )

    for path in library.unused(lines):
        log.info("No line uses %s any more. Delete it if you don't need it.", path.name)
    if failures:
        raise SystemExit(f"{len(failures)} sounds could not be made, such as {failures[0]}. Run this again to retry.")
    log.info("The bell and all %d lines are in %s.", len(lines), library.folder)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Make the guide's sounds, the bot's recordings of each line and of the bell."
    )
    parser.add_argument(
        "--remake", action="store_true",
        help="make every sound again, replacing the files in the folder (also recordings of your own voice)",
    )  # fmt: skip
    parser.add_argument(
        "--voice", default=DEFAULT_VOICE,
        help=f"the voice; list them with `uv run edge-tts --list-voices` (default: {DEFAULT_VOICE})",
    )  # fmt: skip
    parser.add_argument(
        "--rate", type=parse_rate, default=DEFAULT_RATE,
        help=f"how fast the guide speaks, with a sign, such as -10%% (default: {DEFAULT_RATE.replace('%', '%%')})",
    )  # fmt: skip
    parser.add_argument(
        "--pitch", type=parse_pitch, default=DEFAULT_PITCH,
        help=f"how high the guide speaks, in hertz with a sign, such as -2Hz (default: {DEFAULT_PITCH})",
    )  # fmt: skip
    parser.add_argument(
        "--folder", type=Path, default=load_audio_folder(),
        help="where to save the files (default: AUDIO_FOLDER, or the audio folder that comes with the code)",
    )  # fmt: skip
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(make_all(args))


if __name__ == "__main__":
    main()
