import json
from pathlib import Path

from app.linkedin.normalizer import LinkedInNormalizer
from app.profile_url import parse_linkedin_profile_url

FIXTURE = Path(__file__).parent / "fixtures" / "profile_view.json"


def test_normalizes_profile_and_all_required_sections() -> None:
    payload = json.loads(FIXTURE.read_text())
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/ada-lovelace/")

    result = LinkedInNormalizer().normalize([payload], profile_ref)

    assert result.full_name == "Ada Lovelace"
    assert result.headline == "Mathematician and computing pioneer"
    assert result.location == "London, United Kingdom"
    assert result.about == "I work on analytical engines."
    assert result.linkedin_urn == "urn:li:fsd_profile:ACoAAExample"

    assert len(result.profile_images) == 2
    assert result.profile_images[0].width == 800
    assert result.experience[0].title == "Analyst"
    assert result.experience[0].company_linkedin_url == (
        "https://www.linkedin.com/company/babbage-engines/"
    )
    assert result.education[0].school_name == "University of London"
    assert result.skills[0].name == "Analytical Engines"
    assert result.certifications[0].license_number == "RS-1843"
    assert result.languages[0].name == "English"
