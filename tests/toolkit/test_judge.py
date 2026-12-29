"""``judge``: what it sends and how it reads the answers, with a stand-in for the Anthropic package."""

import base64
import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from oblique.core.errors import ObliqueError
from oblique.toolkit import judge
from oblique.toolkit.critique import CRITERIA, VERDICT_SCHEMA, CritiquePacket
from oblique.toolkit.results import ImagePath


def answer(score: int, stop: str = "end_turn") -> SimpleNamespace:
    verdict = {"scores": dict.fromkeys(CRITERIA, score), "overall": f"A {score}.", "top_fixes": []}
    blocks = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=json.dumps(verdict))]
    return SimpleNamespace(content=blocks, stop_reason=stop)


@pytest.fixture
def api(monkeypatch) -> SimpleNamespace:
    """A stand-in ``anthropic``. ``answers`` are given in turn, and an exception is raised; ``requests`` were sent."""
    state = SimpleNamespace(answers=[], requests=[], module=ModuleType("anthropic"))

    def create(**request):
        state.requests.append(request)
        found = state.answers[len(state.requests) - 1]
        if isinstance(found, Exception):
            raise found
        return found

    base = type("AnthropicError", (Exception,), {})
    state.module.AnthropicError = base
    for name in ("AuthenticationError", "CredentialsError", "APIConnectionError", "RateLimitError"):
        setattr(state.module, name, type(name, (base,), {}))
    state.module.Anthropic = lambda: SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setitem(sys.modules, "anthropic", state.module)
    monkeypatch.delenv("OBLIQUE_JUDGE_MODEL", raising=False)
    return state


@pytest.fixture
def packet(tmp_path) -> CritiquePacket:
    paths = []
    for name in ("sheet", "burst_0", "burst_1"):
        (tmp_path / f"{name}.png").write_bytes(name.encode())
        paths.append(ImagePath(tmp_path / f"{name}.png"))
    return CritiquePacket(
        patch="secret_name",
        patch_hash="",
        audio="test:groove",
        start=0.0,
        duration=8.0,
        values={},
        sheet_path=paths[0],
        burst_paths=paths[1:],
        packet_path="",
        hard_checks=[],
        metrics={},
        rubric="THE RUBRIC",
        verdict_schema=VERDICT_SCHEMA,
    )


def test_the_median_of_three_verdicts(api, packet):
    api.answers = [answer(5), answer(2), answer(3)]

    verdict = judge(packet)

    assert set(verdict["scores"].values()) == {3} and verdict["overall"] == "A 3."
    assert len(api.requests) == 3


def test_the_request_holds_the_images_the_rubric_and_the_schema(api, packet):
    api.answers = [answer(3)] * 3

    judge(packet)

    request = api.requests[0]
    content = request["messages"][0]["content"]
    images = [block["source"] for block in content if block["type"] == "image"]
    assert [base64.b64decode(source["data"]) for source in images] == [b"sheet", b"burst_0", b"burst_1"]
    assert {(source["type"], source["media_type"]) for source in images} == {("base64", "image/png")}
    text = "\n".join(block["text"] for block in content if block["type"] == "text")
    assert "THE RUBRIC" in text and "secret_name" not in text
    assert request["output_config"]["format"] == {"type": "json_schema", "schema": VERDICT_SCHEMA}


def test_where_the_model_comes_from(api, packet, monkeypatch):
    api.answers = [answer(3)] * 9

    judge(packet)
    monkeypatch.setenv("OBLIQUE_JUDGE_MODEL", "from-env")
    judge(packet)
    judge(packet, model="given")

    assert [request["model"] for request in api.requests[::3]] == ["claude-opus-5-6", "from-env", "given"]


def failure(packet) -> ObliqueError:
    with pytest.raises(ObliqueError) as caught:
        judge(packet)
    return caught.value


def test_without_the_extra_it_says_how_to_install_it(packet, monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", None)  # importing it raises ImportError

    err = failure(packet)

    assert err.code == "MISSING_DEPENDENCY" and "[judge]" in err.hint


@pytest.mark.parametrize("kind", ["missing", "AuthenticationError", "CredentialsError"])
def test_without_a_key_it_says_so(kind, api, packet):
    error = TypeError('"Could not resolve authentication method."')
    api.answers = [error if kind == "missing" else getattr(api.module, kind)("no")]

    err = failure(packet)

    assert err.code == "JUDGE_FAILED" and "credentials" in err.message and "ANTHROPIC_API_KEY" in err.hint


@pytest.mark.parametrize("kind", ["APIConnectionError", "RateLimitError"])
def test_a_failed_request(kind, api, packet):
    api.answers = [answer(3), getattr(api.module, kind)("too many")]

    err = failure(packet)

    assert err.code == "JUDGE_FAILED" and "too many" in err.message


def test_an_answer_that_is_no_verdict(api, packet):
    api.answers = [answer(3, stop="refusal")]
    assert "refusal" in failure(packet).message

    api.requests.clear()
    api.answers = [answer(6)]
    assert failure(packet).code == "VERDICT_INVALID"


def test_a_bug_is_not_reported_as_a_missing_key(api, packet):
    api.answers = [TypeError("something else")]
    with pytest.raises(TypeError):
        judge(packet)
