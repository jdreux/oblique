"""Synthesised test audio."""

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from oblique.inputs.audio.testsignals import ensure_test_audio
from tests.utils.suites import core_only

_DURATIONS = {"phrases": 48.0, "click120": 10.0, "silence": 10.0, "sweep": 10.0, "groove": 24 * 4 * 60 / 126 + 1.5}


@pytest.fixture(autouse=True)
def cache_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("name", core_only(sorted(_DURATIONS), "click120", "silence", "sweep"))
def test_format_and_location(name: str, cache_dir: Path) -> None:
    path = ensure_test_audio(name)

    assert path == cache_dir / "audio" / f"{name}.wav"
    info = sf.info(path)
    assert (info.samplerate, info.channels, info.subtype) == (44_100, 2, "PCM_16")
    assert info.duration == pytest.approx(_DURATIONS[name], abs=0.001)
    assert sorted(p.name for p in path.parent.iterdir()) == [f"{name}.wav"]


@pytest.mark.parametrize("name", core_only(sorted(_DURATIONS), "click120", "silence", "sweep"))
def test_deterministic(name: str) -> None:
    path = ensure_test_audio(name)
    first = path.read_bytes()
    path.unlink()

    assert ensure_test_audio(name).read_bytes() == first


def test_cached_file_is_reused() -> None:
    path = ensure_test_audio("silence")
    path.write_bytes(b"cached")

    assert ensure_test_audio("silence").read_bytes() == b"cached"


def test_default_cache_location(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("OBLIQUE_CACHE_DIR")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    assert ensure_test_audio("silence") == tmp_path / "home/.cache/oblique/audio/silence.wav"


def test_click_every_half_second() -> None:
    data, rate = sf.read(ensure_test_audio("click120"))
    loud = np.flatnonzero(data[:, 0])
    starts = loud[np.insert(np.diff(loud) > 1, 0, True)]

    assert starts.tolist() == [i * rate // 2 for i in range(20)]
    assert len(loud) == 20 * (rate // 1000)
    assert data.max() > 0.999


def test_silence_is_zero_and_sweep_is_not() -> None:
    assert not sf.read(ensure_test_audio("silence"))[0].any()
    assert np.abs(sf.read(ensure_test_audio("sweep"))[0]).max() == pytest.approx(0.8, abs=0.01)


def test_unknown_name() -> None:
    with pytest.raises(ValueError, match="groove, phrases, click120, silence, sweep"):
        ensure_test_audio("noise")
