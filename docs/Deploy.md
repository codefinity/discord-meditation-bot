# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token. See [Configure](Configure.md), steps 1 to 3.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- Outgoing internet access on the server. The bot connects out to Discord, so you don't need to open any incoming ports.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

Install curl, git and FFmpeg:

```sh
sudo apt update
sudo apt install -y curl git ffmpeg
ffmpeg -version
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/meditation meditation
```

The bot runs as the `meditation` user, which can't log in. The user's home folder, `/opt/meditation`, will hold the code (with the guide's recordings), Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u meditation -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive, with the `audio` folder, which holds the guide's voice. Leave out your `.venv`, `.env`, database and recordings:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude="*.db" --exclude=recordings --exclude=__pycache__ --exclude=.pytest_cache -czf ../meditation.tar.gz .
   scp ../meditation.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/meditation.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/meditation`. It warns that `/opt/meditation/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN`, as described in [Configure](Configure.md#4-fill-in-the-env-file).

Also set this, to keep the database outside the `app` folder, so it is safe when you replace the code:

```sh
DATABASE_PATH=/opt/meditation/bot.db
```

Don't set `AUDIO_FOLDER`: the guide's recordings come with the code, in `app/audio`, and the bot finds them there.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

Wait until the bot logs `Connected to Discord as <name>, in <number> servers`. Then join a voice channel in Discord and use `/meditate`. The bot should post a timer in the channel's text chat and join the channel. Click **Start** on the timer: the bot starts speaking 30 seconds later. Click **Stop** to end it.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Run the bot as a service

Run this step as your own user, not in the bot user's shell: the bot's user can't use `sudo`. If you haven't left that shell yet, type `exit`. `whoami` should print your own username, not `meditation`.

Create the service file:

```sh
sudo tee /etc/systemd/system/meditation.service > /dev/null <<'EOF'
[Unit]
Description=Meditation Discord bot
Wants=network-online.target
After=network-online.target

[Service]
User=meditation
Group=meditation
WorkingDirectory=/opt/meditation/app
ExecStart=/opt/meditation/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
# Time to end running meditations and unlock their channels when stopping.
TimeoutStopSec=30
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now meditation
systemctl status meditation
```

The status should say `active (running)`.

## Everyday tasks

### Read the logs

```sh
journalctl -u meditation -f          # follow new lines; Ctrl+C to stop
journalctl -u meditation -b          # everything since the server booted
```

### Restart or stop the bot

Restart the bot after you change `.env`:

```sh
sudo systemctl restart meditation
sudo systemctl stop meditation
```

When it stops, the bot ends the meditation it is guiding, if any, and unlocks the channel. The timer then says the meditation was interrupted. While the bot is stopped, nobody can start a meditation.

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u meditation -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/meditation.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart meditation
```

### Back up the database

`sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u meditation sqlite3 /opt/meditation/bot.db ".backup '/opt/meditation/bot-backup.db'"
```

Copy `bot-backup.db` somewhere off the server. The guide's recordings don't need a backup: they come with the code.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u meditation -n 50`, then see [Check the settings](Configure.md#5-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`, so the bot never starts. The code must be in `/opt/meditation/app`, as in step 3: the service file's `ProtectHome=yes` hides `/home` from the service, so code under `/home` can't run. Move the code there, repeat step 4 as the bot's user, and use the service file from step 7 unchanged. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user, so `.venv` points to a Python that the bot's user can't reach. Delete `.venv` and repeat step 4 in the bot user's shell. |
| `/meditate` doesn't appear in Discord | The bot was invited without the `applications.commands` scope. Open the invite link from [Configure](Configure.md#2-invite-the-bot-to-your-server) again. The log shows `Registered the slash commands: /meditate` when the bot starts. |
| The log says `n of the guide's sounds are missing` | The `audio` folder is missing or incomplete. Copy it with the code (step 3); if you copied an archive, check that it wasn't left out. If `.env` sets `AUDIO_FOLDER`, remove it. |
| The timer runs, but the guide is silent | The log shows `Could not guide the meditation` or `Could not join the voice channel` and the reason. Check that the bot has Connect and Speak in the channel, and that FFmpeg is installed (`ffmpeg -version`). |
| Members who aren't muted stay in the channel | The log shows `Could not remove member ... who is not muted`. The bot needs **Move Members**, from its role or in the channel's **Permissions** tab. See [Configure](Configure.md#2-invite-the-bot-to-your-server). |
| Members can join during a meditation | The log shows `Could not lock channel`. See [Check the meditation channels](Configure.md#check-the-meditation-channels). Members with Administrator can always join. |
| Nobody hears the guide | The bot isn't allowed to speak in the channel, usually because the channel denies Speak to @everyone. In the channel's **Permissions**, add the bot's role and allow **Speak**. Newer versions of the bot refuse `/meditate` in such a channel. If the bot can speak, check that you haven't muted it or turned its volume down (right-click the bot in the voice channel). If still nobody hears it, check that the installed davey is older than 0.2 (`uv pip show davey`); run `uv sync` to install the pinned version and restart the bot. |
| No timer appears | The bot can't post in the voice channel's text chat. Give it Send Messages and Embed Links there. Whoever uses `/meditate` is told so. |
| `sudo` asks for the password for `meditation` | You are still in the bot user's shell, and that user has no password and can't use `sudo`. Press Ctrl+C, type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
