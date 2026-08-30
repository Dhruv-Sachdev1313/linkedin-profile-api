import asyncio
from dataclasses import dataclass
from time import monotonic

from app.config import Settings
from app.linkedin.client import LinkedInClient
from app.linkedin.normalizer import LinkedInNormalizer
from app.models import LinkedInProfile
from app.profile_url import LinkedInProfileRef


@dataclass(frozen=True, slots=True)
class ProfileResult:
    profile: LinkedInProfile
    cached: bool


class ProfileService:
    def __init__(
        self,
        settings: Settings,
        *,
        client: LinkedInClient | None = None,
        normalizer: LinkedInNormalizer | None = None,
    ) -> None:
        self._settings = settings
        self._client = client or LinkedInClient(settings)
        self._normalizer = normalizer or LinkedInNormalizer()
        self._semaphore = asyncio.Semaphore(settings.linkedin_max_concurrency)
        self._cache: dict[str, tuple[float, LinkedInProfile]] = {}
        self._cache_lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return self._client.configured

    async def fetch(self, profile_ref: LinkedInProfileRef) -> ProfileResult:
        cached = await self._get_cached(profile_ref.public_identifier)
        if cached is not None:
            return ProfileResult(profile=cached, cached=True)

        async with self._semaphore:
            cached = await self._get_cached(profile_ref.public_identifier)
            if cached is not None:
                return ProfileResult(profile=cached, cached=True)
            payloads = await self._client.fetch_profile_payloads(profile_ref)
            profile = self._normalizer.normalize(payloads, profile_ref)
            await self._set_cached(profile_ref.public_identifier, profile)
            return ProfileResult(profile=profile, cached=False)

    async def _get_cached(self, key: str) -> LinkedInProfile | None:
        if self._settings.linkedin_cache_ttl_seconds == 0:
            return None
        async with self._cache_lock:
            cached = self._cache.get(key)
            if cached is None:
                return None
            expires_at, profile = cached
            if expires_at <= monotonic():
                self._cache.pop(key, None)
                return None
            return profile

    async def _set_cached(self, key: str, profile: LinkedInProfile) -> None:
        if self._settings.linkedin_cache_ttl_seconds == 0:
            return
        async with self._cache_lock:
            self._cache[key] = (
                monotonic() + self._settings.linkedin_cache_ttl_seconds,
                profile,
            )

    async def close(self) -> None:
        await self._client.close()
