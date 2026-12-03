from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import main
from backend.storage import Base


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + (tmp_path / "test.db").as_posix())
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    monkeypatch.setattr(main, "Session", factory)
    monkeypatch.setattr(main, "last_ai_call", 0)
    with TestClient(main.app) as client:
        yield client
    engine.dispose()


@pytest.fixture
def sync_canvas(monkeypatch):
    class FakeCanvas:
        origin = "https://canvas.example"
        grade = 4

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def collect(self):
            yield 101, "Disciplina integrada", {
                "account": "5", "weighted": False, "issues": {},
                "assignments": [{"id": "20", "name": "Prova", "maximum": 10, "grade": self.grade, "due": None}],
            }

        def profile(self):
            return {"id": "5"}

        def document(self, cid, doc):
            assert cid == "101" and doc["kind"] == "announcement"
            return {"Comunicado": "A média exigida passa a 8."}

    fake = FakeCanvas()
    monkeypatch.setattr(main, "canvas", lambda db: fake)
    return fake


def test_sync_upsert_preserves_manual_and_scenarios(client, sync_canvas):
    assert client.post("/api/sync").status_code == 200
    course, = [c for c in client.get("/api/courses").json()["courses"] if not c["demo"]]
    base = "/api/courses/" + course["id"]
    candidate = client.get(base).json()["candidate"]
    assert client.post(base + "/rules", json={"rules": candidate}).status_code == 200
    assert client.put(base + "/manual", json={"grades": {"a20": 6}}).status_code == 200
    assert client.post(base + "/scenarios", json={"name": "Meta", "inputs": {"grades": {"a20": 8}}}).status_code == 200
    sync_canvas.grade = 5
    assert client.post("/api/sync").status_code == 200
    saved = client.get(base).json()
    assert saved["assignments"][0]["grade"] == 5
    assert saved["manual"] == {"a20": "6"}
    assert len(saved["scenarios"]) == 1
    assert len(saved["versions"]) == 1
    assert len([c for c in client.get("/api/courses").json()["courses"] if not c["demo"]]) == 1


def test_announcement_creates_draft_until_confirmation(client, sync_canvas, monkeypatch):
    original = sync_canvas.collect

    def with_announcement():
        for cid, name, data in original():
            data["documents"] = {"post:1": {"name": "Mudança", "kind": "announcement"}}
            yield cid, name, data

    monkeypatch.setattr(sync_canvas, "collect", with_announcement)
    monkeypatch.setenv("CANVAS_URL", sync_canvas.origin)
    assert client.post("/api/sync").status_code == 200
    course, = [c for c in client.get("/api/courses").json()["courses"] if not c["demo"]]
    base = "/api/courses/" + course["id"]
    rules = client.get(base).json()["candidate"]
    rules["passing"] = 7
    assert client.post(base + "/rules", json={"rules": rules}).status_code == 200
    calls = []

    def interpret(provider, key, model, texts, previous):
        calls.append(texts)
        suggestion = deepcopy(previous)
        suggestion["passing"] = "8"
        return {"rules": suggestion, "pending": []}

    monkeypatch.setattr(main, "interpret", interpret)
    body = {"id": "post:1"}
    draft = client.post(base + "/analyze/canvas", json=body)
    assert draft.status_code == 200, draft.text
    draft = draft.json()
    assert draft["previous"]["passing"] == "7"
    assert draft["rules"]["passing"] == "8"
    assert client.get(base).json()["versions"][-1]["rules"]["passing"] == "7"
    assert client.post(base + "/analyze/canvas", json=body).json()["id"] == draft["id"]
    assert len(calls) == 1
    assert client.post(base + "/rules", json={"rules": draft["rules"], "analysis_id": draft["id"]}).status_code == 200
    versions = client.get(base).json()["versions"]
    assert [v["rules"]["passing"] for v in versions] == ["7", "8"]
    assert versions[-1]["source"] == "Mudança"


def test_rejects_untrusted_origin_and_redacts_validation_input(client):
    result = client.post("/api/sync", headers={"Origin": "https://example.org"})
    assert result.status_code == 403
    result = client.put("/api/settings", json={"url": "", "provider": "secret-value", "model": ""})
    assert result.status_code == 422
    assert "secret-value" not in result.text
