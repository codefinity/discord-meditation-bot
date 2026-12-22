# Guided meditation bot for Discord

This Discord bot guides a breathing meditation in a voice channel. Anyone in a voice channel types `/meditate` and picks a length. The bot asks everyone to get ready, locks the channel so nobody joins part-way, and talks the group through the meditation in a calm voice, with a bell between its parts. A timer in the channel's text chat shows how far along it is.

## How it works

1. A member joins a voice channel and types **/meditate**, choosing **20, 30, 45 or 60 minutes**. Anyone can start a meditation.
2. The bot posts a timer in the voice channel's text chat and joins the channel. The timer asks everyone to **mute their microphone** and set their status to **Do Not Disturb**.
3. When everyone is ready, the member who started it presses **Start** on the timer. The bot **locks the channel** at once: nobody new can join until the meditation ends. People already in the channel stay. The timer counts down **30 seconds**, and everyone has the first **15 seconds** to mute: a red bar counts them down. Then the bot **removes from the channel anyone who isn't muted**, and from then on anyone who unmutes, at once. If nobody presses Start within 10 minutes, the meditation is cancelled.
4. The meditation begins.
5. The guide's voice talks the group through the meditation, in three parts of equal length, each opening with a bell:
   - counting after each breath;
   - counting before each breath, then, half-way through the meditation, following the breath without counting;
   - noticing where the breath first touches the body, and finally the closing words, which end just as the time runs out.
   Between the instructions, the guide stays silent while everyone practises.
6. The timer shows which part is under way, a bar that fills up in a colour for each part, the time left, and when the meditation ends.
7. When the time is up, the bot leaves, unlocks the channel, and the timer says the meditation is complete.

## Stopping early

The timer has a **Stop** button. Only the member who started the meditation can use it (or Start), before or during the meditation. The bot stops speaking, leaves and unlocks the channel. Anyone else who clicks it gets a refusal only they can see.

The meditation also ends by itself if everyone leaves the channel.

## Limitations

- The bot guides one meditation per server at a time, because Discord lets a bot be in only one voice channel per server.
- Members with the **Administrator** permission can join a locked channel: Discord doesn't apply channel permissions to them.
- Only the member who started the meditation can rejoin the locked channel. Anyone else who drops out, even by accident, has to wait until it ends.
- Anyone who unmutes during the meditation, even by accident, is removed from the channel and can't come back. Members who use push-to-talk show as unmuted to Discord, so they must click mute too.
- Only the member who started the meditation can stop it. If they leave, it goes on until the time is up or everyone else leaves.
- Anyone can use `/meditate`. To limit who can, open **Server Settings > Integrations**, choose the bot, and set who can use the command.
- If Discord refuses to lock the channel, usually because of a missing permission, the meditation goes on with the channel open. See [Configure](docs/Configure.md#check-the-meditation-channels).
- The guide's voice is a set of recordings that come with the bot, one per line of the script, in the `audio` folder. To change a word of the script, the line must be recorded again: see [Configure](docs/Configure.md#the-guides-voice).
- If the bot restarts during a meditation, the meditation ends, and the channel is unlocked. Its timer keeps showing the moment the bot stopped.

## What the bot stores

The bot keeps a small SQLite database with one row for each meditation: the server and channel, the member who started it, its length, when it started and ended, and how it ended (completed, stopped and by whom, everyone left, or interrupted). While a channel is locked, it also stores the channel permissions it changed, so it can put them back; it deletes them once the channel is unlocked. It doesn't store messages or who took part.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14. The bot also needs [FFmpeg](https://ffmpeg.org/) to play audio.

```sh
uv sync          # install Python 3.14 if needed, and the dependencies
uv run pytest    # run the tests (they don't connect to Discord, and don't wait)
uv run main.py   # run the bot (needs a .env file and FFmpeg)
uv run record.py # record the meditation to MP3 files, one for each length
uv run make_audio.py  # make the guide's sounds that are missing from the audio folder
```

[Install](docs/Install.md#record-the-meditation-to-audio-files) explains the recordings.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design, with CQRS: SQLAlchemy on the write side, plain SQL on the read side.
- [Technology](docs/Technology.md): the libraries and tools used.
