"""Errors for requests the bot refuses because they break a business rule.

The Discord adapter turns each of these into a message for the member.
"""


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class NotYourMeditation(DomainError):
    """Only the member who started a meditation may press its Start or Stop button."""

    def __init__(self, moderator_id: int) -> None:
        super().__init__(moderator_id)
        self.moderator_id = moderator_id


class NotInVoiceChannel(DomainError):
    """The member who uses /meditate must be in the voice channel the meditation is for."""


class CannotSpeakInChannel(DomainError):
    """The bot may not speak in the voice channel, so nobody would hear the guide."""

    def __init__(self, channel_id: int) -> None:
        super().__init__(channel_id)
        self.channel_id = channel_id


class InvalidDuration(DomainError):
    """The meditation's length is not one of the lengths on offer."""


class MeditationAlreadyRunning(DomainError):
    """A meditation is already waiting to be started, preparing or running in the server.

    The bot can be in only one voice channel per server, so it guides one
    meditation per server at a time.
    """

    def __init__(self, channel_id: int) -> None:
        super().__init__(channel_id)
        self.channel_id = channel_id


class MeditationAlreadyStarted(DomainError):
    """Start was pressed for a meditation whose countdown has already begun."""


class MeditationNotRunning(DomainError):
    """The meditation has already ended, or never existed."""
