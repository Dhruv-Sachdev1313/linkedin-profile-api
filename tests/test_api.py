from datetime import UTC, datetime

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.models import LinkedInProfile
from app.service import ProfileResult


class FakeProfileService:
    configured = True

    async def fetch(self, profile_ref):  # type: ignore[no-untyped-def]
        return ProfileResult(
            profile=LinkedInProfile(
                linkedin_url=profile_ref.canonical_url,
                public_identifier=profile_ref.public_identifier,
                full_name="Ada Lovelace",
                fetched_at=datetime.now(UTC),
            ),
            cached=False,
        )


def test_health_reports_integration_state() -> None:
    app = create_app(
        settings=Settings(_env_file=None),
        profile_service=FakeProfileService(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "linkedin_configured": True}


def test_profile_endpoint_requires_configured_api_key() -> None:
    app = create_app(
        settings=Settings(_env_file=None, api_key=SecretStr("challenge-key")),
        profile_service=FakeProfileService(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        unauthorized = client.post(
            "/v1/linkedin/profile",
            json={"profile_url": "https://www.linkedin.com/in/ada-lovelace/"},
        )
        authorized = client.post(
            "/v1/linkedin/profile",
            headers={"X-API-Key": "challenge-key"},
            json={"profile_url": "https://www.linkedin.com/in/ada-lovelace/"},
        )

    assert unauthorized.status_code == 401
    assert unauthorized.json()["error"]["code"] == "invalid_api_key"
    assert authorized.status_code == 200
    assert authorized.json()["data"]["full_name"] == "Ada Lovelace"
    assert authorized.headers["cache-control"] == "no-store"


def test_profile_endpoint_rejects_non_linkedin_url() -> None:
    app = create_app(
        settings=Settings(_env_file=None),
        profile_service=FakeProfileService(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/linkedin/profile",
            json={"profile_url": "https://example.com/in/ada-lovelace/"},
        )

    assert response.status_code == 422
