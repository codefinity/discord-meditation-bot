"""Mixes a recorded meditation into one audio file, with FFmpeg."""

import subprocess
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

from bot.adapters.driven.recording.narrator import SAMPLE_WIDTH, Clip

SAMPLE_RATE = 24_000  # Hz: the rate edge-tts's voices and the bell are made at
SILENCE_PIECE = SAMPLE_RATE * 10  # samples of silence handed to FFmpeg at once
BITRATE = "48k"  # as edge-tts's own files: plenty for one voice


def track(clips: Iterable[Clip], *, start: datetime, length: timedelta, sample_rate: int) -> Iterator[bytes]:
    """The recording as 16-bit mono samples, in pieces: each clip at its time, silence between, for `length`.

    It runs on past `length` only if the last clip does.
    """
    position = 0  # samples so far
    for clip in clips:
        begins = round((clip.at - start).total_seconds() * sample_rate)
        yield from _silence(begins - position)
        # Clips follow one another, but rounding can start one a sample early.
        overlap = max(position - begins, 0)
        yield clip.samples[overlap * SAMPLE_WIDTH :]
        position = max(position, begins + len(clip.samples) // SAMPLE_WIDTH)
    yield from _silence(round(length.total_seconds() * sample_rate) - position)


def _silence(samples: int) -> Iterator[bytes]:
    while samples > 0:
        piece = min(samples, SILENCE_PIECE)
        yield bytes(piece * SAMPLE_WIDTH)
        samples -= piece


def decode(ffmpeg: str, path: Path, *, sample_rate: int) -> bytes:
    """Read an audio file into 16-bit mono samples at `sample_rate`."""
    result = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(sample_rate), "-"],
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg could not read {path}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def encode_mp3(ffmpeg: str, pieces: Iterable[bytes], path: Path, *, sample_rate: int, title: str) -> None:
    """Write 16-bit mono samples, given in pieces, to an MP3 file.

    The file is written under another name first, so a half-written file is
    never left under its own name.
    """
    partial = path.with_name(path.name + ".part")
    command = [
        ffmpeg, "-v", "error",
        "-f", "s16le", "-ac", "1", "-ar", str(sample_rate), "-i", "-",
        "-c:a", "libmp3lame", "-b:a", BITRATE, "-metadata", f"title={title}",
        "-f", "mp3", "-y", str(partial),
    ]  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unbuffered, so that closing the input after FFmpeg has failed raises nothing.
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as ffmpeg_process:
        assert ffmpeg_process.stdin is not None and ffmpeg_process.stderr is not None
        try:
            for piece in pieces:
                ffmpeg_process.stdin.write(piece)
            ffmpeg_process.stdin.close()
        except BrokenPipeError:
            pass  # FFmpeg stopped early; its message says why.
        except BaseException:
            ffmpeg_process.kill()
            raise
        errors = ffmpeg_process.stderr.read()
    if ffmpeg_process.returncode != 0:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg could not write {path}: {errors.decode(errors='replace').strip()}")
    partial.replace(path)
