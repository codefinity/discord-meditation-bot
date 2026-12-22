"""make_audio.py's voice options, and where the bot looks for its sounds."""

import pytest

from main import DEFAULT_AUDIO_FOLDER, load_audio_folder
from make_audio import parse_pitch, parse_rate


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


def test_the_sounds_are_in_the_audio_folder_beside_the_code_wherever_the_bot_is_started(monkeypatch, tmp_path):
    monkeypatch.delenv("AUDIO_FOLDER", raising=False)
    monkeypatch.chdir(tmp_path)

    assert load_audio_folder() == DEFAULT_AUDIO_FOLDER
    assert (DEFAULT_AUDIO_FOLDER / "bell.mp3").is_file()


def test_audio_folder_chooses_another_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("AUDIO_FOLDER", str(tmp_path))

    assert load_audio_folder() == tmp_path
