from datetime import date

import httpx
import pymupdf
import pytest

from backend.ai import parse_analysis
from backend.integrations import Canvas, IntegrationError, expiration, excerpts, extract_pdf


def test_expiration():
    today = date(2026, 12, 2)
    assert expiration("2026-12-01", today) == "expired"
    assert expiration("2026-12-09", today) == "soon"
    assert expiration("2026-12-10", today) == "valid"
    assert expiration("", today) == "unknown"


def canvas_client(monkeypatch, callback):
    monkeypatch.setattr("backend.integrations.canvas_origin", lambda url: url)
    return Canvas("https://canvas.example", "test-token", httpx.Client(transport=httpx.MockTransport(callback)))


def test_pagination(monkeypatch):
    def respond(request):
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.url.params.get("page") == "2":
            return httpx.Response(200, json=[{"id": 2}])
        assert request.url.params.get("per_page") == "100"
        return httpx.Response(200, json=[{"id": 1}], headers={
            "Link": '<https://canvas.example/api/v1/courses?page=2>; rel="next"',
        })

    with canvas_client(monkeypatch, respond) as canvas:
        assert canvas.pages("courses") == [{"id": 1}, {"id": 2}]


def test_pagination_does_not_send_token_outside_canvas(monkeypatch):
    def respond(request):
        assert request.url.host == "canvas.example"
        return httpx.Response(200, json=[], headers={"Link": '<https://example.org/api/v1/courses>; rel="next"'})

    with canvas_client(monkeypatch, respond) as canvas, pytest.raises(IntegrationError, match="fora da instituição"):
        canvas.pages("courses")


def test_canvas_token_rejected(monkeypatch):
    with canvas_client(monkeypatch, lambda request: httpx.Response(401)) as canvas:
        with pytest.raises(IntegrationError) as error:
            canvas.profile()
        assert error.value.status == 401
        assert "test-token" not in str(error.value)


def test_canvas_profile_reports_redirect_without_following_it(monkeypatch):
    def respond(request):
        assert request.url.host == "canvas.example"
        return httpx.Response(302, headers={"Location": "https://login.example/"})

    with canvas_client(monkeypatch, respond) as canvas:
        with pytest.raises(IntegrationError, match="endereço final"):
            canvas.profile()


def test_collect_uses_student_endpoints_and_reports_restricted_resources(monkeypatch):
    course = "/api/v1/courses/23"
    resources = {
        "/api/v1/users/self/profile": {"id": 55, "name": "Example Learner"},
        "/api/v1/courses": [{"id": 23, "name": "Lógica"}],
        course: {"syllabus_body": "<p>Média 7.</p>", "apply_assignment_group_weights": False},
        course + "/assignments": [{"id": 1, "name": "Prova", "points_possible": 10}],
        course + "/students/submissions": [{"assignment_id": 1, "score": 0}],
        course + "/assignment_groups": [],
        course + "/outcome_groups": [{"id": 8}],
        course + "/outcome_groups/8/outcomes": [{"outcome": {"id": 9, "title": "RA1"}}],
        course + "/pages": [{"title": "Plano de ensino", "url": "plano"}],
        course + "/modules": [],
        "/api/v1/announcements": [{"id": 2, "title": "Aviso", "message": "<p>Média 8</p>"}],
    }

    def respond(request):
        assert request.method == "GET"
        if request.url.path == course + "/files":
            return httpx.Response(403)
        return httpx.Response(200, json=resources[request.url.path])

    with canvas_client(monkeypatch, respond) as canvas:
        [(_, _, result)] = list(canvas.collect())
        assert result["assignments"][0]["grade"] == 0
        assert result["outcomes"] == ["RA1"]
        assert "Arquivos" in result["issues"]
        assert set(result["documents"]) == {"syllabus", "page:plano", "post:2"}


@pytest.mark.parametrize("invalid", ["<html>", "[]", "{}", '{"root":{"weight":"abc"}}'])
def test_invalid_ai_response(invalid):
    with pytest.raises(IntegrationError, match="regras válidas"):
        parse_analysis(invalid, {})


def test_evidence_is_checked_against_excerpts():
    raw = '{"root":{"id":"ra1","name":"RA1"},"evidence":[{"rule":"Média","location":"Página 1","excerpt":"inventado"}]}'
    result = parse_analysis(raw, {"Página 1": "Média mínima 7."})
    assert result["rules"]["evidence"] == []
    assert any("não verificável" in item for item in result["pending"])


def test_pdf_extracts_page_and_minimizes_excerpts():
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((50, 50), "Media de avaliacao: 7. Contato: contato@example.com")
        data = pdf.tobytes()
    assert excerpts(extract_pdf(data)) == {"Página 1": "Media de avaliacao: 7. Contato: [email omitido]"}
    with pytest.raises(IntegrationError):
        extract_pdf(b"bad file")
