"""The meditation's format: what the guide says, in which section, and when each section starts."""

from datetime import timedelta

import pytest

from bot.core.domain.script import (
    CLOSING,
    COUNTING_AFTER,
    COUNTING_BEFORE,
    FIRST_POINT_OF_CONTACT,
    FOLLOWING_THE_BREATH,
    SECTIONS,
    RingBell,
    Say,
    section_at,
    spoken_lines,
)

BELL = "<bell>"

# The user's format, word for word. Each third of the meditation is one list.
FIRST_THIRD = [
    "Make sure you're comfortable and relaxed.",
    "Close your eyes and try to quiet your mind as best as you can.",
    BELL,
    "Remember to keep the breath natural.",
    "Not exerting any will on it whatsoever.",
    "Not making it shallower.",
    "Not making it heavier in your mind.",
    "Start making a mental count after the exhalation of the breath.",
    "Breathe in.",
    "Breathe out.",
    "Count one.",
    "Breathe in.",
    "Breathe out.",
    "Count two.",
    "Breathe in.",
    "Breathe out.",
    "Count three.",
    "Follow the structure until you reach ten and then start again.",
]
SECOND_THIRD = [
    BELL,
    "We're now going to move into the second section of the practice.",
    "We are only going to modify our actions very slightly just to keep our minds focused going forward.",
    "We're going to count before our breath.",
    "Count one.",
    "Breathe in.",
    "Breathe out.",
    "Count two.",
    "Breathe in.",
    "Breathe out.",
    "Count three.",
    "Breathe in.",
    "Breathe out.",
    "And so on.",
    "Until ten.",
    "And then start again at one.",
    "Moving into the third section of the practice, we're going to leave the counting "
    "and stay focused simply on the breath as it moves in and out.",
    "Maintain a natural breath, neither trying to make it faster or slower.",
    "Heavier or shallower.",
    "Breathing in.",
    "Breathing out.",
    "Breathing in.",
    "Breathing out.",
    "Breathing in.",
    "Breathing out.",
]
LAST_THIRD = [
    BELL,
    "Let us start the final section of our breathing meditation going forward.",
    "Are you going to pay attention to where the breath first makes contact with the body?",
    "Perhaps this could be at the entrance of the nostril, at the edge, or perhaps just inside of the nostril.",
    "Maybe just at the top of the upper lip, below the nose.",
    "If breathing through the mouth, it could be found at the inner part of the lips.",
    "Take a moment and search for the place where you feel the sensation of the breath.",
    "First, make contact with the body.",
    "Don't follow the breath throughout the body.",
    "Just remain focused at the point of initial contact.",
    "Remain working with a natural breath, an effortless breath.",
    "Focusing on its first point of contact as you breathe in.",
    "Focusing on its first point of contact as you breathe out.",
    "There will always be background chatter in your head.",
    "The goal is to keep the main portion of your focus on the sensation of the breath "
    "as it makes contact with the body.",
    "When you find your focus has moved away from the breath, gently bring it back.",
    "Focusing on its first point of contact as you breathe in.",
    "Focusing on its first point of contact as you breathe out.",
    "We've now reached the end of the meditation.",
    "Take a moment to sit in stillness and let your focus move to wherever it wants.",
    "Take a moment to take note of your feelings and the state of your mind.",
    "Open your eyes and try to maintain some of the calm and focus that you've achieved "
    "as you get on with your daily activities.",
]


def script(*sections) -> list[str]:
    return [step.text if isinstance(step, Say) else BELL for s in sections for step in s.steps]


def test_the_guide_says_the_users_words_in_order():
    assert script(*SECTIONS) == FIRST_THIRD + SECOND_THIRD + LAST_THIRD


def test_each_third_holds_its_part_of_the_script():
    assert script(COUNTING_AFTER) == FIRST_THIRD
    assert script(COUNTING_BEFORE, FOLLOWING_THE_BREATH) == SECOND_THIRD
    assert script(FIRST_POINT_OF_CONTACT, CLOSING) == LAST_THIRD


def test_the_bell_rings_after_the_welcome_and_at_the_start_of_the_second_and_last_thirds():
    assert isinstance(COUNTING_AFTER.steps[2], RingBell)
    assert isinstance(COUNTING_BEFORE.steps[0], RingBell)
    assert isinstance(FIRST_POINT_OF_CONTACT.steps[0], RingBell)
    assert script(*SECTIONS).count(BELL) == 3


@pytest.mark.parametrize(
    ("minutes", "starts"),
    [
        (20, ["0:00", "6:40", "10:00", "13:20", "18:45"]),
        (30, ["0:00", "10:00", "15:00", "20:00", "28:45"]),
        (45, ["0:00", "15:00", "22:30", "30:00", "43:45"]),
        (60, ["0:00", "20:00", "30:00", "40:00", "58:45"]),
    ],
)
def test_sections_start_at_a_third_half_two_thirds_and_just_before_the_end(minutes, starts):
    def clock(time: timedelta) -> str:
        return "%d:%02d" % divmod(int(time.total_seconds()), 60)

    duration = timedelta(minutes=minutes)
    assert [clock(section.starts_after(duration)) for section in SECTIONS] == starts


def test_section_at_tells_which_section_is_under_way():
    duration = timedelta(minutes=30)
    assert section_at(timedelta(seconds=-1), duration) is None
    assert section_at(timedelta(0), duration) is COUNTING_AFTER
    assert section_at(timedelta(minutes=10) - timedelta(seconds=1), duration) is COUNTING_AFTER
    assert section_at(timedelta(minutes=10), duration) is COUNTING_BEFORE
    assert section_at(timedelta(minutes=15), duration) is FOLLOWING_THE_BREATH
    assert section_at(timedelta(minutes=20), duration) is FIRST_POINT_OF_CONTACT
    assert section_at(timedelta(minutes=29), duration) is CLOSING
    assert section_at(timedelta(minutes=31), duration) is CLOSING


def test_spoken_lines_lists_each_line_once():
    lines = spoken_lines()
    assert len(lines) == len(set(lines))
    assert set(lines) == {line for line in FIRST_THIRD + SECOND_THIRD + LAST_THIRD if line != BELL}
