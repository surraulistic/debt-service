from fastapi.testclient import TestClient

from db.connector import SessionLocal
from db.models import User


def test_current_profile_matches_registration(client: TestClient, owner: int):
    response = client.get("/api/v1/me")
    assert response.status_code == 200
    with SessionLocal() as session:
        user = session.get(User, owner)
        assert response.json() == {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "created_at": user.created_at.isoformat().replace("+00:00", "Z"),
        }


def test_current_profile_requires_authentication(client: TestClient):
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
