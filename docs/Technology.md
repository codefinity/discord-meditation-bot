# Technologies

## Language
Python 3.14 (pinned in .python-version)

## Package and environment manager
uv

## Libraries
- discord.py, with its voice extra: receives commands and events from Discord, makes changes there, and plays audio in voice channels. The extra brings PyNaCl and davey, for Discord's voice encryption and its end-to-end encryption (DAVE). davey is held below version 0.2, which discord.py 2.7.1 does not support: with it, the bot's audio is sent unencrypted and Discord apps drop it, so nobody hears the guide.
- SQLAlchemy (asyncio): the write side of the database.
- aiosqlite: async access to SQLite, for the read side, and as SQLAlchemy's driver.
- python-dotenv: loads the settings from the .env file.
- edge-tts (dev dependency, not used by the bot): make_audio.py uses Microsoft Edge's online neural text to speech to make the guide's recordings, which come with the code in the audio folder. The bot only plays them.

## Programs
- FFmpeg: turns the guide's recordings into Opus, which Discord streams. It must be installed separately. make_audio.py also uses it to soften each line of the voice, and to save the lines and the bell as MP3.

## Testing
pytest

## Recording
record.py records the meditation to MP3 files with FFmpeg (LAME). In development, the imageio-ffmpeg package (a dev dependency) brings an FFmpeg program, so recording works without installing FFmpeg.

## UI
Discord slash commands, embeds and buttons

## Database
SQLite. Either side can be replaced with Postgres later by adding new driven adapters, without changing the core (see Architecture.md).

## Configuration
A .env file holding the bot token, and optionally FFmpeg's location, where to keep the database, and where the guide's recordings are. `.env.example` lists the settings.

## Deployment
Ubuntu 20.04.6 LTS server. Its system Python is 3.8, so Python 3.14 is installed through uv (`uv python install`), not apt. FFmpeg comes from apt.
