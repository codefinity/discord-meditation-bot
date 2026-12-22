"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.housekeeping import (
    EndAbandonedMeditationUseCase,
    InterruptMeditationsUseCase,
    RemoveUnmutedPeopleUseCase,
)
from bot.core.ports.driving.commands.meditation import (
    RunMeditationUseCase,
    StartCountdownUseCase,
    StartMeditationUseCase,
    StopMeditationUseCase,
)
from bot.core.ports.driving.queries.meditation import GetMeditationTimerUseCase


@dataclass(frozen=True)
class UseCases:
    # --- Commands ---
    # What members do
    start_meditation: StartMeditationUseCase  # /meditate
    start_countdown: StartCountdownUseCase  # the timer's Start button
    stop_meditation: StopMeditationUseCase  # the timer's Stop button
    # What the bot does by itself
    run_meditation: RunMeditationUseCase  # guides each meditation /meditate started
    end_abandoned_meditation: EndAbandonedMeditationUseCase
    remove_unmuted_people: RemoveUnmutedPeopleUseCase  # whenever someone in voice unmutes or joins
    interrupt_meditations: InterruptMeditationsUseCase

    # --- Queries ---
    get_meditation_timer: GetMeditationTimerUseCase  # what the timer shows
