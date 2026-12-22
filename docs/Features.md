# Features of the BOT

## 1. Start a meditation: /meditate
Any member starts a meditation with the slash command `/meditate`, choosing its length: **20, 30, 45 or 60 minutes**. The member who starts it is its moderator.

a. Anyone can use it; the bot has no setting for who can (the user's choice). A server admin can limit who can use `/meditate` in Server Settings > Integrations.
b. The member must be in a voice channel. The meditation takes place in that channel.
c. The bot must be allowed to speak in that channel. Discord drops the voice of a member who may not speak without any error, so in a channel that denies Speak to the bot (for example, one that denies it to @everyone so members stay silent), `/meditate` is refused with a private reply that says how to fix it.
d. The bot can be in only one voice channel per server, so a server has one meditation at a time. While one is waiting for Start, preparing or running, `/meditate` is refused, with a link to the channel it is in.
e. The member gets a private reply that says where the meditation is, and to press **Start** on its timer when everyone is ready. If the bot cannot post the timer, the reply says so and carries the **Start** and **Stop** buttons itself.

## 2. Get ready: Start, then the 30-second preparation
As soon as `/meditate` is used, the bot posts a timer in the voice channel's text chat and joins the channel. The meditation does not begin until the moderator presses **Start** (the user's choice).

a. The timer asks the members to **mute their microphone** and set their status to **Do Not Disturb**. It warns that nobody can join once Start is pressed, and that everyone then has 15 seconds to mute or is removed from the channel (see 5).
b. It has a **Start** button and a **Stop** button. Only the moderator can press Start (the user's choice); anyone else who clicks it gets a private refusal that names who can.
c. If Start is not pressed within **10 minutes**, the meditation is cancelled, and the timer says so. A server has one meditation at a time, so a forgotten one would otherwise stop anyone from starting another. The timer shows when this happens, and Discord counts it down by itself.
d. When the moderator presses Start, the bot **locks the channel** at once (the user's choice; see 4), so nobody joins during the preparation either. The Start button goes away and the timer counts down the **30 seconds** to the start: a bar of 10 squares that shrinks by one square every 3 seconds, next to the time left (0:30, 0:27, ...). Above it, a red bar of 5 squares counts down the **15 seconds to mute** (0:15, 0:12, ...), then turns into a reminder to stay muted (see 5).

## 3. The meditation
When the 30 seconds are up, the meditation begins.

a. **Nobody can join the channel** while it runs: it has been locked since Start was pressed (see 4).
b. The guide's voice, a calm female voice, says the user's script word for word (see `bot/core/domain/script.py`, checked by `tests/test_script.py`). The bot plays recordings that come with it, one per line (the user's request: no text to speech in the bot). They were made in advance with text to speech and softened for meditation (the user's request: less bright, a little warmer and lower, with gentler peaks, and about as loud as the bell), and can be replaced with recordings of a person's voice. Each line is followed by a short silence. The breathing cues ("Breathe in.", "Breathe out.", "Breathing in.", "Breathing out." and the counts between breaths) keep the pace of a calm, natural breath (the user's request): 3 seconds in (from "Breathe in." to "Breathe out."), 2 seconds out, then 2 seconds of rest, where the count goes. That is a 7-second breath, about 8.5 breaths a minute, timed from when each cue begins, so the pace stays the same at any voice speed.
c. The meditation has three parts, each a third of its length:
   - **First third**, from the start: the welcome, then the bell, then counting after each breath ("Count one" after breathing out).
   - **Second third**: the bell, then counting before each breath. Half-way through the meditation (the middle of the second third), the guide moves on to following the breath without counting ("Moving into the third section of the practice...").
   - **Last third**: the bell, then attention to where the breath first touches the body. About 75 seconds before the end, the closing words ("We've now reached the end of the meditation...") end the meditation on time.
   Between these, the guide is silent while the members practise.
d. The bell is a singing bowl sound that the bot makes itself.
e. The timer now shows the meditation's progress: which part and section is under way, a bar of 12 squares that fills from the left in one colour per third, the time left (redrawn every 10 seconds), and the time it ends, which Discord counts down by itself.
f. When the time is up, the bot leaves the channel, unlocks it, and the timer says the meditation is complete.

## 4. Locking the channel
From the moment the moderator presses Start (the user's choice), through the 30-second preparation and the meditation, nobody new can join the voice channel. Members already in it stay. Before Start is pressed, the channel is open, so members can still come in while the group gets ready.

a. The bot denies Connect to @everyone and to every role or member whose permission overwrite in the channel allows it. It allows Connect to the moderator who started the meditation, so they can rejoin, and to itself.
b. It remembers each Connect permission it changed, in the database, and puts back exactly what was there when the meditation ends, however it ends, including when it is stopped during the preparation.
c. Members with the Administrator permission can still join: Discord applies no permission overwrites to them.
d. The bot checks for Start once a second, so the channel is locked within a second of the press.
e. If Discord refuses to lock the channel (usually a missing permission), the meditation goes on with the channel open, and the bot puts back whatever part of the lock it made.

## 5. Staying muted
Everyone in the channel must be muted, from 15 seconds after Start until the meditation ends (the user's choice).

a. When the moderator presses Start, the members have **15 seconds** to mute (`MUTE_TIME`). The timer shows a visual countdown (see 2d).
b. When the 15 seconds are up, the bot **removes** from the voice channel everyone who isn't muted, the moderator included.
c. From then until the meditation ends, anyone who **unmutes** is removed **immediately**, and so is anyone who joins unmuted (only the moderator and members with Administrator can join a locked channel).
d. Removing means disconnecting from the voice channel (the user's choice of "kick"): the member stays in the server and can use other channels. The channel is locked, so they can't come back, except the moderator, who must then be muted. The bot posts a short note in the channel's text chat that names them and says why.
e. Muted means muted or deafened by themselves, or muted by a server admin. Members who use push-to-talk count as unmuted, so they must click mute too. Bots are never removed.
f. The bot needs **Move Members** to disconnect members. If it can't remove someone, it logs it, and the meditation goes on.
g. If everyone is removed, nobody is left in the channel, so the meditation ends (see 7).

## 6. Stopping early
The timer has a **Stop** button. Only the moderator, the member who started the meditation, can use it (the user's choice), before Start is pressed or during the preparation (either cancels the meditation), or during the meditation. The bot stops speaking, leaves, unlocks the channel and shows on the timer who stopped it and when. Anyone else who clicks gets a private refusal that names who can stop it. If the moderator leaves, the meditation goes on until the time is up or everyone else leaves.

## 7. Ending by itself
- If everyone leaves the voice channel (the bot does not count), or the channel is deleted, the meditation ends.
- If the moderator does not press Start within 10 minutes of `/meditate`, the meditation is cancelled (see 2c).
- When the bot shuts down, it ends its meditations and unlocks their channels first.
- If the bot stops without doing so (a crash or a power cut), it ends them and unlocks their channels when it starts again.

## 8. Records
The bot keeps a record of every meditation: the server, the channel, the moderator, its length, when `/meditate` was used and when the meditation began, when and how it ended (completed, stopped and by whom, abandoned, interrupted, or expired because nobody pressed Start).

## Open questions
- A meditation whose Start button is not pressed within 10 minutes is cancelled (`START_TIME_LIMIT`). The user chose Start, then the countdown, but not this limit: is 10 minutes right?
- After a restart, the timer of an interrupted meditation keeps showing its last state. Should the bot remember timer messages so it can mark them as interrupted?
- The user's script says "Are you going to pay attention to where the breath first makes contact with the body?" and "First, make contact with the body." The guide says both word for word; the first may have been meant as "We are going to...".
