import base64
import json
import secrets
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings
from app.errors import (
    LinkedInAuthenticationError,
    LinkedInNotConfiguredError,
    LinkedInProfileNotFoundError,
    LinkedInRateLimitError,
    LinkedInResponseError,
)
from app.linkedin.rsc import RscComponentRequest, RscDocument
from app.profile_url import LinkedInProfileRef


class LinkedInClient:
    """Authenticated client that replays LinkedIn's private direct-HTTP profile requests."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._client: httpx.AsyncClient | None = None
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(
            self._settings.linkedin_li_at
            and self._settings.linkedin_jsessionid
            and self._settings.linkedin_user_agent.strip()
        )

    def _session_values(self) -> tuple[str, str, str]:
        if not self.configured:
            raise LinkedInNotConfiguredError(
                "LinkedIn session cookies and User-Agent are not configured"
            )
        assert self._settings.linkedin_li_at is not None
        assert self._settings.linkedin_jsessionid is not None
        li_at = self._settings.linkedin_li_at.get_secret_value().strip()
        jsessionid = self._settings.linkedin_jsessionid.get_secret_value().strip()
        csrf_token = jsessionid.strip('"')
        if not li_at or not csrf_token:
            raise LinkedInNotConfiguredError("LinkedIn session cookie values are empty")
        cookie_jsessionid = jsessionid if jsessionid.startswith('"') else f'"{csrf_token}"'
        return li_at, cookie_jsessionid, csrf_token

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is not None:
            return self._client

        li_at, jsessionid, csrf_token = self._session_values()
        self._client = httpx.AsyncClient(
            base_url=self._settings.linkedin_base_url,
            timeout=httpx.Timeout(self._settings.linkedin_request_timeout_seconds),
            follow_redirects=False,
            transport=self._transport,
            cookies={"li_at": li_at, "JSESSIONID": jsessionid},
            headers={
                "accept-language": self._settings.linkedin_accept_language,
                "csrf-token": csrf_token,
                "user-agent": self._settings.linkedin_user_agent,
                "x-li-lang": self._settings.linkedin_li_lang,
            },
        )
        return self._client

    async def fetch_profile_payloads(self, profile_ref: LinkedInProfileRef) -> list[Any]:
        transport = self._settings.linkedin_transport.casefold()
        if transport == "flagship":
            return await self._fetch_flagship_profile(profile_ref)
        if transport == "voyager":
            return await self._fetch_voyager_profile(profile_ref)
        raise LinkedInNotConfiguredError(
            "LINKEDIN_TRANSPORT must be either 'flagship' or 'voyager'"
        )

    async def _fetch_flagship_profile(self, profile_ref: LinkedInProfileRef) -> list[Any]:
        identifier = quote(profile_ref.public_identifier, safe="._~-")
        tracking_id = self._tracking_id()
        page_forest_id = secrets.token_hex(16)
        headers = self._flagship_headers(
            profile_ref,
            tracking_id=tracking_id,
            page_forest_id=page_forest_id,
            initial_request=True,
        )
        response = await self._request(
            "POST",
            f"/flagship-web/in/{identifier}/",
            headers=headers,
            json=self._navigation_body(profile_ref),
        )
        main_document = self._rsc_document(response)
        payloads: list[Any] = [main_document.to_payload("profile-main")]

        component_tracking_id = response.headers.get("x-li-page-instance-tracking-id", tracking_id)
        component_headers = self._flagship_headers(
            profile_ref,
            tracking_id=component_tracking_id,
            page_forest_id=page_forest_id,
            initial_request=False,
            application_instance=response.headers.get(
                "x-li-application-instance", self._settings.linkedin_application_instance
            ),
            application_version=response.headers.get(
                "x-li-application-version", self._settings.linkedin_application_version
            ),
        )
        components = main_document.profile_component_requests()[
            : self._settings.linkedin_max_profile_components
        ]
        for component in components:
            component_response = await self._request(
                "POST",
                "/flagship-web/rsc-action/actions/component",
                params={
                    "componentId": component.component_id,
                    "sduiid": component.component_id,
                    "parentSpanId": self._parent_span_id(),
                },
                headers=component_headers,
                json=self._component_body(component),
            )
            document = self._rsc_document(component_response)
            payloads.append(document.to_payload(component.component_id))
        return payloads

    async def _fetch_voyager_profile(self, profile_ref: LinkedInProfileRef) -> list[Any]:
        identifier = quote(profile_ref.public_identifier, safe="._~-")
        path = self._settings.linkedin_profile_endpoint_template.format(
            public_identifier=identifier
        )
        response = await self._request(
            "GET",
            path,
            headers={
                "accept": "application/vnd.linkedin.normalized+json+2.1",
                "referer": profile_ref.canonical_url,
                "x-restli-protocol-version": "2.0.0",
            },
        )
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise LinkedInResponseError("LinkedIn returned a non-JSON response") from exc
        if not isinstance(payload, dict):
            raise LinkedInResponseError("LinkedIn returned an unexpected JSON shape")
        return [payload]

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await self._get_client().request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise LinkedInResponseError("LinkedIn timed out") from exc
        except httpx.HTTPError as exc:
            raise LinkedInResponseError("Could not connect to LinkedIn") from exc

        if response.status_code in (301, 302, 303, 307, 308, 401, 403):
            raise LinkedInAuthenticationError(
                "LinkedIn rejected the session; refresh li_at and JSESSIONID"
            )
        if response.status_code == 404:
            raise LinkedInProfileNotFoundError("LinkedIn profile was not found")
        if response.status_code == 429:
            raise LinkedInRateLimitError(
                "LinkedIn rate-limited the session",
                retry_after=self._retry_after_seconds(response),
            )
        if response.status_code >= 400:
            raise LinkedInResponseError(
                f"LinkedIn returned an unexpected HTTP {response.status_code} response"
            )
        if len(response.content) > self._settings.linkedin_max_response_bytes:
            raise LinkedInResponseError("LinkedIn response exceeded the configured size limit")
        if response.content.lstrip().lower().startswith((b"<!doctype html", b"<html")):
            raise LinkedInAuthenticationError(
                "LinkedIn returned a login or challenge page; refresh the session"
            )
        return response

    def _flagship_headers(
        self,
        profile_ref: LinkedInProfileRef,
        *,
        tracking_id: str,
        page_forest_id: str,
        initial_request: bool,
        application_instance: str | None = None,
        application_version: str | None = None,
    ) -> dict[str, str]:
        application_instance = application_instance or self._settings.linkedin_application_instance
        application_version = application_version or self._settings.linkedin_application_version
        headers = {
            "accept": "*/*",
            "cache-control": "no-cache",
            "content-type": "application/json",
            "origin": self._settings.linkedin_base_url,
            "pragma": "no-cache",
            "referer": profile_ref.canonical_url,
            "x-li-anchor-page-key": "d_flagship3_profile_view_base",
            "x-li-application-instance": application_instance,
            "x-li-application-version": application_version,
            "x-li-page-instance": (f"urn:li:page:d_flagship3_profile_view_base;{tracking_id}"),
            "x-li-page-instance-tracking-id": tracking_id,
            "x-li-pageforestid": page_forest_id,
            "x-li-rsc-stream": "true",
            "x-li-track": self._track_header(),
        }
        if initial_request:
            headers["x-li-initial-url"] = f"/in/{profile_ref.public_identifier}/"
            headers["x-li-layout-tree"] = json.dumps(
                ["com.linkedin.sdui.flagshipnav.home.Home#0", secrets.token_hex(16)],
                separators=(",", ":"),
            )
        return headers

    def _track_header(self) -> str:
        version = self._settings.linkedin_web_client_version
        return json.dumps(
            {
                "clientVersion": version,
                "mpVersion": version,
                "osName": "web",
                "timezoneOffset": self._settings.linkedin_timezone_offset,
                "timezone": self._settings.linkedin_timezone,
                "deviceFormFactor": "DESKTOP",
                "mpName": "voyager-web",
            },
            separators=(",", ":"),
        )

    @staticmethod
    def _navigation_body(profile_ref: LinkedInProfileRef) -> dict[str, Any]:
        identifier = profile_ref.public_identifier
        return {
            "$type": "proto.sdui.actions.core.NavigateToScreen",
            "screenId": "com.linkedin.sdui.flagshipnav.profile.Profile",
            "pageKey": "profile_view_base",
            "presentationStyle": "PresentationStyle_FULL_PAGE",
            "presentation": {
                "$case": "fullPage",
                "fullPage": {"$type": "proto.sdui.actions.core.presentation.FullPagePresentation"},
            },
            "title": "",
            "url": f"/in/{identifier}/",
            "inheritActor": False,
            "colorScheme": "ColorScheme_UNKNOWN",
            "disableScreenGutters": False,
            "shouldHideMobileTopNavBar": False,
            "shouldHideLoadingSpinner": False,
            "replaceCurrentScreen": False,
            "shouldHideMobileTopNavBarDivider": False,
            "clearBackStack": False,
            "newHierarchy": {
                "$type": "proto.sdui.navigation.ScreenHierarchy",
                "screenHash": "com.linkedin.sdui.flagshipnav.home.Home#0",
                "screenId": "com.linkedin.sdui.flagshipnav.home.Home",
                "pageKey": "",
                "isAnchorPage": True,
                "url": "",
                "childHierarchy": {
                    "$type": "proto.sdui.navigation.ScreenHierarchy",
                    "screenHash": (
                        f"com.linkedin.sdui.flagshipnav.profile.Profile#{secrets.token_hex(4)}"
                    ),
                    "screenId": "com.linkedin.sdui.flagshipnav.profile.Profile",
                    "pageKey": "",
                    "isAnchorPage": True,
                    "url": "",
                },
            },
            "screenTitle": [],
            "requestedArguments": {
                "payload": {
                    "vanityName": identifier,
                    "isVanityNameResolved": True,
                    "searchTerm": identifier,
                },
                "states": [],
                "requestMetadata": {"$type": "proto.sdui.common.RequestMetadata"},
                "screenId": "",
                "knownTemplateIds": [],
            },
        }

    @staticmethod
    def _component_body(component: RscComponentRequest) -> dict[str, Any]:
        arguments = component.requested_arguments
        return {
            "clientArguments": {
                "payload": arguments.get("payload", {}),
                "states": arguments.get("states", []),
                "requestMetadata": arguments.get(
                    "requestMetadata", {"$type": "proto.sdui.common.RequestMetadata"}
                ),
                "screenId": "com.linkedin.sdui.flagshipnav.profile.Profile",
                "knownTemplateIds": arguments.get("knownTemplateIds", []),
            }
        }

    @staticmethod
    def _rsc_document(response: httpx.Response) -> RscDocument:
        try:
            text = response.content.decode("utf-8")
            return RscDocument.parse(text)
        except (UnicodeDecodeError, ValueError) as exc:
            raise LinkedInResponseError(
                "LinkedIn returned an invalid React Server Component response"
            ) from exc

    @staticmethod
    def _tracking_id() -> str:
        return base64.b64encode(secrets.token_bytes(16)).decode("ascii")

    @staticmethod
    def _parent_span_id() -> str:
        return base64.b64encode(secrets.token_bytes(8)).decode("ascii")

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> int | None:
        value = response.headers.get("retry-after")
        if not value:
            return None
        try:
            return max(0, int(value))
        except ValueError:
            try:
                delta = parsedate_to_datetime(value) - parsedate_to_datetime(
                    response.headers["date"]
                )
            except (KeyError, TypeError, ValueError):
                return None
            return max(0, int(delta.total_seconds()))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
