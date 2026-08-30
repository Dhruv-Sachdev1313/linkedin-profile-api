import pytest

from app.profile_url import InvalidLinkedInProfileUrl, parse_linkedin_profile_url


@pytest.mark.parametrize(
    ("value", "identifier"),
    [
        ("https://www.linkedin.com/in/ada-lovelace/", "ada-lovelace"),
        ("https://linkedin.com/in/ada-lovelace?trk=public_profile", "ada-lovelace"),
        ("https://in.linkedin.com/in/ada.lovelace_42/", "ada.lovelace_42"),
    ],
)
def test_parse_valid_linkedin_profile_url(value: str, identifier: str) -> None:
    profile_ref = parse_linkedin_profile_url(value)

    assert profile_ref.public_identifier == identifier
    assert profile_ref.canonical_url == f"https://www.linkedin.com/in/{identifier}/"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "http://www.linkedin.com/in/ada-lovelace/",
        "https://linkedin.com.evil.test/in/ada-lovelace/",
        "https://www.linkedin.com/company/openai/",
        "https://www.linkedin.com/in/ada-lovelace/details/experience/",
        "https://www.linkedin.com/in/ada%2Flovelace/",
    ],
)
def test_rejects_invalid_or_unsafe_urls(value: str) -> None:
    with pytest.raises(InvalidLinkedInProfileUrl):
        parse_linkedin_profile_url(value)
