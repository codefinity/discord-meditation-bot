"""The rules for locking a voice channel during a meditation, and putting it back."""

from bot.core.domain.channel_lock import ConnectPermission, TargetKind, lock_channel

EVERYONE, ROLE, MEMBER = TargetKind.EVERYONE, TargetKind.ROLE, TargetKind.MEMBER
MODERATOR, BOT = 100, 999


def apply(state: dict[int, ConnectPermission], changes) -> dict[int, ConnectPermission]:
    return {**state, **{change.target_id: change for change in changes}}


def connect(state: dict[int, ConnectPermission]) -> dict[int, bool | None]:
    return {target: permission.connect for target, permission in state.items()}


def test_lock_denies_everyone_and_lets_the_moderator_and_the_bot_in():
    current = [ConnectPermission(1, EVERYONE, None)]

    changes, _ = lock_channel(current, allowed_member_ids={MODERATOR, BOT})

    assert connect(apply({1: current[0]}, changes)) == {1: False, MODERATOR: True, BOT: True}


def test_lock_denies_every_role_and_member_whose_overwrite_lets_them_in():
    current = [
        ConnectPermission(1, EVERYONE, True),
        ConnectPermission(60, ROLE, True),
        ConnectPermission(61, ROLE, None),  # lets nobody in: left alone
        ConnectPermission(62, ROLE, False),  # already denied: left alone
        ConnectPermission(300, MEMBER, True),
        ConnectPermission(301, MEMBER, None),
    ]

    changes, _ = lock_channel(current, allowed_member_ids={MODERATOR, BOT})

    assert {c.target_id: c.connect for c in changes} == {
        1: False,
        60: False,
        300: False,
        MODERATOR: True,
        BOT: True,
    }


def test_lock_allows_a_moderator_whose_own_overwrite_denies_them():
    current = [ConnectPermission(1, EVERYONE, False), ConnectPermission(MODERATOR, MEMBER, False)]

    changes, lock = lock_channel(current, allowed_member_ids={MODERATOR, BOT})

    assert ConnectPermission(MODERATOR, MEMBER, True) in changes
    assert ConnectPermission(MODERATOR, MEMBER, False) in lock.previous


def test_the_lock_remembers_what_it_changed_and_putting_that_back_restores_the_channel():
    current = [
        ConnectPermission(1, EVERYONE, None),
        ConnectPermission(60, ROLE, True),
        ConnectPermission(61, ROLE, None),
        ConnectPermission(300, MEMBER, True),
        ConnectPermission(BOT, MEMBER, False),
    ]
    before = {p.target_id: p for p in current}

    changes, lock = lock_channel(current, allowed_member_ids={MODERATOR, BOT})
    after = apply(apply(before, changes), lock.previous)

    # The moderator had no overwrite: putting it back leaves it unset.
    assert connect(after) == {**connect(before), MODERATOR: None}
    assert {p.target_id for p in lock.previous} == {c.target_id for c in changes}


def test_a_channel_that_is_already_locked_needs_no_change():
    current = [
        ConnectPermission(1, EVERYONE, False),
        ConnectPermission(MODERATOR, MEMBER, True),
        ConnectPermission(BOT, MEMBER, True),
    ]

    changes, lock = lock_channel(current, allowed_member_ids={MODERATOR, BOT})

    assert changes == ()
    assert lock.previous == ()
