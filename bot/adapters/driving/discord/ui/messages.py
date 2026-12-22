"""Replies and error handling shared by the Discord UI."""

import logging
from typing import TYPE_CHECKING, Any, cast

import discord

from bot.core.domain.errors import (
    CannotSpeakInChannel,
    DomainError,
    InvalidDuration,
    MeditationAlreadyRunning,
    MeditationAlreadyStarted,
    MeditationNotRunning,
    NotInVoiceChannel,
    NotYourMeditation,
)
from bot.core.domain.meditation import DURATION_CHOICES

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import MeditationClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "MeditationClient":
    return cast("MeditationClient", interaction.client)


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case NotYourMeditation(moderator_id=moderator_id):
            return f"Only <@{moderator_id}>, who started this meditation, can start or stop it."
        case MeditationAlreadyStarted():
            return "This meditation has already been started."
        case CannotSpeakInChannel(channel_id=channel_id):
            return (
                f"I'm not allowed to speak in <#{channel_id}>, so nobody would hear me. "
                "Ask a server admin to open the channel's settings (Edit Channel > Permissions), "
                "add my role and allow Speak."
            )
        case NotInVoiceChannel():
            return "Join the voice channel you want to meditate in, then use /meditate again."
        case InvalidDuration():
            minutes = ", ".join(str(m) for m in DURATION_CHOICES[:-1])
            return f"A meditation can last {minutes} or {DURATION_CHOICES[-1]} minutes."
        case MeditationAlreadyRunning(channel_id=channel_id):
            return (
                f"A meditation is already running in <#{channel_id}>. "
                "I can guide only one meditation in a server at a time."
            )
        case MeditationNotRunning():
            return "This meditation has already ended."
        case _:
            return "I couldn't do that."


async def reply(interaction: discord.Interaction, message: str, *, view: discord.ui.View | None = None) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet.

    Mentions in it never notify anyone.
    """
    options: dict[str, Any] = {"ephemeral": True, "allowed_mentions": discord.AllowedMentions.none()}
    if view is not None:
        options["view"] = view
    if interaction.response.is_done():
        await interaction.followup.send(message, **options)
    else:
        await interaction.response.send_message(message, **options)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    if isinstance(error, discord.Forbidden):
        message = (
            "I'm missing a permission I need for that. "
            "Ask a server admin to check my permissions."
        )
    else:
        message = "Something went wrong. Please try again."
    try:
        await reply(interaction, message)
    except discord.HTTPException:
        log.warning("Could not tell the member about the failure", exc_info=True)
