"""Read a student's public GitHub repository for the code viva.

Safety: only https://github.com/<owner>/<repo> links are accepted, and the server only ever calls
api.github.com and raw.githubusercontent.com (never a host taken from user input), with short
timeouts, a cap on files and bytes, and no credentials. Repository content is untrusted data.
"""

import json
import random
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx

GITHUB_LINK = re.compile(r"^/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100})(?:/tree/([A-Za-z0-9._/-]{1,100}))?/?$")
CODE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".php", ".cs", ".c", ".cpp", ".kt",
    ".swift", ".rs", ".sql", ".sh", ".html", ".css", ".ipynb", ".dart", ".scala", ".r", ".vue", ".svelte",
    ".ps1", ".m", ".jl",
    # DevOps and infrastructure (DevOps & Cloud, Cybersecurity tracks)
    ".yml", ".yaml", ".tf", ".hcl", ".conf", ".nginx", ".toml", ".ini", ".j2", ".bicep", ".rules",
}
CODE_FILE_NAMES = {"dockerfile", "makefile", "jenkinsfile", "procfile", "vagrantfile", "caddyfile", "nginx.conf"}
NOT_CODE = {"package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock", ".pre-commit-config.yaml",
            "dependabot.yml", "mkdocs.yml", ".prettierrc.yaml", "pubspec.lock"}
SKIP_DIRS = ("node_modules/", "vendor/", "dist/", "build/", ".venv/", "venv/", "__pycache__/", ".git/",
             "migrations/", "test/", "tests/", "__tests__/", "coverage/", ".next/")
MAX_FILE_BYTES = 60_000
MAX_NOTEBOOK_BYTES = 2_000_000  # notebooks carry outputs and images; we keep only the code cells
MAX_CANDIDATE_FILES = 40
SNIPPET_LINES = 12
TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class RepoError(Exception):
    """The repository cannot be used for a viva (message is safe to show the student).

    `retry` is True for passing problems (GitHub busy or down); otherwise the viva falls back to
    questions about the project itself.
    """

    def __init__(self, message: str, retry: bool = False):
        super().__init__(message)
        self.retry = retry


@dataclass
class RepoRef:
    owner: str
    name: str
    branch: str | None

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


@dataclass
class Snippet:
    path: str
    start_line: int
    code: str


def parse_github_url(url: str) -> RepoRef | None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ("github.com", "www.github.com"):
        return None
    m = GITHUB_LINK.match(parts.path)
    if not m:
        return None
    owner, name, branch = m.groups()
    name = name.removesuffix(".git")
    return RepoRef(owner, name, branch)


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": "InternForge-viva"}, follow_redirects=False)


def _get_json(client: httpx.Client, url: str) -> dict:
    try:
        r = client.get(url)
    except httpx.HTTPError as exc:
        raise RepoError("GitHub could not be reached. Try again in a few minutes.", retry=True) from exc
    if r.status_code == 404:
        raise RepoError("We could not find this repository. Is it public?")
    if r.status_code in (403, 429):
        raise RepoError("GitHub is busy right now. Try again in a few minutes.", retry=True)
    if r.status_code != 200:
        raise RepoError("GitHub returned an error. Try again later.", retry=True)
    try:
        return r.json()
    except ValueError as exc:
        raise RepoError("GitHub returned an unexpected reply.") from exc


def _is_code(path: str, size: int) -> bool:
    lower = path.lower()
    name = lower.rsplit("/", 1)[-1]
    if any(lower.startswith(d) or f"/{d}" in lower for d in SKIP_DIRS):
        return False
    if name in NOT_CODE or lower.endswith((".min.js", ".lock", "-lock.json")) or size < 80:
        return False
    limit = MAX_NOTEBOOK_BYTES if lower.endswith(".ipynb") else MAX_FILE_BYTES
    if size > limit:
        return False
    return name in CODE_FILE_NAMES or name.startswith("dockerfile.") or any(lower.endswith(ext) for ext in CODE_EXTENSIONS)


def notebook_code(raw: str) -> str | None:
    """Keep only the code cells of a Jupyter notebook, with a marker line per cell."""
    try:
        nb = json.loads(raw)
    except ValueError:
        return None
    cells = nb.get("cells") if isinstance(nb, dict) else None
    if not isinstance(cells, list):
        return None
    parts, n = [], 0
    for cell in cells:
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        src = cell.get("source", "")
        text = "".join(src) if isinstance(src, list) else str(src)
        if not text.strip():
            continue
        n += 1
        parts.append(f"# --- cell {n} ---\n{text.rstrip()}")
    return "\n\n".join(parts) if parts else None


def pick_snippets(files: dict[str, str], count: int = 3, rng: random.Random | None = None) -> list[Snippet]:
    """Choose `count` meaningful blocks of code, from different files where possible."""
    rng = rng or random.Random()
    snippets: list[Snippet] = []
    paths = list(files)
    rng.shuffle(paths)
    for path in paths:
        lines = files[path].splitlines()
        starts = [i for i, line in enumerate(lines)
                  if re.match(r"\s*(def |class |function |async |export |const \w+ = \(|public |private |@app\.|router\.|"
                           r"FROM |RUN |resource \"|module \"|jobs:|services:|- name:|location |server \{|"
                           r"SELECT |CREATE |WITH |# --- cell )", line)]
        if not starts:
            starts = [i for i, line in enumerate(lines) if line.strip() and not line.strip().startswith(("#", "//", "import ", "from "))]
        starts = [i for i in starts if sum(1 for line in lines[i:i + SNIPPET_LINES] if line.strip()) >= 3]
        if not starts:
            continue
        start = rng.choice(starts)
        block = lines[start:start + SNIPPET_LINES]
        snippets.append(Snippet(path=path, start_line=start + 1, code="\n".join(block).rstrip()))
        if len(snippets) == count:
            break
    return snippets


def _tree(client: httpx.Client, ref: RepoRef) -> tuple[str, list[dict]]:
    api = f"https://api.github.com/repos/{quote(ref.owner)}/{quote(ref.name)}"
    branch = ref.branch or _get_json(client, api).get("default_branch") or "main"
    commit = _get_json(client, f"{api}/commits/{quote(branch, safe='')}")
    sha = commit.get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RepoError("Could not read the latest commit.")
    return sha, _get_json(client, f"{api}/git/trees/{sha}?recursive=1").get("tree", [])


def fetch_repo_tree(ref: RepoRef, client: httpx.Client | None = None) -> tuple[str, list[str]]:
    """Return (commit SHA, file paths) without downloading any file."""
    sha, tree = _tree(client or _client(), ref)
    paths = [t["path"] for t in tree if t.get("type") == "blob" and isinstance(t.get("path"), str)]
    return sha, [p for p in paths if not any(p.lower().startswith(d) or f"/{d}" in p.lower() for d in SKIP_DIRS)][:5000]


def fetch_repo_code(ref: RepoRef, client: httpx.Client | None = None) -> tuple[str, dict[str, str]]:
    """Return (commit SHA, {path: text}) for up to MAX_CANDIDATE_FILES code files."""
    client = client or _client()
    sha, tree = _tree(client, ref)
    candidates = [t for t in tree if t.get("type") == "blob" and _is_code(t.get("path", ""), int(t.get("size", 0)))]
    if not candidates:
        raise RepoError("We could not find code files in this repository.")
    random.shuffle(candidates)
    files: dict[str, str] = {}
    for item in candidates[:MAX_CANDIDATE_FILES]:
        raw = f"https://raw.githubusercontent.com/{quote(ref.owner)}/{quote(ref.name)}/{sha}/{quote(item['path'])}"
        try:
            r = client.get(raw)
        except httpx.HTTPError:
            continue
        if r.status_code != 200:
            continue
        text = r.content.decode("utf-8", errors="replace")
        if item["path"].lower().endswith(".ipynb"):
            text = notebook_code(text) if len(r.content) <= MAX_NOTEBOOK_BYTES else None
        elif len(r.content) > MAX_FILE_BYTES:
            text = None
        if text and len(text) <= MAX_FILE_BYTES:
            files[item["path"]] = text
        if len(files) >= 12:
            break
    if not files:
        raise RepoError("We could not read the code files in this repository.")
    return sha, files
