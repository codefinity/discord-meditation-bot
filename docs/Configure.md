# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, check the permissions of the channels you meditate in, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2.
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, leave the three **Privileged Gateway Intents** turned off. The bot doesn't need them.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=271600640
```

Choose your server, leave every permission ticked, and click **Authorize**. To use the bot in several servers, open the link once for each server.

The `applications.commands` scope lets the bot add the `/meditate` command. The number at the end of the link grants exactly the permissions below. If you build the link yourself under **OAuth2 > URL Generator**, tick the `bot` and `applications.commands` scopes and these permissions:

| Permission | What the bot uses it for |
|---|---|
| View Channels | Seeing the voice channels and their text chat |
| Send Messages | Posting the timer in the voice channel's text chat |
| Embed Links | Drawing the timer as an embed |
| Connect | Joining the voice channel to guide the meditation |
| Speak | Speaking and ringing the bell |
| Manage Roles | Changing who can join the channel while a meditation runs. Channel settings call this **Manage Permissions**. |

Discord creates a role named after the bot that holds these permissions. Don't remove the permissions from that role. The bot doesn't need **Administrator**, so don't give it that.

## 3. Prepare the server

### Who can use the bot

Any member can start a meditation with `/meditate`, and only the member who started it can stop it. To let only some members use `/meditate`, open **Server Settings > Integrations**, choose the bot, and set who can use the command there. The bot needs no setting for this.

### Check the meditation channels

Members start a meditation in the voice channel they are in, so any voice channel can host one. In each channel you plan to meditate in:

- The bot needs **View Channel**, **Send Messages**, **Embed Links**, **Connect**, **Speak** and **Manage Permissions**. It has them from its role unless the channel or its category denies them. Check the channel's **Permissions** tab, and its category's.
- Discord lets the bot change a permission overwrite only if the bot holds every permission that overwrite allows or denies. To lock the channel, the bot changes the overwrite of @everyone, and of every role or member whose overwrite allows Connect. Suppose such a role's overwrite also allows a permission the bot doesn't have, such as **Priority Speaker**. Discord then refuses the lock: the meditation still runs, but anyone can join, and the bot logs `Could not lock channel`. To fix it, open the channel's **Permissions** tab, add the bot's role, and allow it **Manage Permissions** there. That lets it change any overwrite in that channel.
- If the channel denies **Speak** to @everyone, so that members stay silent, that silences the bot too: Discord drops its voice without an error. Add the bot's role in the channel's **Permissions** tab and allow it **Speak**. `/meditate` refuses to start in a channel where the bot can't speak, and says so.
- Members with the **Administrator** permission can always join, even a locked channel.

While a meditation runs, the bot changes the channel's permissions. When it ends, the bot puts back exactly what was there. Avoid editing the channel's permissions during a meditation: the bot would undo changes to Connect.

## 4. Fill in the .env file

The bot reads its settings from a file named `.env` in the folder it is started from. In the bot's folder, copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `VOICE` | No | The guide's voice. The default is `en-US-MichelleNeural`, a gentle female voice. To hear the others, see [Choose another voice](#choose-another-voice). |
| `VOICE_RATE` | No | How fast the guide speaks, compared with the voice's normal speed, with a sign. The default is `+0%`, the voice's normal speed. Use a negative value, such as `-10%`, for a slower guide. |
| `VOICE_PITCH` | No | How high the guide speaks, in hertz, with a sign. The default is `-5Hz`, a little lower, for a calmer voice. |
| `FFMPEG_PATH` | No | The `ffmpeg` program, if it is not on the PATH, such as `C:\ffmpeg\bin\ffmpeg.exe`. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The bot creates the file, but the folder must already exist. |
| `AUDIO_FOLDER` | No | Where the bot keeps the guide's audio files. The default is the `audio` folder in the folder the bot is started from. The bot creates it. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
DATABASE_PATH=/opt/meditation/bot.db
AUDIO_FOLDER=/opt/meditation/audio
```

- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.

### The guide's voice

The bot makes the guide's voice with Microsoft Edge's online text to speech. When it starts, it sends each line of the script to that service, once, softens it with FFmpeg for a gentler, meditative sound, and keeps the audio in `AUDIO_FOLDER`. After that, it uses the saved files, so meditations work even if the service is down. Changing `VOICE`, `VOICE_RATE` or `VOICE_PITCH` makes the bot fetch every line again in the new voice, the next time it starts.

The first start takes about a minute longer while the lines are made. The log then says `The bell and all 43 lines are ready`.

### Choose another voice

List the voices:

```sh
uv run edge-tts --list-voices
```

Hear a line in one of them, with the rate and pitch you are thinking of:

```sh
uv run edge-tts --voice en-GB-SoniaNeural --rate=+0% --pitch=-5Hz --text "Make sure you're comfortable and relaxed." --write-media sample.mp3
```

Then open `sample.mp3`, and put the voice you like in `VOICE`.

## 5. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is in the folder you start the bot from. |
| `VOICE_RATE must be a percentage with a sign, such as -15% or +5%.` | Write the rate with its sign and a % sign, and no spaces. |
| `VOICE_PITCH must be in Hz with a sign, such as -2Hz or +3Hz.` | Write the pitch with its sign and `Hz`, and no spaces. |
| `FFmpeg was not found ('ffmpeg').` | Install FFmpeg (see [Install](Install.md#2-install-ffmpeg)), or set `FFMPEG_PATH` to the `ffmpeg` program. |
| `Improper token has been passed.` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |

Once the bot is connected, it logs `Connected to Discord as <name>, in <number> servers`.

## Fixed settings

These are set in code, not in `.env`:

- The lengths on offer (20, 30, 45 and 60 minutes), the 30-second preparation after Start, and the 10 minutes the moderator has to press Start: `DURATION_CHOICES`, `PREPARATION_TIME` and `START_TIME_LIMIT` in `bot/core/domain/meditation.py`.
- The script, the pauses after each line, the pace of the breathing cues (`INHALE`, `EXHALE`, `REST`), and when each section starts: `bot/core/domain/script.py`.
- The bell's sound: `bot/adapters/driven/audio/bell.py`.
