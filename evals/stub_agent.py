"""A stand-in for an agent in dry runs: it copies an existing patch into the brief's patch folder.

    python evals/stub_agent.py <prompt file>     # run by evals/run.py, in the brief's worktree

It takes the cookbook recipe nearest to the brief if the worktree has it, else a reference patch.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

# brief -> (recipe in projects/cookbook, patch to fall back to)
CHOICES = {
    "mono_grid": ("safe_flash", "tests/reference_patches/ref_shapes.py"),
    "warm_slow": ("beatless", "tests/reference_patches/ref_generative.py"),
    "hard_fast": ("kick_pulse", "tests/reference_patches/ref_chain.py"),
    "broken_signal": ("echo_hits", "tests/reference_patches/ref_nested.py"),
    "organic": ("energy_flow", "tests/reference_patches/ref_audio.py"),
    "geometric": ("kaleido_media", "tests/reference_patches/ref_symmetry.py"),
    "two_scenes": ("two_scenes", "projects/umbra/patch.py"),
    "line_field": ("tunnel", "tests/reference_patches/ref_feedback.py"),
    "one_accent": ("finish", "tests/reference_patches/ref_palette.py"),
    "long_echoes": ("spectrum", "tests/reference_patches/ref_shared.py"),
}


def main(prompt: str) -> int:
    found = re.search(r"projects/eval_(\w+)/patch\.py", Path(prompt).read_text(encoding="utf-8"))
    if found is None:
        print("The prompt names no patch.", file=sys.stderr)
        return 1
    name = found.group(1)
    recipe, fallback = CHOICES[name]
    target = Path(f"projects/eval_{name}")
    source = Path("projects/cookbook") / recipe
    if (source / "patch.py").is_file():
        shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        source = Path(fallback)
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, target / "patch.py")
    print(f"Copied {source} to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
