"""Starts the bot.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses.
"""

import asyncio
import contextlib
import os
import re
import shutil
import signal
from dataclasses import dataclass
from pathlib import Path

import discord
from dotenv import load_dotenv

from bot.adapters.driven.audio.library import AudioLibrary, EdgeSpeechSynthesizer, SoftenedSpeech
from bot.adapters.driven.discord.narrator import DiscordNarrator
from bot.adapters.driven.discord.voice_platform import DiscordVoicePlatform
from bot.adapters.driven.sqlalchemy.meditation_repository import SqlAlchemyMeditationRepository
from bot.adapters.driven.sqlite.meditation_read_store import SqliteMeditationReadStore
from bot.adapters.driven.sqlite.schema import create_schema
from bot.adapters.driven.system.clock import SystemClock
from bot.adapters.driving.discord.client import MeditationClient
from bot.adapters.driving.discord.use_cases import UseCases
from bot.core.domain.script import spoken_lines
from bot.core.ports.driven.meditation_read_store import MeditationReadStore
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.use_cases.commands.end_abandoned_meditation import EndAbandonedMeditation
from bot.core.use_cases.commands.interrupt_meditations import InterruptMeditations
from bot.core.use_cases.commands.run_meditation import RunMeditation
from bot.core.use_cases.commands.start_countdown import StartCountdown
from bot.core.use_cases.commands.start_meditation import StartMeditation
from bot.core.use_cases.commands.stop_meditation import StopMeditation
from bot.core.use_cases.queries.get_meditation_timer import GetMeditationTimer

# The guide's voice, unless .env chooses another: a gentle female voice (the
# user chose Michelle after hearing samples), at its normal speed (the user's
# choice) and a little lower than normal, for a softer, meditative voice (the
# user's choice). SoftenedSpeech softens it further.
DEFAULT_VOICE = "en-US-MichelleNeural"
DEFAULT_VOICE_RATE = "+0%"
DEFAULT_VOICE_PITCH = "-5Hz"


@dataclass(frozen=True)
class VoiceSettings:
    """How the guide sounds, and where its audio files are kept."""

    audio_folder: Path
    voice: str
    rate: str
    pitch: str


@dataclass(frozen=True)
class Settings:
    token: str
    database_path: Path
    voice: VoiceSettings
    ffmpeg: str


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


def load_settings() -> Settings:
    """Read the settings from the environment, after loading them from .env."""
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Add the bot's token to the .env file.")

    voice = load_voice_settings()

    ffmpeg = os.getenv("FFMPEG_PATH", "").strip() or "ffmpeg"
    if shutil.which(ffmpeg) is None:
        raise SystemExit(
            f"FFmpeg was not found ({ffmpeg!r}). Install it, or set FFMPEG_PATH to the ffmpeg program. "
            "See docs/Install.md."
        )

    return Settings(
        token=token,
        database_path=Path(os.getenv("DATABASE_PATH") or "bot.db"),
        voice=voice,
        ffmpeg=ffmpeg,
    )


def load_voice_settings() -> VoiceSettings:
    """Read the guide's voice settings from the environment. Load .env first.

    record.py reads them too, so that recordings sound like the bot.
    """
    try:
        rate = parse_rate(os.getenv("VOICE_RATE") or DEFAULT_VOICE_RATE)
    except ValueError:
        raise SystemExit("VOICE_RATE must be a percentage with a sign, such as -15% or +5%.") from None

    try:
        pitch = parse_pitch(os.getenv("VOICE_PITCH") or DEFAULT_VOICE_PITCH)
    except ValueError:
        raise SystemExit("VOICE_PITCH must be in Hz with a sign, such as -2Hz or +3Hz.") from None

    return VoiceSettings(
        audio_folder=Path(os.getenv("AUDIO_FOLDER") or "audio"),
        voice=(os.getenv("VOICE") or DEFAULT_VOICE).strip(),
        rate=rate,
        pitch=pitch,
    )


def audio_library(voice: VoiceSettings, ffmpeg: str) -> AudioLibrary:
    """The guide's audio files, made in the voice the settings choose, and softened with FFmpeg."""
    speech = EdgeSpeechSynthesizer(voice=voice.voice, rate=voice.rate, pitch=voice.pitch)
    return AudioLibrary(voice.audio_folder, SoftenedSpeech(speech, ffmpeg=ffmpeg))


def build_use_cases(
    client: MeditationClient,
    *,
    repository: MeditationRepository,
    read_store: MeditationReadStore,
    narrator: Narrator,
) -> UseCases:
    platform = DiscordVoicePlatform(client)
    clock = SystemClock()
    return UseCases(
        start_meditation=StartMeditation(platform=platform, repository=repository, clock=clock),
        start_countdown=StartCountdown(repository=repository, clock=clock),
        stop_meditation=StopMeditation(
            platform=platform, repository=repository, narrator=narrator, clock=clock
        ),
        run_meditation=RunMeditation(
            platform=platform, repository=repository, narrator=narrator, clock=clock
        ),
        end_abandoned_meditation=EndAbandonedMeditation(
            platform=platform, repository=repository, narrator=narrator, clock=clock
        ),
        interrupt_meditations=InterruptMeditations(
            platform=platform, repository=repository, narrator=narrator, clock=clock
        ),
        get_meditation_timer=GetMeditationTimer(read_store=read_store, clock=clock),
    )


async def run(settings: Settings) -> None:
    # systemd stops the bot with SIGTERM, which would otherwise end it at
    # once: cancel instead, so the client unlocks the channels of running
    # meditations as it closes. (Windows has no SIGTERM handler.)
    main_task = asyncio.current_task()
    assert main_task is not None
    with contextlib.suppress(NotImplementedError):
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, main_task.cancel)

    # The write side (SQLAlchemy) and the read side (plain SQL) share the tables.
    await create_schema(settings.database_path)
    repository = SqlAlchemyMeditationRepository.open(settings.database_path)
    read_store = await SqliteMeditationReadStore.open(settings.database_path)
    library = audio_library(settings.voice, settings.ffmpeg)
    # Make every line in the guide's voice before anyone needs it. Lines made
    # on an earlier run are kept, so this is quick after the first time.
    preparing = asyncio.create_task(library.prepare(spoken_lines()))
    try:
        client = MeditationClient()
        client.use_cases = build_use_cases(
            client,
            repository=repository,
            read_store=read_store,
            narrator=DiscordNarrator(client, library, ffmpeg=settings.ffmpeg),
        )
        async with client:
            await client.start(settings.token)
    finally:
        preparing.cancel()
        await read_store.close()
        await repository.close()


def main() -> None:
    settings = load_settings()
    discord.utils.setup_logging()
    try:
        asyncio.run(run(settings))
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass


if __name__ == "__main__":
    main()
