"""The reference patches must keep drawing the same picture.

After an intended change, regenerate with ``python -m oblique.testing.golden --update``.
"""

from __future__ import annotations

import importlib

import numpy as np
import pytest
from PIL import Image

NAMES = [
    "ref_audio",
    "ref_chain",
    "ref_click",
    "ref_displace",
    "ref_echo",
    "ref_feedback",
    "ref_finish",
    "ref_flow",
    "ref_generative",
    "ref_nested",
    "ref_palette",
    "ref_shapes",
    "ref_shared",
    "ref_symmetry",
]
UPDATE_COMMAND = "python -m oblique.testing.golden --update"


@pytest.fixture
def golden():
    # Imported late, so that no stubbed test can leave a fake behind in it.
    return importlib.import_module("oblique.testing.golden")


def check(golden, platform: str, name: str) -> None:
    """Render *name* and fail if any golden frame is missing or does not match."""
    folder = golden.GOLDEN_ROOT / platform
    if not folder.is_dir():
        pytest.fail(f"No golden frames for this platform at {folder}. Create them with: {UPDATE_COMMAND}")

    failed_dir = golden.GOLDEN_ROOT / "_failed"
    problems = []
    for frame, actual in golden.render_reference(name).items():
        path = golden.golden_path(platform, name, frame)
        if not path.is_file():
            problems.append(f"frame {frame}: {path} is missing")
            continue
        expected = golden.load_frame(path)
        result = golden.diff(expected, actual)
        if result.matches:
            continue
        failed_dir.mkdir(parents=True, exist_ok=True)
        actual_path = failed_dir / f"{name}_{frame}_actual.png"
        diff_path = failed_dir / f"{name}_{frame}_diff.png"
        Image.fromarray(actual).save(actual_path)
        # Amplified, so that small differences can be seen.
        delta = np.abs(actual.astype(np.int16) - expected.astype(np.int16))
        Image.fromarray(np.clip(delta * 8, 0, 255).astype(np.uint8)).save(diff_path)
        problems.append(
            f"frame {frame}: mean_abs={result.mean_abs:.2f}, pct_over={result.pct_over:.2f}%, see {diff_path}"
        )

    if problems:
        pytest.fail(
            f"{name} does not match its golden frames:\n  "
            + "\n  ".join(problems)
            + f"\nIf the change is intended, run: {UPDATE_COMMAND} {name}"
        )


def test_the_reference_patches_exist_and_are_short(golden) -> None:
    assert golden.reference_names() == NAMES
    for name in NAMES:
        assert len((golden.PATCH_DIR / f"{name}.py").read_text().splitlines()) <= 40


@pytest.mark.parametrize("name", NAMES)
def test_golden(gpu, golden, name: str) -> None:
    check(golden, golden.current_platform(), name)


def test_missing_platform_folder_names_the_update_command(golden, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(golden, "GOLDEN_ROOT", tmp_path)
    with pytest.raises(pytest.fail.Exception, match=UPDATE_COMMAND):
        check(golden, "llvmpipe", "ref_generative")


def test_mismatch_writes_the_frame_and_a_difference_image(golden, monkeypatch, tmp_path) -> None:
    black = np.zeros((golden.HEIGHT, golden.WIDTH, 3), dtype=np.uint8)
    monkeypatch.setattr(golden, "GOLDEN_ROOT", tmp_path)
    monkeypatch.setattr(golden, "render_reference", lambda name: {0: black + 40})
    (tmp_path / "llvmpipe").mkdir()
    Image.fromarray(black).save(golden.golden_path("llvmpipe", "ref_generative", 0))

    with pytest.raises(pytest.fail.Exception, match="frame 0"):
        check(golden, "llvmpipe", "ref_generative")

    assert (tmp_path / "_failed" / "ref_generative_0_actual.png").is_file()
    assert (tmp_path / "_failed" / "ref_generative_0_diff.png").is_file()


def test_diff_applies_the_shared_tolerance(golden) -> None:
    black = np.zeros((100, 100, 3), dtype=np.uint8)

    assert golden.diff(black, black + 1).matches
    assert not golden.diff(black, black + 2).matches  # mean_abs over 1.5

    few, many = black.copy(), black.copy()
    few[0, :49] = 13  # 0.49% of pixels
    many[0, :50] = 13  # 0.50%
    assert golden.diff(black, few).matches
    assert not golden.diff(black, many).matches
    assert golden.diff(black, many).pct_over == pytest.approx(0.5)
