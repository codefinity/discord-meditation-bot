"""What the guide says during a meditation, and when.

The meditation has three parts, each a third of its length (the user's
format). The guide's words are the user's, word for word. Each part starts
with a section of guidance, followed by silence for the members to practise
until the next section:

    0       Counting after each breath   (first third; the bell rings after the welcome)
    1/3     Counting before each breath  (second third; starts with the bell)
    1/2     Following the breath         (second third, from its middle; no bell)
    2/3     The breath's first point of contact  (last third; starts with the bell)
    end - CLOSING_LEAD   Closing         (last third, so the last words end on time)

The user's format puts "Moving into the third section of the practice" in the
second third, with no bell before it. It is placed in the middle of that third,
so that counting before each breath gets some practice time too.

Within a section the steps follow one another: each line is spoken in full,
then the guide is silent for the line's pause. Only the start of each section
is tied to the clock, because how long each line takes to say depends on the
voice. The breathing cues ("Breathe in.", "Breathe out.", the counts between
breaths) are the exception: each is timed from when the guide begins it, so
they keep the pace of a natural breath whatever the voice's speed.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction

# Pauses after a line.
SENTENCE = timedelta(seconds=2)
SETTLE = timedelta(seconds=4)  # after a line that asks the members to do something
BREATH = timedelta(seconds=4)  # after a longer line about breathing in or out: time for that breath
SEARCH = timedelta(seconds=10)  # time to find where the breath touches the body
STILLNESS = timedelta(seconds=15)  # "Take a moment...", near the end
AFTER_BELL = timedelta(seconds=2)  # The bell itself rings out for about 9 seconds.
NONE = timedelta(0)

# The pace of the breathing cues: a calm, natural breath at rest (the user
# asked for the cues to match a normal breath, with 3 seconds from "Breathe in."
# to "Breathe out."). Each is the time from when the guide begins a cue until
# the next one: 3 seconds in, 2 seconds out, and 2 seconds of rest at the
# bottom of the breath, where the count goes. That is 7 seconds a breath, about
# 8.5 breaths a minute, with the out-breath and the rest together longer than
# the in-breath, as in natural breathing. Each cue takes about 1.9 seconds to
# play (the speech service ends every line with about a second of silence), so
# none can be shorter than that.
INHALE = timedelta(seconds=3)
EXHALE = timedelta(seconds=2)
REST = timedelta(seconds=2)

# How long before the end the closing words begin. They take about a minute to
# say with their pauses, so they end just before the meditation does.
CLOSING_LEAD = timedelta(seconds=75)

# Where the "following the breath" section starts: half-way through the
# meditation, which is the middle of the second third.
FOLLOWING_THE_BREATH_AT = Fraction(1, 2)


@dataclass(frozen=True)
class Say:
    """The guide speaks a line, then is silent for `pause`.

    A breathing cue also sets `lasts`: the next step starts no sooner than this
    long after the guide begins the line, however quickly the voice says it.
    """

    text: str
    pause: timedelta = SENTENCE
    lasts: timedelta | None = None

    def next_step_at(self, *, began: datetime, ended: datetime) -> datetime:
        """When the next step starts, if the guide began this line at `began` and had said it by `ended`."""
        after_pause = ended + self.pause
        return after_pause if self.lasts is None else max(after_pause, began + self.lasts)


def _cue(text: str, lasts: timedelta) -> Say:
    """A breathing cue: the next step starts `lasts` after it begins, or as soon as it is said if that is later."""
    return Say(text, NONE, lasts)


@dataclass(frozen=True)
class RingBell:
    """The bell rings out, then there is silence for `pause`."""

    pause: timedelta = AFTER_BELL

    def next_step_at(self, *, began: datetime, ended: datetime) -> datetime:
        """When the next step starts, if the bell began at `began` and had faded by `ended`."""
        return ended + self.pause


type Step = Say | RingBell


@dataclass(frozen=True)
class Section:
    """A block of guidance that starts at a fixed point of the meditation."""

    title: str
    """Shown on the timer while this section, and the practice after it, are under way."""
    steps: tuple[Step, ...]
    share: Fraction | None = None
    """Where it starts, as a share of the meditation's length."""
    before_end: timedelta | None = None
    """Or where it starts, as a time before the meditation's end."""

    def starts_after(self, duration: timedelta) -> timedelta:
        """How long after the meditation begins this section begins."""
        if self.share is not None:
            # timedelta cannot be multiplied by a Fraction; this is exact.
            return duration * self.share.numerator / self.share.denominator
        assert self.before_end is not None
        return duration - self.before_end


def _breaths(*, count_first: bool) -> tuple[Say, ...]:
    """Three guided breaths, counting one, two, three after or before each one.

    The count is said in the rest at the bottom of the breath, so each breath
    takes INHALE + EXHALE + REST whether the count comes after or before it.
    """
    steps: list[Say] = []
    for number in ("one", "two", "three"):
        breath = [_cue("Breathe in.", INHALE), _cue("Breathe out.", EXHALE)]
        count = [_cue(f"Count {number}.", REST)]
        steps += count + breath if count_first else breath + count
    return tuple(steps)


COUNTING_AFTER = Section(
    title="Counting after each breath",
    share=Fraction(0),
    steps=(
        Say("Make sure you're comfortable and relaxed.", SETTLE),
        Say("Close your eyes and try to quiet your mind as best as you can.", SETTLE),
        RingBell(),
        Say("Remember to keep the breath natural."),
        Say("Not exerting any will on it whatsoever."),
        Say("Not making it shallower."),
        Say("Not making it heavier in your mind.", SETTLE),
        Say("Start making a mental count after the exhalation of the breath.", SETTLE),
        *_breaths(count_first=False),
        Say("Follow the structure until you reach ten and then start again.", NONE),
    ),
)

COUNTING_BEFORE = Section(
    title="Counting before each breath",
    share=Fraction(1, 3),
    steps=(
        RingBell(),
        Say("We're now going to move into the second section of the practice."),
        Say(
            "We are only going to modify our actions very slightly "
            "just to keep our minds focused going forward."
        ),
        Say("We're going to count before our breath.", SETTLE),
        *_breaths(count_first=True),
        Say("And so on."),
        Say("Until ten."),
        Say("And then start again at one.", NONE),
    ),
)

FOLLOWING_THE_BREATH = Section(
    title="Following the breath",
    share=FOLLOWING_THE_BREATH_AT,
    steps=(
        Say(
            "Moving into the third section of the practice, we're going to leave the counting "
            "and stay focused simply on the breath as it moves in and out.",
            SETTLE,
        ),
        Say("Maintain a natural breath, neither trying to make it faster or slower."),
        Say("Heavier or shallower.", SETTLE),
        # No count here, so the rest follows the out-breath in silence.
        _cue("Breathing in.", INHALE),
        _cue("Breathing out.", EXHALE + REST),
        _cue("Breathing in.", INHALE),
        _cue("Breathing out.", EXHALE + REST),
        _cue("Breathing in.", INHALE),
        _cue("Breathing out.", EXHALE + REST),
    ),
)

FIRST_POINT_OF_CONTACT = Section(
    title="The breath's first point of contact",
    share=Fraction(2, 3),
    steps=(
        RingBell(),
        Say("Let us start the final section of our breathing meditation going forward."),
        Say("Are you going to pay attention to where the breath first makes contact with the body?"),
        Say(
            "Perhaps this could be at the entrance of the nostril, at the edge, "
            "or perhaps just inside of the nostril."
        ),
        Say("Maybe just at the top of the upper lip, below the nose."),
        Say("If breathing through the mouth, it could be found at the inner part of the lips."),
        Say("Take a moment and search for the place where you feel the sensation of the breath.", SEARCH),
        Say("First, make contact with the body."),
        Say("Don't follow the breath throughout the body."),
        Say("Just remain focused at the point of initial contact.", SETTLE),
        Say("Remain working with a natural breath, an effortless breath.", SETTLE),
        Say("Focusing on its first point of contact as you breathe in.", BREATH),
        Say("Focusing on its first point of contact as you breathe out.", SETTLE),
        Say("There will always be background chatter in your head."),
        Say(
            "The goal is to keep the main portion of your focus on the sensation of the breath "
            "as it makes contact with the body.",
            SETTLE,
        ),
        Say("When you find your focus has moved away from the breath, gently bring it back.", SETTLE),
        Say("Focusing on its first point of contact as you breathe in.", BREATH),
        Say("Focusing on its first point of contact as you breathe out.", NONE),
    ),
)

CLOSING = Section(
    title="Closing",
    before_end=CLOSING_LEAD,
    steps=(
        Say("We've now reached the end of the meditation.", SETTLE),
        Say("Take a moment to sit in stillness and let your focus move to wherever it wants.", STILLNESS),
        Say("Take a moment to take note of your feelings and the state of your mind.", STILLNESS),
        Say(
            "Open your eyes and try to maintain some of the calm and focus that you've achieved "
            "as you get on with your daily activities.",
            NONE,
        ),
    ),
)

SECTIONS = (COUNTING_AFTER, COUNTING_BEFORE, FOLLOWING_THE_BREATH, FIRST_POINT_OF_CONTACT, CLOSING)


def section_at(elapsed: timedelta, duration: timedelta) -> Section | None:
    """The section under way this long after the meditation began, or None before it began."""
    current = None
    for section in SECTIONS:
        if section.starts_after(duration) <= elapsed:
            current = section
    return current


def spoken_lines() -> list[str]:
    """Every line the guide says, once each, in order, so the voice can be prepared in advance."""
    lines = [step.text for section in SECTIONS for step in section.steps if isinstance(step, Say)]
    return list(dict.fromkeys(lines))
