from app.linkedin.normalizer import LinkedInNormalizer
from app.linkedin.rsc import RscDocument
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


def test_normalizes_grouped_experience_in_flight_render_order() -> None:
    main = {
        "$transport": "flagship-rsc",
        "component_id": "profile-main",
        "records": [
            element("Dhruv Sachdev | LinkedIn"),
            {
                "vanityName": "dhruv-sachdev",
                "givenName": "Dhruv",
                "familyName": "Sachdev",
            },
        ],
    }
    experience = RscDocument.parse(
        "\n".join(
            [
                '0:["$","div",null,{"children":["$L8","$L9","$La","$Lb","$Lc",'
                '"$Ld","$Le","$Lf","$L10","$L11","$L12","$L13","$L14",'
                '"$L15","$L16","$L17","$L18","$L19","$L1a","$L1b",'
                '"$L1c","$L1d","$L1e","$L1f","$L20","$L21","$L22"]}]',
                '8:["$","h2",null,{"children":"Experience"}]',
                '9:["$","p",null,{"children":"Senior Software Engineer"}]',
                'a:["$","p",null,{"children":"LevUp · Full-time"}]',
                'b:["$","p",null,{"children":"May 2025 - Present · 1 yr"}]',
                'c:["$","p",null,{"children":"Mumbai, Maharashtra, India"}]',
                'd:["$","p",null,{"children":"- Built the product."}]',
                'e:["$","p",null,{"children":"BeyondIRR"}]',
                'f:["$","p",null,{"children":"4 yrs 3 mos"}]',
                '10:["$","p",null,{"children":"Senior Software Engineer"}]',
                '11:["$","p",null,{"children":"Full-time"}]',
                '12:["$","p",null,{"children":"Jun 2024 - Present · 2 yrs"}]',
                '13:["$","p",null,{"children":"- Led backend engineering."}]',
                '14:["$","p",null,{"children":"Software Development Engineer"}]',
                '15:["$","p",null,{"children":"Full-time"}]',
                '16:["$","p",null,{"children":"Jun 2023 - Jun 2024 · 1 yr"}]',
                '17:["$","p",null,{"children":"Software Development Intern"}]',
                '18:["$","p",null,{"children":"Internship"}]',
                '19:["$","p",null,{"children":"Jun 2022 - Jun 2023 · 1 yr"}]',
                '1a:["$","p",null,{"children":"Software Engineering Fellow"}]',
                '1b:["$","p",null,{"children":"MLH Fellowship · Internship"}]',
                '1c:["$","p",null,{"children":"May 2022 - Aug 2022 · 4 mos"}]',
                '1d:["$","p",null,{"children":"MLH Prep Fellow"}]',
                '1e:["$","p",null,{"children":"MLH Fellowship · Internship"}]',
                '1f:["$","p",null,{"children":"Jan 2022 · 1 mo"}]',
                '20:["$","p",null,{"children":"Google Summer of Code"}]',
                '21:["$","p",null,{"children":"CHAOSS"}]',
                '22:["$","p",null,{"children":"May 2021 - Aug 2021 · 4 mos"}]',
            ]
        )
    ).to_payload("profileCardsExperienceOnly")
    sections = RscDocument.parse(
        "\n".join(
            [
                '0:["$","div",null,{"children":["$L8","$L9","$La","$Lb",'
                '"$Lc","$Ld","$Le","$Lf","$L10","$L11"]}]',
                '8:["$","h2",null,{"children":"Education"}]',
                '9:["$","p",null,{"children":"VESIT"}]',
                'a:["$","p",null,{"children":"BE, Computer Engineering"}]',
                'b:["$","p",null,{"children":"2019 - 2023"}]',
                'c:["$","h2",null,{"children":"Connected apps"}]',
                'd:["$","p",null,{"children":"Certified Kubernetes Developer"}]',
                'e:["$","p",null,{"children":"The Linux Foundation"}]',
                'f:["$","p",null,{"children":"Issued Dec 2024 · Expires Dec 2026"}]',
                '10:["$","p",null,{"children":"Credential ID LF-123"}]',
                '11:["$","h2",null,{"children":"Projects"}]',
            ]
        )
    ).to_payload("profileCardsBelowActivityPart1WithoutExp")
    language = RscDocument.parse(
        "\n".join(
            [
                '0:["$","div",null,{"children":[]}]',
                '5:["$","h2",null,{"children":"Profile language"}]',
                '6:["$","p",null,{"children":"English"}]',
                '7:["$","aside",null,{"children":["$L5","$L6"]}]',
            ]
        )
    ).to_payload("profile-main-sidebar")
    profile_ref = parse_linkedin_profile_url("https://www.linkedin.com/in/dhruv-sachdev/")

    result = LinkedInNormalizer().normalize([main, experience, sections, language], profile_ref)

    assert len(result.experience) == 7
    assert [item.company_name for item in result.experience[1:4]] == [
        "BeyondIRR",
        "BeyondIRR",
        "BeyondIRR",
    ]
    assert result.experience[1].title == "Senior Software Engineer"
    assert result.experience[2].title == "Software Development Engineer"
    assert result.experience[3].title == "Software Development Intern"
    assert result.experience[5].title == "MLH Prep Fellow"
    assert result.experience[5].date_range.start.month == 1
    assert result.education[0].school_name == "VESIT"
    assert result.certifications[0].name == "Certified Kubernetes Developer"
    assert result.certifications[0].license_number == "LF-123"
    assert result.languages[0].name == "English"
