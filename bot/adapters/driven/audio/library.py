"""The guide's sounds: a recording of each line of the script, and the bell, as files in a folder.

The bot does not use text to speech: the files are made in advance and kept
with the code (make_audio.py makes them). Each line's file is named after its
words, such as breathe-in.mp3 for "Breathe in.", so that it can be found, and
replaced with another recording of the same words. When a word of the script
changes, so does the file name, and the bot reports the new line as missing
rather than playing the old words.
"""

import re
from collections.abc import Iterable
from pathlib import Path

BELL = "bell.mp3"


def file_name(text: str) -> str:
    """The name of the line's file, made from its words: "Make sure you're relaxed." is make-sure-youre-relaxed.mp3."""
    words = re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("\u2019", ""))
    return "-".join(words) + ".mp3"


class AudioLibrary:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def speech(self, text: str) -> Path:
        """The recording of the line. Raise FileNotFoundError if it is missing."""
        return _existing(self.speech_file(text))

    def bell(self) -> Path:
        """The recording of the bell. Raise FileNotFoundError if it is missing."""
        return _existing(self.bell_file())

    def speech_file(self, text: str) -> Path:
        """Where the recording of the line belongs, whether it is there or not."""
        return self.folder / file_name(text)

    def bell_file(self) -> Path:
        """Where the recording of the bell belongs, whether it is there or not."""
        return self.folder / BELL

    def missing(self, lines: Iterable[str]) -> list[Path]:
        """The files of the bell and of the lines that are not in the folder."""
        return [path for path in self._wanted(lines) if not path.is_file()]

    def unused(self, lines: Iterable[str]) -> list[Path]:
        """The sound files in the folder that are not the bell's or a line's, such as a line whose words changed."""
        wanted = set(self._wanted(lines))
        return sorted(path for path in self.folder.glob("*.mp3") if path not in wanted)

    def _wanted(self, lines: Iterable[str]) -> list[Path]:
        return [self.bell_file(), *dict.fromkeys(self.speech_file(line) for line in lines)]


def _existing(path: Path) -> Path:
    if not path.is_file():
        raise FileNotFoundError(f"The sound {path} is missing")
    return path
