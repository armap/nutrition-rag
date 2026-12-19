from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_welcome_message():
    response = client.get("/api/message")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to the Nutrition Research Assistant."
    }


def test_cors_allows_frontend_origin():
    response = client.get(
        "/api/message",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_chat_stub_returns_safe_no_evidence_response():
    response = client.post("/api/chat", json={"question": "Is coffee healthy?"})

    assert response.status_code == 200
    data = response.json()
    answer = data["answer"].lower().replace("’", "'")
    assert "can't answer from evidence yet" in answer
    assert data["citations"] == []
    assert data["evidence_kinds"] == []
    assert "not medical advice" in data["disclaimer"].lower()


def test_chat_rejects_empty_question():
    response = client.post("/api/chat", json={"question": ""})

    assert response.status_code == 422
