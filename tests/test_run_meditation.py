"""RunMeditation: the guided meditation from /meditate, through Start and the preparation, to the end.

The fake clock jumps instead of waiting, and the fake narrator moves it on by
about as long as the voice takes to say each line, so a whole meditation runs
in an instant.
"""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.meditation import SessionStatus
from bot.core.domain.script import (
    CLOSING,
    COUNTING_AFTER,
    COUNTING_BEFORE,
    EXHALE,
    FIRST_POINT_OF_CONTACT,
    FOLLOWING_THE_BREATH,
    INHALE,
    REST,
    SECTIONS,
    Say,
)
from bot.core.use_cases.commands.run_meditation.run_meditation import START_CHECK_INTERVAL
from tests.fakes import (
    BOT_ID,
    CHANNEL_ID,
    EVERYONE_ID,
    MEMBER_ID,
    MEMBER_ROLE_ID,
    MODERATOR_ID,
    NOW,
    press_start,
    start,
    stop,
)

STARTS_AT = NOW + timedelta(seconds=30)
OPEN = {EVERYONE_ID: None, MEMBER_ROLE_ID: True}  # the channel's Connect permissions before
LOCKED = {EVERYONE_ID: False, MEMBER_ROLE_ID: False, MODERATOR_ID: True, BOT_ID: True}
# After unlocking, the overwrites the lock added are left with nothing set, so Discord drops them.
REOPENED = {**OPEN, MODERATOR_ID: None, BOT_ID: None}


def run(bot, minutes: int = 20) -> str:
    async def scenario():
        session_id = await start(bot, minutes)
        await bot.run.execute(session_id)
        return session_id

    return asyncio.run(scenario())


def first_line(section) -> str:
    return next(step.text for step in section.steps if isinstance(step, Say))


def test_a_meditation_runs_to_the_end_and_is_recorded_as_completed(bot):
    session_id = run(bot, 20)

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.COMPLETED
    assert session.ended_at == STARTS_AT + timedelta(minutes=20)
    assert session.lock is None  # The channel was unlocked.


def test_the_guide_joins_during_the_preparation_and_speaks_from_the_start(bot):
    run(bot)

    assert bot.narrator.times_of("join") == [NOW]
    assert bot.narrator.times_of("say")[0] == STARTS_AT


def test_the_guide_waits_for_start_and_begins_30_seconds_after_it_is_pressed(bot):
    async def scenario():
        session_id = await start(bot, then_press_start=False)
        running = asyncio.create_task(bot.run.execute(session_id))
        while bot.clock.now() < NOW + timedelta(minutes=3):  # everyone takes their time
            await asyncio.sleep(0)
        pressed = bot.clock.now()
        await press_start(bot, session_id)
        await running
        return session_id, pressed

    session_id, pressed = asyncio.run(scenario())

    session = bot.repository.sessions[session_id]
    assert bot.narrator.times_of("join") == [NOW]  # at once, to be there when it begins
    assert session.starts_at == pressed + timedelta(seconds=30)
    assert bot.narrator.times_of("say")[0] == session.starts_at
    assert session.status is SessionStatus.COMPLETED
    assert session.ended_at == session.starts_at + timedelta(minutes=20)


def test_a_meditation_nobody_starts_within_10_minutes_is_cancelled(bot):
    session_id = asyncio.run(start(bot, then_press_start=False))

    asyncio.run(bot.run.execute(session_id))

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.EXPIRED
    assert session.ended_at == NOW + timedelta(minutes=10)
    assert bot.narrator.lines == [] and bot.narrator.times_of("bell") == []
    assert bot.narrator.times_of("leave") == [NOW + timedelta(minutes=10)]
    assert bot.platform.changes == []  # never locked


def test_start_pressed_just_as_the_time_runs_out_wins(bot):
    session_id = asyncio.run(start(bot, then_press_start=False))
    end = bot.repository.end

    async def pressed_first(sid, **kwargs):
        # The press is recorded between the guide finding the time is up and
        # recording that the meditation expired.
        if kwargs["status"] is SessionStatus.EXPIRED:
            await press_start(bot, sid)
        return await end(sid, **kwargs)

    bot.repository.end = pressed_first
    asyncio.run(bot.run.execute(session_id))

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.COMPLETED
    assert session.starts_at == NOW + timedelta(minutes=10, seconds=30)


def test_a_meditation_stopped_before_start_is_pressed_never_begins(bot):
    async def scenario():
        session_id = await start(bot, then_press_start=False)
        running = asyncio.create_task(bot.run.execute(session_id))
        while bot.clock.now() < NOW + timedelta(minutes=1):
            await asyncio.sleep(0)
        await stop(bot, session_id)
        await running
        return session_id

    session_id = asyncio.run(scenario())

    assert bot.repository.sessions[session_id].status is SessionStatus.STOPPED
    assert bot.narrator.lines == [] and bot.narrator.times_of("bell") == []
    assert bot.platform.changes == []  # never locked


@pytest.mark.parametrize("minutes", [20, 30, 45, 60])
def test_each_section_starts_on_time(bot, minutes):
    run(bot, minutes)

    duration = timedelta(minutes=minutes)
    bells = bot.narrator.times_of("bell")
    assert bells[1] == STARTS_AT + duration / 3
    assert bells[2] == STARTS_AT + duration * 2 / 3
    assert bot.narrator.times_of("say", first_line(FOLLOWING_THE_BREATH)) == [STARTS_AT + duration / 2]
    assert bot.narrator.times_of("say", first_line(CLOSING)) == [
        STARTS_AT + duration - timedelta(seconds=75)
    ]


@pytest.mark.parametrize("minutes", [20, 30, 45, 60])
def test_each_section_ends_before_the_next_one_starts(bot, minutes):
    run(bot, minutes)

    duration = timedelta(minutes=minutes)
    ends = [STARTS_AT + s.starts_after(duration) for s in SECTIONS[1:]] + [STARTS_AT + duration]
    for section, next_start in zip(SECTIONS, ends):
        last_line = [s.text for s in section.steps if isinstance(s, Say)][-1]
        # Lines such as "Breathing out." come up more than once: take the last before next_start.
        said_at = max(when for when in bot.narrator.times_of("say", last_line) if when < next_start)
        assert said_at + bot.narrator.speaking_time(last_line) <= next_start, section.title


def test_every_line_is_said_once_in_order(bot):
    run(bot)

    expected = [step.text for section in SECTIONS for step in section.steps if isinstance(step, Say)]
    assert bot.narrator.lines == expected
    assert len(bot.narrator.times_of("bell")) == 3


def test_the_breathing_cues_keep_the_pace_of_a_natural_breath(bot):
    run(bot)

    started = [when for when, action, _ in bot.narrator.events if action in ("say", "bell")]
    steps = [step for section in SECTIONS for step in section.steps]
    assert len(started) == len(steps)
    first = 0
    for section in SECTIONS:  # The last step of a section is followed by the next section's start.
        for index in range(first, first + len(section.steps) - 1):
            if isinstance(steps[index], Say) and steps[index].lasts is not None:
                assert started[index + 1] - started[index] == steps[index].lasts, steps[index].text
        first += len(section.steps)
    # 3 seconds from "Breathe in." to "Breathe out." (the user's choice).
    breathe_out = bot.narrator.times_of("say", "Breathe out.")
    breaths = bot.narrator.times_of("say", "Breathe in.")
    assert [out - into for into, out in zip(breaths, breathe_out)] == [timedelta(seconds=3)] * len(breaths)
    # A whole breath, from one "Breathe in." to the next, counting included.
    assert breaths[1] - breaths[0] == INHALE + EXHALE + REST == timedelta(seconds=7)


def test_a_cue_the_voice_takes_longer_to_say_is_followed_as_soon_as_it_is_said(bot):
    bot.narrator.speaking_time = lambda text: timedelta(seconds=4)  # longer than INHALE

    run(bot)

    [breathe_in, *_] = bot.narrator.times_of("say", "Breathe in.")
    [breathe_out, *_] = bot.narrator.times_of("say", "Breathe out.")
    assert breathe_out - breathe_in == timedelta(seconds=4)


def test_nobody_new_can_join_while_it_runs_and_the_channel_is_put_back_after(bot):
    seen_during = {}

    async def look():
        seen_during.update(bot.platform.connect(CHANNEL_ID))

    bot.narrator.after_line[first_line(COUNTING_BEFORE)] = look

    run(bot)

    assert seen_during == LOCKED
    assert bot.platform.connect(CHANNEL_ID) == REOPENED
    assert bot.narrator.events[-1][1] == "leave"


def test_the_channel_stays_open_until_start_is_pressed_and_is_locked_at_once_then(bot):
    seen = {}

    async def scenario():
        session_id = await start(bot, then_press_start=False)
        running = asyncio.create_task(bot.run.execute(session_id))
        while bot.clock.now() < NOW + timedelta(minutes=3):  # everyone takes their time
            await asyncio.sleep(0)
        seen["while waiting"] = bot.platform.connect(CHANNEL_ID)
        seen["pressed"] = bot.clock.now()

        async def as_it_locks():
            seen["locked"] = bot.clock.now()
            seen["status"] = bot.repository.sessions[session_id].status

        bot.platform.while_setting = as_it_locks
        await press_start(bot, session_id)
        await running

    asyncio.run(scenario())

    assert seen["while waiting"] == OPEN
    assert seen["pressed"] <= seen["locked"] <= seen["pressed"] + START_CHECK_INTERVAL
    assert seen["status"] is SessionStatus.PREPARING  # 30 seconds before the meditation begins


def test_nobody_new_can_join_during_the_preparation(bot):
    seen = {}

    async def scenario():
        session_id = await start(bot)
        sleep_until = bot.clock.sleep_until

        async def look_while_getting_ready(moment):
            if moment == STARTS_AT and not seen:  # RunMeditation waits for the preparation to end
                seen["status"] = bot.repository.sessions[session_id].status
                seen.update(bot.platform.connect(CHANNEL_ID))
            await sleep_until(moment)

        bot.clock.sleep_until = look_while_getting_ready
        await bot.run.execute(session_id)

    asyncio.run(scenario())

    assert seen.pop("status") is SessionStatus.PREPARING
    assert seen == LOCKED


def test_a_meditation_stopped_during_the_preparation_unlocks_the_channel_and_never_begins(bot):
    seen = {}

    async def scenario():
        session_id = await start(bot)
        sleep_until = bot.clock.sleep_until

        async def stopped_while_getting_ready(moment):
            if moment == STARTS_AT and not seen:
                seen.update(bot.platform.connect(CHANNEL_ID))
                await stop(bot, session_id)
            await sleep_until(moment)

        bot.clock.sleep_until = stopped_while_getting_ready
        await bot.run.execute(session_id)
        return session_id

    session_id = asyncio.run(scenario())

    assert seen == LOCKED
    assert bot.repository.sessions[session_id].status is SessionStatus.STOPPED
    assert bot.repository.sessions[session_id].lock is None
    assert bot.narrator.lines == [] and bot.narrator.times_of("bell") == []
    assert bot.platform.connect(CHANNEL_ID) == REOPENED


def test_a_meditation_stopped_before_the_guide_sees_start_never_locks_the_channel(bot):
    async def scenario():
        session_id = await start(bot)
        await stop(bot, session_id)
        await bot.run.execute(session_id)
        return session_id

    session_id = asyncio.run(scenario())

    assert bot.repository.sessions[session_id].status is SessionStatus.STOPPED
    assert bot.narrator.lines == []
    assert bot.platform.changes == []  # never locked
    assert bot.platform.connect(CHANNEL_ID) == OPEN


def test_a_stopped_meditation_says_nothing_more_and_its_channel_is_unlocked(bot):
    async def scenario():
        session_id = await start(bot)
        bot.narrator.after_line[first_line(FOLLOWING_THE_BREATH)] = lambda: stop(bot, session_id)
        await bot.run.execute(session_id)
        return session_id

    session_id = asyncio.run(scenario())

    assert bot.narrator.lines[-1] == first_line(FOLLOWING_THE_BREATH)
    assert first_line(FIRST_POINT_OF_CONTACT) not in bot.narrator.lines
    assert bot.repository.sessions[session_id].status is SessionStatus.STOPPED
    assert bot.platform.connect(CHANNEL_ID) == REOPENED


def test_a_meditation_stopped_while_its_channel_is_being_locked_leaves_it_unlocked(bot):
    async def scenario():
        session_id = await start(bot)
        # The moderator stops it after the lock was saved, but before Discord
        # has applied it: StopMeditation unlocks first, then the lock lands.
        bot.platform.while_setting = lambda: stop(bot, session_id)
        await bot.run.execute(session_id)

    asyncio.run(scenario())

    assert bot.platform.connect(CHANNEL_ID) == REOPENED
    assert bot.narrator.lines == []


def test_cancelling_the_run_while_its_channel_is_being_locked_still_leaves_it_unlocked(bot):
    async def scenario():
        session_id = await start(bot)
        running = asyncio.create_task(bot.run.execute(session_id))

        # As the client does: once the moderator has stopped the meditation,
        # it cancels the run, here part-way through locking the channel.
        async def stop_and_cancel():
            await stop(bot, session_id)
            running.cancel()

        bot.platform.while_setting = stop_and_cancel
        with pytest.raises(asyncio.CancelledError):
            await running
        await asyncio.gather(*asyncio.all_tasks() - {asyncio.current_task()})

    asyncio.run(scenario())

    assert bot.platform.connect(CHANNEL_ID) == REOPENED


def test_a_line_the_guide_cannot_say_is_skipped(bot):
    skipped = first_line(COUNTING_BEFORE)
    bot.narrator.failing_lines.add(skipped)

    session_id = run(bot)

    assert bot.repository.sessions[session_id].status is SessionStatus.COMPLETED
    assert first_line(FIRST_POINT_OF_CONTACT) in bot.narrator.lines


def test_the_meditation_goes_on_if_the_channel_cannot_be_locked(bot):
    bot.platform.set_error = PermissionError("Missing Permissions")

    session_id = run(bot)

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.COMPLETED
    assert first_line(CLOSING) in bot.narrator.lines
    # Nothing was changed, so nothing is left to put back, now or after a restart.
    assert session.lock is None
    assert bot.platform.connect(CHANNEL_ID) == OPEN


def test_a_lock_that_fails_part_way_is_undone_and_the_meditation_goes_on(bot):
    # Discord lets the moderator and the bot in, then refuses to change @everyone.
    bot.platform.refused_targets.add(EVERYONE_ID)
    seen_during = {}

    async def look():
        seen_during["connect"] = bot.platform.connect(CHANNEL_ID)
        [session] = bot.repository.sessions.values()
        seen_during["lock"] = session.lock

    bot.narrator.after_line[first_line(COUNTING_AFTER)] = look

    session_id = run(bot)

    assert seen_during == {"connect": REOPENED, "lock": None}
    assert bot.repository.sessions[session_id].status is SessionStatus.COMPLETED


def test_an_unexpected_failure_interrupts_the_meditation_and_unlocks_the_channel(bot):
    async def fail_next_read():
        bot.repository.get_failures = 1

    bot.narrator.after_line[first_line(COUNTING_AFTER)] = fail_next_read

    async def scenario():
        session_id = await start(bot)
        with pytest.raises(RuntimeError):
            await bot.run.execute(session_id)
        return session_id

    session_id = asyncio.run(scenario())

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.INTERRUPTED
    assert session.lock is None
    assert bot.platform.connect(CHANNEL_ID) == REOPENED


def test_a_channel_deleted_before_start_is_pressed_ends_the_meditation(bot):
    async def scenario():
        session_id = await start(bot)
        del bot.platform.permissions[CHANNEL_ID]
        await bot.run.execute(session_id)
        return session_id

    session_id = asyncio.run(scenario())

    assert bot.repository.sessions[session_id].status is SessionStatus.ABANDONED
    assert bot.narrator.lines == []


def test_the_members_already_in_the_channel_stay(bot):
    run(bot)

    assert bot.platform.voice[MEMBER_ID] == CHANNEL_ID


# --- Muting: 15 seconds after Start, whoever is not muted is removed ---

MUTE_BY = NOW + timedelta(seconds=15)  # Start is pressed at once


def note_removals(bot) -> list:
    """Note when each member is removed."""
    removed_at = []
    remove = bot.platform.remove_unmuted

    async def noting(channel_id, member_id):
        removed_at.append((bot.clock.now(), member_id))
        return await remove(channel_id, member_id)

    bot.platform.remove_unmuted = noting
    return removed_at


def test_whoever_is_not_muted_15_seconds_after_start_is_removed_even_the_moderator(bot):
    bot.platform.unmuted = {MODERATOR_ID, MEMBER_ID}
    removed_at = note_removals(bot)

    run(bot)

    assert removed_at == [(MUTE_BY, MODERATOR_ID), (MUTE_BY, MEMBER_ID)]
    assert MODERATOR_ID not in bot.platform.voice and MEMBER_ID not in bot.platform.voice


def test_members_who_are_muted_stay(bot):
    bot.platform.unmuted = {MEMBER_ID}

    run(bot)

    assert bot.platform.removed == [MEMBER_ID]
    assert bot.platform.voice[MODERATOR_ID] == CHANNEL_ID


def test_a_member_who_mutes_just_in_time_stays(bot):
    bot.platform.unmuted = {MEMBER_ID}
    sleep_until = bot.clock.sleep_until

    async def mutes_just_in_time(moment):
        if moment == MUTE_BY:
            bot.platform.unmuted.discard(MEMBER_ID)
        await sleep_until(moment)

    bot.clock.sleep_until = mutes_just_in_time
    run(bot)

    assert bot.platform.removed == []


def test_bots_are_never_removed(bot):
    other_bot = 998
    bot.platform.bots.add(other_bot)
    bot.platform.voice[other_bot] = CHANNEL_ID
    bot.platform.unmuted = {other_bot, BOT_ID}

    run(bot)

    assert bot.platform.removed == []


def test_nobody_is_removed_from_a_meditation_stopped_before_the_time_to_mute_is_up(bot):
    bot.platform.unmuted = {MEMBER_ID}

    async def scenario():
        session_id = await start(bot)
        sleep_until = bot.clock.sleep_until

        async def stopped_while_muting(moment):
            if moment == MUTE_BY:
                await stop(bot, session_id)
            await sleep_until(moment)

        bot.clock.sleep_until = stopped_while_muting
        await bot.run.execute(session_id)

    asyncio.run(scenario())

    assert bot.platform.removed == []
    assert bot.narrator.lines == []


def test_the_meditation_goes_on_if_nobody_can_be_removed(bot):
    bot.platform.unmuted = {MEMBER_ID}
    bot.platform.remove_error = PermissionError("Missing Permissions")  # no Move Members

    session_id = run(bot)

    assert bot.repository.sessions[session_id].status is SessionStatus.COMPLETED
    assert bot.platform.voice[MEMBER_ID] == CHANNEL_ID
    assert bot.narrator.times_of("say")[0] == STARTS_AT
