"""LLM and embedding providers behind one small interface.

Every AI call in the app goes through `get_llm()` / `get_embedder()`. The default is `mock`:
free, offline and deterministic, so tests and CI never call a paid API.
Switch with AI_PROVIDER / EMBEDDING_PROVIDER (ollama | anthropic | openai) once Sumit approves.
"""

import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import get_settings

TIMEOUT = httpx.Timeout(60.0, connect=10.0)


@dataclass
class ChatMessage:
    role: str  # "user" | "assistant"
    content: str


class LLMProvider(Protocol):
    name: str

    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 700) -> str: ...


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class AIProviderError(RuntimeError):
    """The AI service failed or returned something unusable."""


# ---------------------------------------------------------------- mock (default)

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


class MockEmbedder:
    """Bag-of-words hashing: texts that share words get similar vectors. Free and deterministic."""

    name = "mock"

    def __init__(self, dim: int):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            v = [0.0] * self.dim
            for tok in _tokens(text):
                h = int.from_bytes(hashlib.sha256(tok.encode()).digest()[:8], "big")
                v[h % self.dim] += 1.0 if (h >> 63) == 0 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


class MockLLM:
    """Rule-based stand-in for a real model. Shapes its reply from the prompt it is given."""

    name = "mock"

    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 700) -> str:
        last = messages[-1].content if messages else ""
        if "TASK: QUESTION_DRAFTS" in system:
            count = int(re.search(r"COUNT: (\d+)", system).group(1))
            topic = re.search(r"TRACK: (.+)", system).group(1).strip()
            return json.dumps([
                {
                    "text": f"Draft question {i + 1} about {topic}: which statement is true?",
                    "options": [f"Option A{i}", f"Option B{i}", f"Option C{i}", f"Option D{i}"],
                    "correct_index": i % 4,
                    "difficulty": 1 + i % 3,
                }
                for i in range(count)
            ])
        if "TASK: ADAPT_TASK" in system:
            title = re.search(r"Title: (.+)", last)
            skill = re.search(r'<source title="Weak skill">\s*(.+?)\s*</source>', last, re.S)
            hand_in = re.search(r"Hand in: (.+)", last)
            name, focus = (title.group(1).strip() if title else "This week's task"), (skill.group(1).strip() if skill else "the weak skill")
            return json.dumps({
                "title": f"{name} (focus: {focus})",
                "brief": f"Build the same project, with extra practice in {focus.lower()}: add one more feature that uses it "
                         f"and explain your choice in the README.",
                "deliverables": (hand_in.group(1).strip() if hand_in else "GitHub link") + f"; a README section on {focus.lower()}",
            })
        if "TASK: PORTFOLIO_QA" in system:
            q = re.search(r"Recruiter question:\s*(.+)", last, re.S)
            question = q.group(1).strip().lower() if q else ""
            if re.search(r"\b(phone|email|address|age|born|salary|caste|religion|married|contact)\b", question):
                return "I can only answer questions about this student's verified project work."
            blocks = re.findall(r'<source id="(P\d+)" title="([^"]*)">\s*(.*?)\s*</source>', last, flags=re.S)
            words = {w for w in re.findall(r"[a-z]{3,}", question)} - {"the", "and", "did", "does", "has", "with", "what", "how"}
            ranked = sorted(blocks, key=lambda b: -len(words & set(re.findall(r"[a-z]{3,}", b[2].lower()))))
            hits = [b for b in ranked if words & set(re.findall(r"[a-z]{3,}", b[2].lower()))][:2]
            if not hits:
                return "The verified work on this portfolio does not show that."
            return " ".join(f"{title} shows this [{pid}]." for pid, title, _ in hits)
        if "TASK: SPRINT_TICKETS" in system:
            title = (re.search(r"Task: (.+)", last) or re.search(r"(.+)", "the project")).group(1).strip()
            hand_in = re.search(r"Hand in: (.+)", last)
            parts = [p.strip(" .") for p in re.split(r"[,;.]", hand_in.group(1)) if len(p.strip(" .")) > 3] if hand_in else []
            tickets = [{"title": "Set up the repo: README, .gitignore, branch protection on main",
                        "body": "Done when: main needs a reviewed pull request; README says how to run the project."}]
            tickets += [{"title": f"Build: {p[:110]}", "body": f"Part of \"{title}\". Done when it works and has a test."}
                        for p in parts[:4]]
            tickets.append({"title": "Write tests and a short demo section in the README",
                            "body": "Done when: tests pass on a fresh clone and the README shows how to demo it."})
            return json.dumps(tickets)
        if "TASK: VIVA_QUESTIONS" in system:
            blocks = re.findall(r'<source title="([^"]*)">\s*(.*?)\s*</source>', last, flags=re.S)
            questions = []
            for title, code in blocks:
                name = re.search(r"(?:def|class|function)\s+([A-Za-z_]\w*)|const\s+([A-Za-z_]\w*)\s*=", code)
                target = next((g for g in (name.groups() if name else ()) if g), None)
                where = title.split(" · ", 1)[-1]
                questions.append(
                    f"In {where}, explain step by step what `{target}` does and what happens if its input is empty or wrong."
                    if target else f"In {where}, explain what these lines do and why you wrote them this way."
                )
            return json.dumps(questions)
        if "TASK: VIVA_PROJECT_QUESTIONS" in system:
            task = re.search(r"Task: (.+)", last)
            name = task.group(1).strip() if task else "this project"
            return json.dumps([
                f"In \"{name}\", which part was hardest to build, and how does it work?",
                f"What is one choice you made in \"{name}\" that you would change now, and why?",
                "How did you test it, and what result told you it was working?",
            ])
        if "TASK: VIVA_GRADE" in system:
            pairs = dict(re.findall(r'<source title="(Snippet \d+|Answer \d+)">\s*(.*?)\s*</source>', last, flags=re.S))
            scores, notes = [], []
            for i in range(1, 20):
                code, answer = pairs.get(f"Snippet {i}"), pairs.get(f"Answer {i}")
                if code is None:
                    break
                ids = {w.lower() for w in re.findall(r"[A-Za-z_]\w{2,}", code)} - {"def", "return", "self", "the", "and", "for"}
                words = re.findall(r"[A-Za-z_]\w*", answer or "")
                overlap = len(ids & {w.lower() for w in words}) / max(1, min(len(ids), 6))
                length = min(len(words) / 25, 1.0)
                score = round(10 * (0.6 * min(overlap, 1.0) + 0.4 * length))
                scores.append(score)
                notes.append(f"Answer {i}: " + ("clear and specific." if score >= 7 else
                                                 "partly explained; ask a follow-up." if score >= 4 else
                                                 "does not explain the code; ask the student to walk through it live."))
            total = round(sum(scores) / len(scores)) if scores else 0
            return json.dumps({"score": total, "feedback": " ".join(notes)})
        if "TASK: FEEDBACK_DRAFT" in system:
            return (
                "Draft feedback (edit before sending):\n"
                "- What works: the project is submitted with a link and notes.\n"
                "- To improve: check the README explains how to run it, and add tests for edge cases.\n"
                "- Next step: compare your work with this week's deliverables list."
            )
        sources = re.findall(r'<source title="([^"]*)">\s*(.*?)\s*</source>', last, flags=re.S)
        if not sources:
            return "I could not find this in your course notes. Try asking your mentor, or rephrase the question."
        title, text = sources[0]
        snippet = " ".join(text.split()[:40])
        return f"From your course notes ({title}): {snippet}"


# ---------------------------------------------------------------- real providers (not used in tests)

class OllamaLLM:
    name = "ollama"

    def __init__(self, base_url: str, model: str, client: httpx.Client | None = None):
        self.base_url, self.model = base_url.rstrip("/"), model or "llama3.1"
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 700) -> str:
        body = {
            "model": self.model,
            "stream": False,
            "options": {"num_predict": max_tokens},
            "messages": [{"role": "system", "content": system}] + [m.__dict__ for m in messages],
        }
        data = _post_json(self.client, f"{self.base_url}/api/chat", body)
        return _pick(data, "message", "content")


class AnthropicLLM:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        if not api_key:
            raise AIProviderError("ANTHROPIC_API_KEY is not set")
        self.api_key, self.model = api_key, model or "claude-haiku-5-5"
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 700) -> str:
        body = {"model": self.model, "max_tokens": max_tokens, "system": system,
                "messages": [m.__dict__ for m in messages]}
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        data = _post_json(self.client, "https://api.anthropic.com/v1/messages", body, headers)
        try:
            return "".join(part["text"] for part in data["content"] if part.get("type") == "text")
        except (KeyError, TypeError) as exc:
            raise AIProviderError("Unexpected reply from the AI service") from exc


class OpenAILLM:
    name = "openai"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        if not api_key:
            raise AIProviderError("OPENAI_API_KEY is not set")
        self.api_key, self.model = api_key, model or "gpt-4o-mini"
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 700) -> str:
        body = {"model": self.model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}] + [m.__dict__ for m in messages]}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        data = _post_json(self.client, "https://api.openai.com/v1/chat/completions", body, headers)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("Unexpected reply from the AI service") from exc


class OllamaEmbedder:
    name = "ollama"

    def __init__(self, base_url: str, model: str, dim: int, client: httpx.Client | None = None):
        self.base_url, self.model, self.dim = base_url.rstrip("/"), model or "all-minilm", dim
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def embed(self, texts: list[str]) -> list[list[float]]:
        data = _post_json(self.client, f"{self.base_url}/api/embed", {"model": self.model, "input": texts})
        return _check_dims(data.get("embeddings"), self.dim, len(texts))


class OpenAIEmbedder:
    name = "openai"

    def __init__(self, api_key: str, model: str, dim: int, client: httpx.Client | None = None):
        if not api_key:
            raise AIProviderError("OPENAI_API_KEY is not set")
        self.api_key, self.model, self.dim = api_key, model or "text-embedding-3-small", dim
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def embed(self, texts: list[str]) -> list[list[float]]:
        data = _post_json(
            self.client, "https://api.openai.com/v1/embeddings",
            {"model": self.model, "input": texts, "dimensions": self.dim},
            {"Authorization": f"Bearer {self.api_key}"},
        )
        vectors = [item.get("embedding") for item in data.get("data", [])]
        return _check_dims(vectors, self.dim, len(texts))


def _post_json(client: httpx.Client, url: str, body: dict, headers: dict | None = None) -> dict:
    try:
        r = client.post(url, json=body, headers=headers)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AIProviderError("The AI service is not available right now") from exc


def _pick(data: dict, *keys: str) -> str:
    try:
        for k in keys:
            data = data[k]
        return str(data)
    except (KeyError, TypeError) as exc:
        raise AIProviderError("Unexpected reply from the AI service") from exc


def _check_dims(vectors, dim: int, n: int) -> list[list[float]]:
    if not isinstance(vectors, list) or len(vectors) != n or any(len(v) != dim for v in vectors):
        raise AIProviderError(f"Embeddings must be {n} vectors of size {dim}; check EMBEDDING_DIM")
    return vectors


# ---------------------------------------------------------------- factories

def get_llm() -> LLMProvider:
    s = get_settings()
    if s.ai_provider == "mock":
        return MockLLM()
    if s.ai_provider == "ollama":
        return OllamaLLM(s.ollama_url, s.ai_model)
    if s.ai_provider == "anthropic":
        return AnthropicLLM(s.anthropic_api_key, s.ai_model)
    if s.ai_provider == "openai":
        return OpenAILLM(s.openai_api_key, s.ai_model)
    raise AIProviderError(f"Unknown AI_PROVIDER '{s.ai_provider}'")


def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_provider == "mock":
        return MockEmbedder(s.embedding_dim)
    if s.embedding_provider == "ollama":
        return OllamaEmbedder(s.ollama_url, s.embedding_model, s.embedding_dim)
    if s.embedding_provider == "openai":
        return OpenAIEmbedder(s.openai_api_key, s.embedding_model, s.embedding_dim)
    raise AIProviderError(f"Unknown EMBEDDING_PROVIDER '{s.embedding_provider}'")
