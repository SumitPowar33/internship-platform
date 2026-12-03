import pytest
from sqlalchemy import select

from app.models import AuditLog, Concept, Track
from app.seed import run_seed
from app.seed_data import CONCEPTS


@pytest.fixture
def seeded(db):
    run_seed(db, env="production")
    return db


def new_concept(**over):
    body = {"slug": "react-tree", "track_slug": "full-stack-web", "title": "React component tree",
            "model_url": "/models/react-tree.glb", "steps": [{"title": "The root", "text": "Everything starts at App.",
                                                            "position": "0 0.1 0"}]}
    body.update(over)
    return body


def test_seed_data_concepts_are_valid():
    from app.routers.concepts import ConceptIn

    for c in CONCEPTS:
        ConceptIn(slug=c["slug"], track_slug=c["track"], title=c["title"], model_url=c["model_url"], steps=c["steps"])


def test_published_concepts_are_public(client, seeded):
    rows = client.get("/api/concepts").json()
    assert {r["slug"] for r in rows} == {"jwt-login", "rag"}
    jwt = client.get("/api/concepts/jwt-login").json()
    assert jwt["track_slug"] == "full-stack-web" and len(jwt["steps"]) == 5 and jwt["supports_ar"]
    assert all(s["position"] for s in jwt["steps"])
    assert [r["slug"] for r in client.get("/api/concepts?track_slug=generative-ai").json()] == ["rag"]


def test_drafts_and_hidden_tracks_are_not_public(client, seeded):
    seeded.scalar(select(Concept).where(Concept.slug == "rag")).is_published = False
    seeded.scalar(select(Track).where(Track.slug == "full-stack-web")).is_active = False
    seeded.flush()
    assert client.get("/api/concepts").json() == []
    assert client.get("/api/concepts/rag").status_code == 404
    assert client.get("/api/concepts/nope").status_code == 404


def test_admin_creates_publishes_and_edits(client, seeded, make_user, auth_header):
    h = auth_header(make_user("a@x.com", "admin"))
    r = client.post("/api/admin/concepts", headers=h, json=new_concept())
    assert r.status_code == 201 and r.json()["is_published"] is False
    assert "react-tree" not in {c["slug"] for c in client.get("/api/concepts").json()}
    r = client.patch("/api/admin/concepts/react-tree", headers=h, json={"is_published": True, "minutes": 3})
    assert r.json()["is_published"] and r.json()["minutes"] == 3
    assert "react-tree" in {c["slug"] for c in client.get("/api/concepts").json()}
    assert len(client.get("/api/admin/concepts", headers=h).json()) == 3
    assert seeded.scalar(select(AuditLog).where(AuditLog.action == "concept.create"))
    assert client.post("/api/admin/concepts", headers=h, json=new_concept()).status_code == 409
    assert client.patch("/api/admin/concepts/nope", headers=h, json={"minutes": 3}).status_code == 404
    assert client.post("/api/admin/concepts", headers=h, json=new_concept(slug="x-y", track_slug="nope")).status_code == 404


@pytest.mark.parametrize("over", [
    {"model_url": "http://x.com/a.glb"}, {"model_url": "/models/../secret.glb"}, {"model_url": "https://x.com/a.png"},
    {"steps": []}, {"steps": [{"title": "Hi", "text": "too short"}]},
    {"steps": [{"title": "Step", "text": "A valid long text.", "position": "1 2"}]},
    {"steps": [{"title": "Step", "text": "A valid long text.", "position": "alert(1) 0 0"}]},
    {"slug": "Bad Slug"},
])
def test_concept_validation(client, seeded, make_user, auth_header, over):
    h = auth_header(make_user("a@x.com", "admin"))
    assert client.post("/api/admin/concepts", headers=h, json=new_concept(**over)).status_code == 422


def test_only_admins_manage_concepts(client, seeded, make_user, auth_header):
    for role in ("student", "mentor"):
        h = auth_header(make_user(f"{role}@x.com", role))
        assert client.post("/api/admin/concepts", headers=h, json=new_concept()).status_code == 403
        assert client.get("/api/admin/concepts", headers=h).status_code == 403
