"""A vision model as the judge of a critique packet, for the eval suite. Each call costs money.

Needs the optional extra ``judge`` and credentials for the Anthropic API. A verdict does not have to
come from here: any agent can look at a packet, and
:func:`~oblique.toolkit.critique.median_verdict` takes the median of what several of them say.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError

if TYPE_CHECKING:
    from oblique.toolkit.critique import CritiquePacket

MODEL_VARIABLE = "OBLIQUE_JUDGE_MODEL"
DEFAULT_MODEL = "claude-opus-5-6"
VERDICTS = 3
_MAX_TOKENS = 16000
_SIGN_IN = "Run 'ant auth login' or set ANTHROPIC_API_KEY, or judge the packet yourself and store it with --record."


def judge(packet: CritiquePacket, model: str | None = None) -> dict[str, Any]:
    """Send the packet's images and rubric to a vision model three times and return the median verdict.

    The model is *model*, else ``$OBLIQUE_JUDGE_MODEL``, else ``claude-opus-5-6``.
    """
    try:
        import anthropic
    except ImportError as exc:
        raise ObliqueError(
            "MISSING_DEPENDENCY",
            f"judge() needs the anthropic package: {exc}",
            "Install it with: pip install 'oblique[judge]' (from a source checkout: pip install -e '.[judge]')",
        ) from exc
    from oblique.toolkit.critique import median_verdict

    model = model or os.environ.get(MODEL_VARIABLE) or DEFAULT_MODEL
    content = _content(packet)
    try:
        client = anthropic.Anthropic()
        return median_verdict([_ask(client, model, content, packet.verdict_schema) for _ in range(VERDICTS)])
    except (anthropic.AuthenticationError, anthropic.CredentialsError) as exc:
        raise ObliqueError(
            "JUDGE_FAILED", f"The Anthropic API did not accept the credentials: {exc}", _SIGN_IN
        ) from exc
    except anthropic.APIConnectionError as exc:
        raise ObliqueError("JUDGE_FAILED", f"The Anthropic API cannot be reached: {exc}", "Try again.") from exc
    except anthropic.AnthropicError as exc:
        hint = f"Check the model '{model}' and the account."
        raise ObliqueError("JUDGE_FAILED", f"The Anthropic API refused the request: {exc}", hint) from exc
    except TypeError as exc:
        if "authentication" not in str(exc):  # how the SDK reports that it found no credentials
            raise
        raise ObliqueError("JUDGE_FAILED", "There are no credentials for the Anthropic API.", _SIGN_IN) from exc


def _content(packet: CritiquePacket) -> list[dict[str, Any]]:
    """The images, each under its name, then the rubric. The numbers stay out: the judge scores what it sees."""
    content: list[dict[str, Any]] = []
    images = [("Contact sheet", packet.sheet_path)]
    images += [(f"Burst {number}", path) for number, path in enumerate(packet.burst_paths, start=1)]
    for name, path in images:
        try:
            data = base64.standard_b64encode(Path(path).read_bytes()).decode("ascii")
        except OSError as exc:
            hint = "Run critique again."
            raise ObliqueError("IO_ERROR", f"Cannot read the packet's image '{path}': {exc.strerror}.", hint) from exc
        source = {"type": "base64", "media_type": "image/png", "data": data}
        content += [{"type": "text", "text": f"{name}:"}, {"type": "image", "source": source}]
    text = f"{packet.rubric}\nLook at every image above, then score the patch by this rubric."
    return [*content, {"type": "text", "text": text}]


def _ask(client: Any, model: str, content: list[dict[str, Any]], schema: dict[str, Any]) -> dict[str, Any]:
    from oblique.toolkit.critique import check_verdict

    response = client.messages.create(
        model=model,
        max_tokens=_MAX_TOKENS,
        cache_control={"type": "ephemeral"},  # the second and third verdict read the same images
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": content}],
    )
    text = next((block.text for block in reversed(response.content) if block.type == "text"), "")
    if response.stop_reason != "end_turn":
        raise ObliqueError("JUDGE_FAILED", f"The model stopped with '{response.stop_reason}' and no verdict.", "Retry.")
    try:
        return check_verdict(json.loads(text))
    except ValueError as exc:
        raise ObliqueError("JUDGE_FAILED", f"The model's verdict is not JSON: {exc}", "Try again.") from exc
