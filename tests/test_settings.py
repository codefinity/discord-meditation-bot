"""Reading the voice settings from .env."""

import pytest

from main import parse_pitch, parse_rate


@pytest.mark.parametrize(("raw", "expected"), [("-15%", "-15%"), (" +5% ", "+5%"), ("+0%", "+0%")])
def test_parses_a_rate(raw, expected):
    assert parse_rate(raw) == expected


@pytest.mark.parametrize("raw", ["15%", "-15", "slow", "-15 %", "-1500%"])
def test_refuses_a_rate_edge_tts_would_reject(raw):
    with pytest.raises(ValueError):
        parse_rate(raw)


@pytest.mark.parametrize(("raw", "expected"), [("-2Hz", "-2Hz"), ("+10Hz", "+10Hz")])
def test_parses_a_pitch(raw, expected):
    assert parse_pitch(raw) == expected


@pytest.mark.parametrize("raw", ["2Hz", "-2hz", "-2", "low"])
def test_refuses_a_pitch_edge_tts_would_reject(raw):
    with pytest.raises(ValueError):
        parse_pitch(raw)
