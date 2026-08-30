import re
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

PUBLIC_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9._~-]{2,100}$")


class InvalidLinkedInProfileUrl(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class LinkedInProfileRef:
    public_identifier: str
    canonical_url: str


def parse_linkedin_profile_url(value: str) -> LinkedInProfileRef:
    raw = value.strip()
    if not raw:
        raise InvalidLinkedInProfileUrl("profile_url cannot be empty")

    parsed = urlsplit(raw)
    if parsed.scheme.lower() != "https":
        raise InvalidLinkedInProfileUrl("profile_url must use HTTPS")

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if hostname != "linkedin.com" and not hostname.endswith(".linkedin.com"):
        raise InvalidLinkedInProfileUrl("profile_url must be on linkedin.com")

    segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
    if len(segments) != 2 or segments[0].lower() != "in":
        raise InvalidLinkedInProfileUrl(
            "profile_url must have the form https://www.linkedin.com/in/<identifier>/"
        )

    public_identifier = segments[1]
    if not PUBLIC_IDENTIFIER_PATTERN.fullmatch(public_identifier):
        raise InvalidLinkedInProfileUrl("profile_url contains an invalid public identifier")

    encoded_identifier = quote(public_identifier, safe="._~-")
    return LinkedInProfileRef(
        public_identifier=public_identifier,
        canonical_url=f"https://www.linkedin.com/in/{encoded_identifier}/",
    )
