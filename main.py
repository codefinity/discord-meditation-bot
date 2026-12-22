"""Starts the bot.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses.
"""

import asyncio
import contextlib
import os
import shutil
import signal
from dataclasses import dataclass
from pathlib import Path

import discord
from dotenv import load_dotenv

from bot.adapters.driven.audio.library import AudioLibrary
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
from bot.core.use_cases.commands.remove_unmuted_people import RemoveUnmutedPeople
from bot.core.use_cases.commands.run_meditation import RunMeditation
from bot.core.use_cases.commands.start_countdown import StartCountdown
from bot.core.use_cases.commands.start_meditation import StartMeditation
from bot.core.use_cases.commands.stop_meditation import StopMeditation
from bot.core.use_cases.queries.get_meditation_timer import GetMeditationTimer

# The guide's recorded lines and the bell, which come with the code.
DEFAULT_AUDIO_FOLDER = Path(__file__).resolve().parent / "audio"


@dataclass(frozen=True)
class Settings:
    token: str
    database_path: Path
    audio_folder: Path
    ffmpeg: str


def load_settings() -> Settings:
    """Read the settings from the environment, after loading them from .env."""
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Add the bot's token to the .env file.")

    audio_folder = load_audio_folder()
    check_sounds(AudioLibrary(audio_folder))

    ffmpeg = os.getenv("FFMPEG_PATH", "").strip() or "ffmpeg"
    if shutil.which(ffmpeg) is None:
        raise SystemExit(
            f"FFmpeg was not found ({ffmpeg!r}). Install it, or set FFMPEG_PATH to the ffmpeg program. "
            "See docs/Install.md."
        )

    return Settings(
        token=token,
        database_path=Path(os.getenv("DATABASE_PATH") or "bot.db"),
        audio_folder=audio_folder,
        ffmpeg=ffmpeg,
    )


def load_audio_folder() -> Path:
    """Where the guide's sounds are: AUDIO_FOLDER, or the audio folder that comes with the code. Load .env first.

    record.py and make_audio.py read it too, so they use the bot's sounds.
    """
    configured = os.getenv("AUDIO_FOLDER", "").strip()
    return Path(configured) if configured else DEFAULT_AUDIO_FOLDER


def check_sounds(library: AudioLibrary) -> None:
    """Exit unless the bell and every line of the script have their files."""
    if missing := library.missing(spoken_lines()):
        raise SystemExit(
            f"{len(missing)} of the guide's sounds are missing from {library.folder}, such as {missing[0].name}. "
            "The audio folder comes with the code: if AUDIO_FOLDER is set, check it. "
            "To make missing lines, run `uv run make_audio.py`. See docs/Configure.md."
        )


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
        remove_unmuted_people=RemoveUnmutedPeople(platform=platform, repository=repository, clock=clock),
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
    try:
        client = MeditationClient()
        client.use_cases = build_use_cases(
            client,
            repository=repository,
            read_store=read_store,
            narrator=DiscordNarrator(client, AudioLibrary(settings.audio_folder), ffmpeg=settings.ffmpeg),
        )
        async with client:
            await client.start(settings.token)
    finally:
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
