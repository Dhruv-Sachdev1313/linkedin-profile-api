from app.linkedin.normalizer import LinkedInNormalizer
from app.profile_url import parse_linkedin_profile_url


def element(text: str) -> list[object]:
    return ["$", "p", None, {"children": [text]}]


def test_normalizes_flagship_rsc_profile_and_sections() -> None:
    main = {
        "$transport": "flagship-rsc",
        "component_id": "profile-main",
        "records": [
            element("Ada Lovelace | LinkedIn"),
            {
                "vanityName": "ada-lovelace",
                "givenName": "Ada",
                "familyName": "Lovelace",
                "profileUrn": "urn:li:fsd_profile:ACoAAda",
            },
            element("Ada Lovelace"),
            element("Mathematician and computing pioneer"),
            element("London, United Kingdom"),
            element("Contact info"),
            [
                "$",
                "image",
                None,
                {
                    "width": "fillAvailable",
                    "renderPayload": {
                        "assetUrn": "urn:li:digitalmediaAsset:ada",
                        "rootUrl": "https://media.licdn.com/profile-displayphoto_ada/",
                        "imageRenditions": [{"width": 800, "height": 800, "suffixUrl": "800.jpg"}],
                    },
                },
            ],
        ],
    }
    above_activity = {
        "$transport": "flagship-rsc",
        "component_id": ("com.linkedin.sdui.generated.profile.dsl.impl.profileCardsAboveActivity"),
        "records": [
            element("About"),
            element(
                "I design analytical engines and publish algorithms for their operation. "
                "My work combines mathematics, logic, and careful technical writing."
            ),
            element("Top skills"),
            element("Mathematics • Algorithms"),
        ],
    }
    sections = {
        "$transport": "flagship-rsc",
        "component_id": "profile-sections",
        "records": [
            element("Experience"),
            element("Analyst"),
            element("Babbage Engines · Full-time"),
            element("Jan 1842 - Dec 1843 · 2 yrs"),
            element("London"),
            element("Education"),
            element("University of London"),
            element("Mathematics"),
            element("Jan 1830 - Dec 1835"),
            element("Skills"),
            element("Python • Data Analysis"),
            element("Licenses & certifications"),
            element("Scientific Computing"),
            element("Royal Society"),
            element("Issued Jan 1843"),
            element("Credential ID RS-1843"),
            element("Languages"),
            element("English"),
            element("Native or bilingual proficiency"),
        ],
    }
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/ada-lovelace/")

    result = LinkedInNormalizer().normalize([main, above_activity, sections], profile_ref)

    assert result.full_name == "Ada Lovelace"
    assert result.headline == "Mathematician and computing pioneer"
    assert result.location == "London, United Kingdom"
    assert result.linkedin_urn == "urn:li:fsd_profile:ACoAAda"
    assert result.profile_images[0].width == 800
    assert result.experience[0].company_name == "Babbage Engines"
    assert result.experience[0].employment_type == "Full-time"
    assert result.education[0].school_name == "University of London"
    assert {skill.name for skill in result.skills} == {
        "Mathematics",
        "Algorithms",
        "Python",
        "Data Analysis",
    }
    assert result.certifications[0].license_number == "RS-1843"
    assert result.languages[0].name == "English"
