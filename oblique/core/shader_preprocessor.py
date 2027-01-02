"""
Shader pre-processor for handling #include directives.

This module provides functionality to pre-process GLSL shaders by resolving
#include directives and handling circular dependencies.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Union

from oblique.core.errors import NotFoundError, ObliqueError
from oblique.core.paths import Stamp, file_stamp, resolve_asset_path

# Optional trailing semicolon; the trailing whitespace is consumed with the directive.
_INCLUDE = re.compile(r'#include\s+["<]([^">]+)[">]\s*;?')
# Mesa writes "0:LINE(COL): error: ...", Apple "ERROR: 0:LINE: ...".
_DRIVER_ERROR = re.compile(r"^(?:ERROR:\s*)?\d+:(\d+)(?:\(\d+\))?:\s*(.*)$", re.MULTILINE)


@dataclass
class PreprocessedShader:
    """A shader with its includes resolved.

    ``line_map[i]`` is the ``(file, line)`` that produced line ``i`` of ``source``, both counted
    from their first line (``i`` from 0, ``line`` from 1). ``files`` lists every file read, the
    shader itself first.
    """

    source: str
    line_map: List[tuple[str, int]]
    files: List[str]


class _Output:
    """Source lines under construction, each with the file line it came from."""

    def __init__(self) -> None:
        self.lines = [""]
        self.origins: List[Optional[tuple[str, int]]] = [None]

    def write(self, text: str, file: str, line: int) -> None:
        for offset, part in enumerate(text.split("\n")):
            if offset:
                self.lines.append("")
                self.origins.append(None)
            # A line made of several pieces belongs to the first that holds more than space.
            if self.origins[-1] is None or (part.strip() and not self.lines[-1].strip()):
                self.origins[-1] = (file, line + offset)
            self.lines[-1] += part


class ShaderPreprocessor:
    """
    Pre-processor for GLSL shaders that handles #include directives.

    Supports:
    - #include "path/to/file.glsl" (relative to shader directory)
    - #include <lygia/path/to/file.glsl> (from lygia library)
    - Circular dependency detection
    - Include path resolution
    """

    def __init__(
        self,
        shader_dir: Union[str, Path, None] = None,
        lygia_dir: Union[str, Path, None] = None,
    ):
        """
        Initialize the pre-processor.

        Args:
            shader_dir: Directory containing shader files
            lygia_dir: Directory containing lygia library files
        """
        shader_root = resolve_asset_path("shaders") if shader_dir is None else Path(shader_dir)
        lygia_root = resolve_asset_path("external/lygia") if lygia_dir is None else Path(lygia_dir)
        self.shader_dir = shader_root
        self.lygia_dir = lygia_root
        self._include_stack: List[str] = []
        self._seen: dict[str, Optional[Stamp]] = {}

    def preprocess_shader(
        self, shader_path: str, seen: Optional[dict[str, Optional[Stamp]]] = None
    ) -> PreprocessedShader:
        """
        Pre-process a shader file, resolving all #include directives.

        Args:
            shader_path: Path to the shader file to pre-process
            seen: Filled with every file looked for, also when this raises, as it was before it was read

        Returns:
            The source, with the file and line behind each of its lines

        Raises:
            ObliqueError: ``SHADER_NOT_FOUND``, ``SHADER_INCLUDE_MISSING`` (also a
                ``FileNotFoundError``) or ``SHADER_INCLUDE_CYCLE``
        """
        self._include_stack.clear()
        self._seen = {} if seen is None else seen
        full_path = self._resolve_path(shader_path)
        self._seen[str(full_path)] = file_stamp(full_path)
        if not full_path.exists():
            raise NotFoundError(
                "SHADER_NOT_FOUND",
                f"Shader file not found: {shader_path}",
                "Check the module's frag_shader_path.",
                details={"path": str(full_path)},
            )

        output = _Output()
        files: List[str] = []
        self._process_file(full_path, output, files)
        first = (str(full_path), 1)
        return PreprocessedShader("\n".join(output.lines), [origin or first for origin in output.origins], files)

    def _process_file(self, path: Path, output: _Output, files: List[str]) -> None:
        """Append *path* to *output*, following its includes."""
        name = str(path)
        if name in self._include_stack:
            stack = " -> ".join(self._include_stack + [name])
            raise ObliqueError(
                "SHADER_INCLUDE_CYCLE",
                f"Circular dependency detected: {stack}",
                "Remove one of these includes.",
                name,
            )

        self._include_stack.append(name)
        try:
            if name not in files:
                files.append(name)
            content = path.read_text(encoding="utf-8")
            position = 0
            for match in _INCLUDE.finditer(content):
                line = content.count("\n", 0, position) + 1
                output.write(content[position : match.start()], name, line)
                include_line = content.count("\n", 0, match.start()) + 1
                target = self._include_target(match.group(1), path.parent)
                self._seen.setdefault(str(target), file_stamp(target))
                if not target.is_file():
                    raise NotFoundError(
                        "SHADER_INCLUDE_MISSING",
                        f"Shader include '{match.group(1)}' was not found.",
                        "Paths are relative to the including file; lygia/... is the bundled library.",
                        name,
                        include_line,
                        {"path": str(target)},
                    )
                self._process_file(target, output, files)
                # A newline after each include keeps the next line separate.
                output.write("\n", name, include_line)
                position = match.end()
            output.write(content[position:], name, content.count("\n", 0, position) + 1)
        finally:
            self._include_stack.pop()

    def _include_target(self, include_path: str, base_dir: Path) -> Path:
        if include_path.startswith("lygia/"):
            return self._resolve_path(str(self.lygia_dir / include_path[6:]))
        return self._resolve_path(str(base_dir / include_path))

    def _resolve_path(self, file_path: str) -> Path:
        """
        Resolve a file path, checking both shader directory and lygia directory.

        Args:
            file_path: Path to resolve

        Returns:
            Resolved Path object
        """
        path = Path(file_path)

        # If it's already an absolute path, return as is
        if path.is_absolute():
            return path

        # Check if it's a lygia path
        if file_path.startswith("lygia/"):
            return self.lygia_dir / file_path[6:]

        # Check in shader directory
        shader_path = self.shader_dir / file_path
        if shader_path.exists():
            return shader_path

        # Check in lygia directory
        lygia_path = self.lygia_dir / file_path
        if lygia_path.exists():
            return lygia_path

        # Return the original path (will be checked for existence later)
        return path


# Global pre-processor instance
_shader_preprocessor: Optional[ShaderPreprocessor] = None


def get_shader_preprocessor() -> ShaderPreprocessor:
    """
    Get the global shader pre-processor instance.

    Returns:
        ShaderPreprocessor instance
    """
    global _shader_preprocessor
    if _shader_preprocessor is None:
        _shader_preprocessor = ShaderPreprocessor()
    return _shader_preprocessor


def preprocess_shader(shader_path: str, seen: Optional[dict[str, Optional[Stamp]]] = None) -> PreprocessedShader:
    """:meth:`ShaderPreprocessor.preprocess_shader` with the global pre-processor."""
    return get_shader_preprocessor().preprocess_shader(shader_path, seen)


def compile_error(log: str, shader: PreprocessedShader) -> ObliqueError:
    """Turn a driver's compile log into ``SHADER_COMPILE``, mapped back to the file that is wrong."""
    errors = []
    for match in _DRIVER_ERROR.finditer(log):
        number, message = int(match.group(1)), match.group(2).strip()
        if message.startswith("warning") or not 1 <= number <= len(shader.line_map):
            continue
        file, line = shader.line_map[number - 1]
        errors.append({"file": file, "line": line, "message": message.removeprefix("error: ")})

    top = shader.files[0]
    if errors:
        first = errors[0]
        file, line, reason = first["file"], first["line"], first["message"]
    else:  # a link error names no line
        file, line, reason = top, None, " ".join(log.split())
    return ObliqueError(
        "SHADER_COMPILE",
        f"Shader '{Path(top).name}' did not compile: {reason}",
        "Fix the GLSL at the line shown; details lists every error the driver reported.",
        file,
        line,
        {"shader": top, "errors": errors},
    )
