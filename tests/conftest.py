import pytest

from bot.core.domain.channel_lock import ConnectPermission, TargetKind
from tests.fakes import CHANNEL_ID, MEMBER_ID, MEMBER_ROLE_ID, MODERATOR_ID, Bot, make_bot


@pytest.fixture
def bot() -> Bot:
    """A server with a voice channel that the moderator and a member are in, and that
    the member role may connect to."""
    bot = make_bot()
    bot.platform.add_channel(CHANNEL_ID, ConnectPermission(MEMBER_ROLE_ID, TargetKind.ROLE, True))
    bot.platform.voice[MODERATOR_ID] = CHANNEL_ID
    bot.platform.voice[MEMBER_ID] = CHANNEL_ID
    return bot
