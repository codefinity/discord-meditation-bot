"""Speaks and rings the bell in a voice channel (driven adapter for the Narrator port).

Discord lets a bot be in one voice channel per server. Each line and the bell
are recordings in the audio folder (AudioLibrary). FFmpeg turns each file into
Opus, the format Discord streams.
"""

import asyncio

import discord

from bot.adapters.driven.audio.library import AudioLibrary
from bot.core.ports.driven.narrator import Narrator

# How long to wait for Discord to accept the bot into a voice channel.
CONNECT_TIMEOUT = 30.0  # seconds


class DiscordNarrator(Narrator):
    def __init__(self, client: discord.Client, library: AudioLibrary, *, ffmpeg: str = "ffmpeg") -> None:
        self._client = client
        self._library = library
        self._ffmpeg = ffmpeg

    async def join(self, channel_id: int) -> None:
        await self._connected(channel_id)

    async def say(self, channel_id: int, text: str) -> None:
        await self._play(channel_id, str(self._library.speech(text)))

    async def ring_bell(self, channel_id: int) -> None:
        await self._play(channel_id, str(self._library.bell()))

    async def leave(self, channel_id: int) -> None:
        for voice_client in list(self._client.voice_clients):
            if getattr(voice_client.channel, "id", None) == channel_id:
                await voice_client.disconnect(force=True)

    async def _connected(self, channel_id: int) -> discord.VoiceClient:
        """The server's voice connection, in this channel."""
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            raise LookupError(f"Voice channel {channel_id} not found")
        voice_client = channel.guild.voice_client
        if isinstance(voice_client, discord.VoiceClient) and voice_client.is_connected():
            if voice_client.channel.id != channel_id:
                await voice_client.move_to(channel, timeout=CONNECT_TIMEOUT)
            return voice_client
        if voice_client is not None:
            # Left over from a dropped connection that did not come back.
            await voice_client.disconnect(force=True)
        # The bot never listens, so it deafens itself.
        return await channel.connect(timeout=CONNECT_TIMEOUT, self_deaf=True)

    async def _play(self, channel_id: int, path: str) -> None:
        """Play the file in the channel, and return once it has finished."""
        voice_client = await self._connected(channel_id)
        if voice_client.is_playing():
            voice_client.stop()

        loop = asyncio.get_running_loop()
        finished: asyncio.Future[Exception | None] = loop.create_future()

        def after(error: Exception | None) -> None:
            # discord.py calls this from its audio thread.
            loop.call_soon_threadsafe(_settle, finished, error)

        voice_client.play(discord.FFmpegOpusAudio(path, executable=self._ffmpeg), after=after)
        try:
            error = await finished
        except asyncio.CancelledError:
            voice_client.stop()  # The meditation was stopped mid-line.
            raise
        if error is not None:
            raise error


def _settle(future: asyncio.Future[Exception | None], error: Exception | None) -> None:
    if not future.done():
        future.set_result(error)
