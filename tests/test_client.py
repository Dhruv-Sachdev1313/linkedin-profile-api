import httpx
import pytest
from pydantic import SecretStr

from app.config import Settings
from app.errors import LinkedInAuthenticationError, LinkedInRateLimitError
from app.linkedin.client import LinkedInClient
from app.profile_url import parse_linkedin_profile_url


def configured_settings() -> Settings:
    return Settings(
        _env_file=None,
        linkedin_li_at=SecretStr("test-li-at"),
        linkedin_jsessionid=SecretStr('"ajax:test-csrf"'),
        linkedin_user_agent="Test Browser/1.0",
        linkedin_transport="voyager",
    )


@pytest.mark.asyncio
async def test_client_replays_session_headers_without_browser() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/voyager/api/identity/profiles/ada-lovelace/profileView"
        assert request.headers["csrf-token"] == "ajax:test-csrf"
        assert request.headers["user-agent"] == "Test Browser/1.0"
        assert request.headers["x-li-lang"] == "en_US"
        assert "li_at=test-li-at" in request.headers["cookie"]
        assert "JSESSIONID=" in request.headers["cookie"]
        return httpx.Response(200, json={"data": {}, "included": []})

    client = LinkedInClient(configured_settings(), transport=httpx.MockTransport(handler))
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/ada-lovelace/")

    assert await client.fetch_profile_payloads(profile_ref) == [{"data": {}, "included": []}]
    await client.close()


@pytest.mark.asyncio
async def test_client_maps_login_redirect_to_authentication_error() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(302, headers={"location": "/login"})
    )
    client = LinkedInClient(configured_settings(), transport=transport)
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/ada-lovelace/")

    with pytest.raises(LinkedInAuthenticationError):
        await client.fetch_profile_payloads(profile_ref)
    await client.close()


@pytest.mark.asyncio
async def test_client_maps_rate_limit_and_retry_after() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(429, headers={"retry-after": "30"})
    )
    client = LinkedInClient(configured_settings(), transport=transport)
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/ada-lovelace/")

    with pytest.raises(LinkedInRateLimitError) as error:
        await client.fetch_profile_payloads(profile_ref)
    assert error.value.retry_after == 30
    await client.close()


@pytest.mark.asyncio
async def test_flagship_client_discovers_and_replays_profile_components() -> None:
    component_id = "com.linkedin.sdui.generated.profile.dsl.impl.profileCardsAboveActivity"
    main_rsc = (
        '0:{"$type":"proto.sdui.actions.core.AsyncComponentRequest",'
        f'"newComponentId":"{component_id}",'
        '"requestedArguments":{"payload":{"vanityName":"ada-lovelace"},'
        '"requestMetadata":{"$type":"proto.sdui.common.RequestMetadata"}}}\n'
    )
    component_rsc = '0:["$","div",null,{"children":"About"}]\n'
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        assert request.method == "POST"
        assert request.headers["x-li-rsc-stream"] == "true"
        if request.url.path == "/flagship-web/in/ada-lovelace/":
            body = __import__("json").loads(request.content)
            assert body["requestedArguments"]["payload"]["vanityName"] == "ada-lovelace"
            return httpx.Response(
                200,
                content=main_rsc,
                headers={
                    "x-li-application-instance": "test-instance",
                    "x-li-application-version": "test-version",
                    "x-li-page-instance-tracking-id": "test-tracking-id",
                },
            )
        assert request.url.path == "/flagship-web/rsc-action/actions/component"
        assert request.url.params["componentId"] == component_id
        body = __import__("json").loads(request.content)
        assert body["clientArguments"]["payload"] == {"vanityName": "ada-lovelace"}
        return httpx.Response(200, content=component_rsc)

    settings = configured_settings().model_copy(update={"linkedin_transport": "flagship"})
    client = LinkedInClient(settings, transport=httpx.MockTransport(handler))
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/ada-lovelace/")

    payloads = await client.fetch_profile_payloads(profile_ref)

    assert calls == [
        "/flagship-web/in/ada-lovelace/",
        "/flagship-web/rsc-action/actions/component",
    ]
    assert [payload["component_id"] for payload in payloads] == [
        "profile-main",
        component_id,
    ]
    await client.close()
