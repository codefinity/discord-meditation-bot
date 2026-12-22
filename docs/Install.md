# Install

This guide installs the bot on your own computer and runs it there, to try it out or to work on it. To keep the bot running day and night on a server, follow [Deploy](Deploy.md) instead.

## What you need

- A computer running Windows, macOS or Linux, with an internet connection.
- The bot set up in Discord, as described in [Configure](Configure.md), steps 1 to 3.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the bot's libraries. You don't need to install Python yourself.
- [FFmpeg](https://ffmpeg.org/), which the bot uses to play audio in voice channels.

## 1. Install uv

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On macOS or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then check that uv works:

```sh
uv --version
```

## 2. Install FFmpeg

On Windows, in PowerShell:

```powershell
winget install --id Gyan.FFmpeg -e
```

On macOS, with [Homebrew](https://brew.sh/):

```sh
brew install ffmpeg
```

On Ubuntu or Debian:

```sh
sudo apt install ffmpeg
```

Open a new terminal, then check that FFmpeg works:

```sh
ffmpeg -version
```

If you'd rather not put FFmpeg on the PATH, set `FFMPEG_PATH` in `.env` to the `ffmpeg` program instead.

## 3. Get the code

Clone the repository, or copy the project folder to your computer, and open a terminal in that folder:

```sh
git clone <repository-url> discord-meditation-bot
cd discord-meditation-bot
```

## 4. Install Python and the libraries

```sh
uv sync
```

This command:

- downloads Python 3.14 if your computer doesn't have it;
- creates a `.venv` folder in the project;
- installs discord.py, SQLAlchemy, aiosqlite, edge-tts, python-dotenv and pytest into that folder.

To install only what the bot needs to run, without pytest, use `uv sync --no-dev`.

## 5. Create the .env file

Copy `.env.example` to `.env`:

```sh
cp .env.example .env               # macOS or Linux
Copy-Item .env.example .env        # Windows PowerShell
```

Then fill in the values, as described in [Configure](Configure.md#4-fill-in-the-env-file).

## 6. Run the bot

```sh
uv run main.py
```

The bot logs its progress in the terminal. When it is ready, it logs `Connected to Discord as <name>, in <number> servers`. On the first run, it also makes the guide's voice for each line of the script, which takes about a minute, and then logs `The bell and all 43 lines are ready`.

To check that it works, join a voice channel in Discord and type `/meditate`, choosing 20 minutes. The bot should post a timer in the voice channel's text chat and join the channel. Click **Start** on the timer: the bot starts speaking 30 seconds later. Click **Stop** to end it.

Discord may take a minute to show `/meditate` the first time. If it doesn't appear, restart your Discord app.

The bot creates its database, `bot.db`, and the `audio` folder in the project folder, unless `DATABASE_PATH` and `AUDIO_FOLDER` say otherwise.

To stop the bot, press **Ctrl+C**. It ends any meditation it is guiding and unlocks the channel first.

Run only one copy of the bot with the same token. Two copies would both answer `/meditate`. So stop the copy on your computer before you start one on a server.

### Run it from VS Code

You can also run the bot in VS Code's debugger, to stop at breakpoints:

1. Install the **Python** extension (it adds the Python Debugger).
2. Run `uv sync` once, so that the `.venv` folder exists.
3. Open **Run and Debug** (Ctrl+Shift+D), choose **Run bot**, and press **F5**.

The bot runs with the Python in `.venv`, in the project folder, so it reads the same `.env` file as `uv run main.py`. To stop it, press **Shift+F5**. **Run tests** runs pytest in the debugger the same way.

## Run the tests

```sh
uv run pytest
```

The tests don't connect to Discord or the speech service, don't need FFmpeg or a `.env` file, and don't wait: a fake clock runs each meditation in an instant.

## Record the meditation to audio files

To hear a whole meditation without Discord, record it to MP3 files:

```sh
uv run record.py          # every length: 20, 30, 45 and 60 minutes
uv run record.py 20       # only the 20-minute meditation
```

The files are saved in the `recordings` folder, as `meditation-20-minutes.mp3` and so on. The recorder runs the bot's own meditation, so each line and bell is where the bot would say or ring it in Discord, and the file lasts exactly as long as the meditation. It doesn't include the 30-second preparation, during which the bot says nothing.

The recordings use the voice settings and the `audio` folder from `.env`, so they sound like the bot. Lines not made yet are fetched from the speech service first, which needs the internet. Recording all four lengths takes about a minute.

The recorder needs FFmpeg with MP3 support. It uses `FFMPEG_PATH`, or `ffmpeg` on the PATH, or else the FFmpeg that `uv sync` installs with the dev dependencies (the `imageio-ffmpeg` package). That one is enough for recording, but it is inside `.venv`, so the bot doesn't use it.

## Update the bot

Get the new code, then install any new libraries and start the bot again:

```sh
git pull
uv sync
uv run main.py
```
