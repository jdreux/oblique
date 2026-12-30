"""Puts the docs that Oblique reads at run time into the wheel; everything else is in pyproject.toml."""

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

# Read through oblique.core.paths.bundled_doc. MANIFEST.in lists the same files for the sdist.
RUNTIME_DOCS = ("agent-guide.md", "building-together.md", "look/rubric.md", "catalog")


class BuildWithDocs(build_py):
    """An editable install reads docs/ in place, so only a real build copies them."""

    def run(self) -> None:
        super().run()
        if self.editable_mode:
            return
        for name in RUNTIME_DOCS:
            source, target = Path("docs", name), Path(self.build_lib, "oblique", "docs", name)
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target, dirs_exist_ok=True)
            else:
                shutil.copy2(source, target)


setup(cmdclass={"build_py": BuildWithDocs})
