"""``oblique critique``: the packet, the rubric, and verdicts that are checked, stored and combined."""

import copy
import json
from pathlib import Path

import pytest
from PIL import Image

from oblique import cli
from oblique.core.errors import ObliqueError
from oblique.toolkit import contact_sheet, critique
from oblique.toolkit.critique import (
    CRITERIA,
    RUBRIC,
    VERDICT_SCHEMA,
    check_verdict,
    median_verdict,
    patch_hash,
    rate,
    read_rubric,
)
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


def verdict(*scores: int, words: str = "Fine.") -> dict:
    fix = {"criterion": "music", "observation": "Rows look alike.", "change": "Swap the scene."}
    return {"scores": dict(zip(CRITERIA, scores, strict=True)), "overall": words, "top_fixes": [fix]}


GOOD = verdict(4, 3, 4, 4, 3, 4)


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
    assert packet.rubric == read_rubric() and packet.verdict_schema == VERDICT_SCHEMA
    assert packet.patch_hash == patch_hash(UMBRA)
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


def test_the_rubric_names_every_criterion_and_hides_its_examples():
    full = (ROOT / "docs" / RUBRIC).read_text(encoding="utf-8")
    shown = read_rubric()

    for name in CRITERIA:
        section = shown.partition(f"(`{name}`)")[2].partition("\n### ")[0]
        assert "Look at:" in section and all(f"- **{score}** " in section for score in (5, 3, 1)), name
    assert "## Worked examples" in full and "Umbra" in full
    assert "Worked examples" not in shown and "Umbra" not in shown


def test_record_stores_a_valid_verdict(workdir, capsys):
    Path("verdict.json").write_text(json.dumps(GOOD))

    assert cli.main(["critique", UMBRA, "--record", "verdict.json", "--set", "grade.bloom=0.4"]) == 0

    assert "mean 3.67, good" in capsys.readouterr().out
    (stored,) = (workdir / ".oblique/critiques").iterdir()
    data = json.loads(stored.read_text())
    assert data["verdict"] == GOOD and data["values"] == {"grade.bloom": 0.4}
    assert data["patch_hash"] == patch_hash(UMBRA) and stored.name.startswith(data["patch_hash"][:12])


def test_two_verdicts_on_a_patch_are_both_kept(workdir):
    Path("verdict.json").write_text(json.dumps(GOOD))

    first, second = (critique(patch=UMBRA, record="verdict.json") for _ in range(2))

    assert first.path != second.path and first.patch_hash == second.patch_hash


def without(name: str) -> dict:
    changed = copy.deepcopy(GOOD)
    (changed if name in changed else changed["scores"]).pop(name)
    return changed


def with_score(score: object) -> dict:
    changed = copy.deepcopy(GOOD)
    changed["scores"]["music"] = score
    return changed


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        ([], "verdict is not of type object"),
        (without("overall"), "verdict.overall is missing"),
        (without("music"), "verdict.scores.music is missing"),
        (with_score(6), "verdict.scores.music is 6"),
        (with_score(0), "verdict.scores.music is 0"),
        (with_score(3.5), "verdict.scores.music is not of type integer"),
        (with_score(True), "verdict.scores.music is not of type integer"),
        ({**GOOD, "overall": " "}, "verdict.overall is empty"),
        ({**GOOD, "mean": 4}, "verdict.mean is not known"),
        ({**GOOD, "top_fixes": [{"criterion": "vibe"}]}, "verdict.top_fixes[0].criterion is 'vibe'"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_an_invalid_verdict_is_refused_and_not_stored(bad, problem, workdir, capsys):
    Path("verdict.json").write_text(json.dumps(bad))

    assert cli.main(["critique", UMBRA, "--record", "verdict.json", "--json"]) == 2

    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "VERDICT_INVALID" and problem in error["message"]
    assert not (workdir / ".oblique").exists()


def test_a_verdict_file_that_is_missing_or_not_json(workdir):
    Path("broken.json").write_text("{")

    for name, code in (("none.json", "IO_ERROR"), ("broken.json", "VERDICT_INVALID")):
        with pytest.raises(ObliqueError) as caught:
            critique(patch=UMBRA, record=name)
        assert caught.value.code == code


def test_the_schema_agrees_with_the_check():
    from jsonschema import Draft202012Validator

    Draft202012Validator.check_schema(VERDICT_SCHEMA)
    validator = Draft202012Validator(VERDICT_SCHEMA)
    assert validator.is_valid(GOOD) and check_verdict(GOOD) == GOOD
    assert not validator.is_valid(with_score(6)) and not validator.is_valid(without("music"))


@pytest.mark.parametrize(
    ("scores", "rating"),
    [
        ((4, 4, 4, 3, 3, 3), "good"),  # exactly 3.5
        ((4, 4, 3, 3, 3, 3), "not good"),
        ((5, 5, 5, 5, 5, 2), "not good"),  # one criterion under 3
        ((5, 5, 4, 4, 4, 4), "excellent"),  # 4.33
        ((5, 4, 4, 4, 4, 4), "good"),
    ],
)
def test_ratings(scores, rating):
    mean, found = rate(verdict(*scores))
    assert (mean, found) == (pytest.approx(sum(scores) / 6), rating)


def test_the_median_of_verdicts():
    low, middle, high = verdict(1, 1, 5, 3, 3, 3), verdict(3, 2, 4, 3, 3, 3, words="Nearest."), verdict(*[5] * 6)

    found = median_verdict([high, low, middle])

    assert list(found["scores"].values()) == [3, 2, 5, 3, 3, 3] and found["overall"] == "Nearest."
    assert check_verdict(found) == found
    assert median_verdict([low, high])["scores"] == low["scores"]
    with pytest.raises(ObliqueError):
        median_verdict([])
    with pytest.raises(ObliqueError):
        median_verdict([low, with_score(9)])


def test_the_hash_follows_the_patch_and_its_own_shader(workdir):
    (workdir / "part.glsl").write_text("#define LEVEL 0.5\n")
    (workdir / "own.frag").write_text(
        '#version 330 core\n#include "part.glsl"\nout vec4 c;\nvoid main() { c = vec4(LEVEL); }\n'
    )
    text = (
        "from pathlib import Path\nfrom oblique import BaseAVModule, BaseAVParams, ObliquePatch\n\n"
        "class Own(BaseAVModule):\n    frag_shader_path = str(Path(__file__).with_name('own.frag'))\n"
        "    def prepare_uniforms(self, t):\n        return {}\n\n"
        "def oblique_patch(width, height):\n    module = Own(BaseAVParams(width=width, height=height))\n"
        "    return ObliquePatch(tick_callback=lambda t: module)\n"
    )
    (workdir / "patch.py").write_text(text)
    (workdir / "unrelated.py").write_text("")
    seen = [patch_hash("patch.py")]
    (workdir / "unrelated.py").write_text("x = 1\n")
    assert patch_hash("patch.py") == seen[0]
    for name, content in (("part.glsl", "#define LEVEL 0.6\n"), ("patch.py", text + "# edited\n")):
        (workdir / name).write_text(content)
        seen.append(patch_hash("patch.py"))
    assert len(set(seen)) == 3


@pytest.mark.parametrize("arguments", [{"fps": 0}, {"duration": 0.0}, {"start": -1.0}], ids=str)
def test_bad_values_are_usage_errors(arguments):
    with pytest.raises(ObliqueError) as caught:
        critique(patch=UMBRA, **arguments)
    assert caught.value.code == "USAGE_ERROR"
