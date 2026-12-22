"""The Discord adapter's rule for who counts as muted: those who cannot be heard."""

from types import SimpleNamespace

import pytest

from bot.adapters.driven.discord.voice_platform import is_muted


def voice(*, self_mute=False, self_deaf=False, mute=False, deaf=False):
    return SimpleNamespace(self_mute=self_mute, self_deaf=self_deaf, mute=mute, deaf=deaf)


@pytest.mark.parametrize(
    ("state", "muted"),
    [
        (voice(), False),  # also someone who uses push-to-talk
        (voice(self_mute=True), True),
        (voice(self_deaf=True), True),  # deafening mutes too
        (voice(mute=True), True),  # muted by a server admin
        (voice(deaf=True), False),  # deafened by an admin, but they can still be heard
        (None, False),  # not in voice
    ],
)
def test_muted_means_they_cannot_be_heard(state, muted):
    assert is_muted(state) is muted
