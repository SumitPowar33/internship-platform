"""Turn a repository's file list into a simple architecture model: layers and how they connect.

Rule-based (no AI and no file contents), so it is free, fast and explainable. Layers follow the
Concept Lab's JWT and RAG models: pages -> API -> logic -> data, with tests and infrastructure
beside them.
"""

import re
from collections import defaultdict

LAYERS = [
    ("ui", "Pages and UI", "What the user sees and clicks"),
    ("api", "API and routes", "Receives requests and sends responses"),
    ("logic", "Logic and services", "The rules of the app"),
    ("data", "Data and models", "Tables, schemas and stored data"),
    ("analysis", "Notebooks and analysis", "Data exploration and models"),
    ("tests", "Tests", "Checks that the code works"),
    ("infra", "Build and deploy", "Containers, CI and servers"),
]
FLOW = [("ui", "api"), ("api", "logic"), ("logic", "data"), ("api", "data"), ("analysis", "data")]
MAX_FILES_SHOWN = 6

RULES: list[tuple[str, re.Pattern]] = [
    ("tests", re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$", re.I)),
    ("infra", re.compile(r"(^|/)(dockerfile[^/]*|docker-compose[^/]*\.ya?ml|makefile|procfile|jenkinsfile|caddyfile|nginx\.conf)$"
                         r"|^\.github/workflows/|(^|/)(k8s|kubernetes|helm|terraform|infra|deploy)/|\.tf$", re.I)),
    ("analysis", re.compile(r"\.(ipynb|r|rmd)$", re.I)),
    ("logic", re.compile(r"(^|/)(services?|lib|utils?|core|helpers|domain|usecases)/[^/]+\.\w+$", re.I)),
    ("data", re.compile(r"(^|/)(models?|schemas?|entities|migrations|alembic|prisma|db|database|sql)/|\.sql$|(^|/)(models?|schema)\.(py|js|ts)$"
                        r"|\.prisma$", re.I)),
    ("api", re.compile(r"(^|/)(routes?|routers?|controllers?|api|endpoints|handlers|views)/|(^|/)(urls|views|app|main|server|index)\.(py|js|ts)$", re.I)),
    ("ui", re.compile(r"\.(html|css|scss|jsx|tsx|vue|svelte)$|(^|/)(pages|components|templates|static|public|ui|screens)/", re.I)),
    ("logic", re.compile(r"\.(py|js|ts|java|go|rb|php|cs|kt|rs|dart|scala|c|cpp)$", re.I)),
]

STACK_HINTS = [
    (re.compile(r"(^|/)requirements\.txt$|(^|/)pyproject\.toml$|\.py$", re.I), "Python"),
    (re.compile(r"(^|/)package\.json$", re.I), "Node.js"),
    (re.compile(r"\.tsx?$", re.I), "TypeScript"),
    (re.compile(r"\.(jsx|tsx)$", re.I), "React"),
    (re.compile(r"(^|/)manage\.py$", re.I), "Django"),
    (re.compile(r"\.java$", re.I), "Java"),
    (re.compile(r"\.go$", re.I), "Go"),
    (re.compile(r"\.sql$|(^|/)(migrations|alembic)/", re.I), "SQL database"),
    (re.compile(r"(^|/)dockerfile", re.I), "Docker"),
    (re.compile(r"^\.github/workflows/", re.I), "GitHub Actions"),
    (re.compile(r"\.ipynb$", re.I), "Jupyter"),
]


def classify(path: str) -> str | None:
    for layer, rule in RULES:
        if rule.search(path):
            return layer
    return None


def build_model(paths: list[str]) -> dict:
    by_layer: dict[str, list[str]] = defaultdict(list)
    for p in paths:
        layer = classify(p)
        if layer:
            by_layer[layer].append(p)
    layers = [
        {"key": key, "title": title, "what": what, "count": len(by_layer[key]),
         "files": sorted(by_layer[key], key=lambda x: (x.count("/"), x))[:MAX_FILES_SHOWN]}
        for key, title, what in LAYERS if by_layer[key]
    ]
    present = {layer["key"] for layer in layers}
    links = [{"from": a, "to": b} for a, b in FLOW if a in present and b in present]
    for side in ("tests", "infra"):
        if side in present:
            links += [{"from": side, "to": layer["key"]} for layer in layers if layer["key"] not in ("tests", "infra")][:3]
    stack = []
    for rule, name in STACK_HINTS:
        if name not in stack and any(rule.search(p) for p in paths):
            stack.append(name)
    return {"layers": layers, "links": links, "stack": stack[:8], "files": len(paths)}
