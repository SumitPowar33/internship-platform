import json
import math

import httpx
import pytest

from app.config import get_settings
from app.services.ai import providers as P


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


# ---------- mock ----------

def test_mock_embedder_is_deterministic_normalised_and_meaningful():
    e = P.MockEmbedder(384)
    a, b, c = e.embed(["JWT tokens are signed", "a signed JWT token", "pandas dataframe cleaning"])
    assert len(a) == 384 and abs(sum(x * x for x in a) - 1) < 1e-9
    assert e.embed(["JWT tokens are signed"])[0] == a
    assert cos(a, b) > cos(a, c)


def test_mock_embedder_empty_text():
    assert set(P.MockEmbedder(8).embed([""])[0]) == {0.0}


def test_mock_llm_answers_from_first_source():
    turn = '<source title="Week 5 notes">\nUse next(reader) to skip the header.\n</source>\nStudent question: how?'
    out = P.MockLLM().complete("sys", [P.ChatMessage("user", turn)])
    assert out.startswith("From your course notes (Week 5 notes)") and "next(reader)" in out


def test_mock_llm_without_sources_says_so():
    assert "could not find" in P.MockLLM().complete("sys", [P.ChatMessage("user", "hello")])


def test_mock_llm_question_drafts_are_json():
    raw = P.MockLLM().complete("TASK: QUESTION_DRAFTS\nTRACK: Python\nCOUNT: 3", [P.ChatMessage("user", "x")])
    items = json.loads(raw)
    assert len(items) == 3 and all(len(i["options"]) == 4 for i in items)


# ---------- real providers, checked with a fake transport (no network) ----------

def fake_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_anthropic_request_and_reply():
    seen = {}

    def handler(req):
        seen["url"], seen["key"], seen["body"] = str(req.url), req.headers["x-api-key"], json.loads(req.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Hello"}]})

    llm = P.AnthropicLLM("k-test", "", client=fake_client(handler))
    assert llm.complete("sys", [P.ChatMessage("user", "hi")], max_tokens=50) == "Hello"
    assert seen["url"].endswith("/v1/messages") and seen["key"] == "k-test"
    assert seen["body"]["system"] == "sys" and seen["body"]["max_tokens"] == 50


def test_openai_request_and_reply():
    def handler(req):
        body = json.loads(req.content)
        assert body["messages"][0] == {"role": "system", "content": "sys"}
        assert req.headers["authorization"] == "Bearer k-test"
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hi"}}]})

    assert P.OpenAILLM("k-test", "", client=fake_client(handler)).complete("sys", [P.ChatMessage("user", "x")]) == "Hi"


def test_ollama_llm_and_embedder():
    def handler(req):
        if req.url.path == "/api/chat":
            return httpx.Response(200, json={"message": {"content": "local"}})
        return httpx.Response(200, json={"embeddings": [[0.1] * 4, [0.2] * 4]})

    client = fake_client(handler)
    assert P.OllamaLLM("http://ollama:11434/", "", client=client).complete("s", [P.ChatMessage("user", "x")]) == "local"
    assert P.OllamaEmbedder("http://ollama:11434", "", 4, client=client).embed(["a", "b"]) == [[0.1] * 4, [0.2] * 4]


def test_openai_embedder_checks_dimensions():
    client = fake_client(lambda req: httpx.Response(200, json={"data": [{"embedding": [0.1] * 3}]}))
    with pytest.raises(P.AIProviderError, match="EMBEDDING_DIM"):
        P.OpenAIEmbedder("k", "", 4, client=client).embed(["a"])
    ok = fake_client(lambda req: httpx.Response(200, json={"data": [{"embedding": [0.1] * 4}]}))
    assert P.OpenAIEmbedder("k", "", 4, client=ok).embed(["a"]) == [[0.1] * 4]


@pytest.mark.parametrize("response", [
    httpx.Response(500, json={}),
    httpx.Response(200, content=b"not json"),
    httpx.Response(200, json={"unexpected": True}),
])
def test_provider_failures_become_ai_errors(response):
    client = fake_client(lambda req: response)
    for llm in (P.AnthropicLLM("k", "", client=client), P.OpenAILLM("k", "", client=client),
                P.OllamaLLM("http://o", "", client=client)):
        with pytest.raises(P.AIProviderError):
            llm.complete("s", [P.ChatMessage("user", "x")])


def test_missing_api_keys_fail_clearly():
    for cls in (P.AnthropicLLM, P.OpenAILLM):
        with pytest.raises(P.AIProviderError, match="not set"):
            cls("", "")
    with pytest.raises(P.AIProviderError, match="not set"):
        P.OpenAIEmbedder("", "", 4)


# ---------- factories ----------

def test_defaults_are_free_mock_providers():
    assert P.get_llm().name == "mock" and P.get_embedder().name == "mock"


@pytest.mark.parametrize("name,expected", [("ollama", "ollama"), ("anthropic", "anthropic"), ("openai", "openai")])
def test_llm_factory(monkeypatch, name, expected):
    s = get_settings()
    monkeypatch.setattr(s, "ai_provider", name)
    monkeypatch.setattr(s, "anthropic_api_key", "k")
    monkeypatch.setattr(s, "openai_api_key", "k")
    assert P.get_llm().name == expected


@pytest.mark.parametrize("name", ["ollama", "openai"])
def test_embedder_factory(monkeypatch, name):
    s = get_settings()
    monkeypatch.setattr(s, "embedding_provider", name)
    monkeypatch.setattr(s, "openai_api_key", "k")
    assert P.get_embedder().name == name


def test_unknown_providers(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_provider", "magic")
    monkeypatch.setattr(s, "embedding_provider", "magic")
    with pytest.raises(P.AIProviderError):
        P.get_llm()
    with pytest.raises(P.AIProviderError):
        P.get_embedder()
