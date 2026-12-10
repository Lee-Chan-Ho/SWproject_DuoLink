import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.game_bootstrap import create_app
from app.schemas.common import TurnRequest


@pytest.fixture
def client():
    return TestClient(create_app())


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok", "service": "duolink-backend", "version": "0.1.0"
    }


def test_openapi(client):
    assert client.get("/docs").status_code == 200
    assert "/api/health" in client.get("/openapi.json").json()["paths"]


def test_cors_allowed(client):
    response = client.options("/api/health", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_disallowed(client):
    response = client.get("/api/health", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_override(monkeypatch):
    monkeypatch.setenv("DUOLINK_CORS_ORIGINS", "http://localhost:3000")
    client = TestClient(create_app())
    response = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_turn_request():
    request = TurnRequest(request_id="turn_01", expected_state_version=0, message=" 안녕? ")
    assert request.message == "안녕?"


@pytest.mark.parametrize("overrides", [
    {"message": "   "}, {"message": "x" * 4001}, {"expected_state_version": -1},
    {"expected_state_version": "0"}, {"request_id": ""}, {"location_id": "cafe"},
])
def test_invalid_turn_request(overrides):
    data = {"request_id": "turn_01", "expected_state_version": 0, "message": "안녕?"}
    with pytest.raises(ValidationError):
        TurnRequest(**(data | overrides))
