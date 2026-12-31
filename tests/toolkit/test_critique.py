"""``oblique critique``: the pictures and the fault checks."""

import json
from pathlib import Path

import pytest
from PIL import Image

from oblique.core.errors import ObliqueError
from oblique.toolkit import contact_sheet, critique
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[2]
UMBRA = "projects.umbra.patch"
UGLY = str(ROOT / "tests/check_fixtures/ugly.py")
SILENT = str(ROOT / "tests/reference_patches/ref_generative.py")
AUDIO = str(ROOT / "tests/reference_patches/ref_audio.py")
SMALL = {"width": 64, "height": 36}
CODES = [
    "TRUE_BLACK",
    "HIGHLIGHT_CLIP",
    "HUE_FAMILIES",
    "FLASH_RATE",
    "AUDIO_LINK",
    "SECTION_CONTRAST",
    "DEAD_AREA",
]


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.fixture
def workdir(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def statuses(packet) -> dict[str, str]:
    return {check.code: check.status for check in packet.hard_checks}


@pytest.mark.extended
def test_a_packet_for_umbra(require_gpu, workdir):
    packet = critique(patch=UMBRA, out_dir="packet", **SMALL)

    assert Image.open(packet.sheet_path).size == (1536, 672)
    assert [Image.open(path).size for path in packet.burst_paths] == [(1536, 432)] * 2
    assert [check.code for check in packet.hard_checks] == CODES
    assert statuses(packet)["SECTION_CONTRAST"] == "pass"
    assert packet.metrics["kicks"] == 64 and packet.metrics["mean_motion"] > 0
    assert json.loads(Path(packet.packet_path).read_text()) == packet.to_dict()
    assert packet.exit_code == 0
    # The sheet is the one that contact_sheet makes.
    plain = contact_sheet(patch=UMBRA, audio="test:groove", out_dir="plain", **SMALL)
    assert Path(plain.path).read_bytes() == Path(packet.sheet_path).read_bytes()


def test_the_ugly_patch_fails_what_it_should(require_gpu, workdir):
    packet = critique(patch=UGLY, **SMALL)

    failed = {code for code, status in statuses(packet).items() if status == "fail"}
    assert failed == {"TRUE_BLACK", "HIGHLIGHT_CLIP", "AUDIO_LINK"}


def test_an_ambient_patch_has_bursts_and_no_audio_checks(require_gpu, workdir):
    packet = critique(patch=SILENT, duration=2.0, **SMALL)

    found = statuses(packet)
    assert found["AUDIO_LINK"] == found["SECTION_CONTRAST"] == "not_applicable"
    assert "not_applicable" not in {found[code] for code in CODES if code not in ("AUDIO_LINK", "SECTION_CONTRAST")}
    assert packet.audio == "none" and len(packet.burst_paths) == 2


@pytest.mark.extended
def test_sections_are_judged_on_the_groove_whatever_was_heard(require_gpu, workdir):
    whole = critique(patch=AUDIO, **SMALL)
    short = critique(patch=AUDIO, audio="test:silence", duration=1.0, **SMALL)

    contrast = {check.code: check for check in short.hard_checks}
    assert contrast["AUDIO_LINK"].status == "not_applicable"  # there is nothing in silence to follow
    assert contrast["SECTION_CONTRAST"].status == statuses(whole)["SECTION_CONTRAST"]
    assert contrast["SECTION_CONTRAST"].value is not None


@pytest.mark.parametrize("arguments", [{"fps": 0}, {"duration": 0.0}, {"start": -1.0}], ids=str)
def test_bad_values_are_usage_errors(arguments):
    with pytest.raises(ObliqueError) as caught:
        critique(patch=UMBRA, **arguments)
    assert caught.value.code == "USAGE_ERROR"
