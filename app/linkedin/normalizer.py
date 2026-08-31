import re
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

from app.linkedin.rsc import RscDocument, walk_json
from app.models import (
    Certification,
    DateRange,
    Education,
    Experience,
    Language,
    LinkedInProfile,
    PartialDate,
    ProfileImage,
    Skill,
)
from app.profile_url import LinkedInProfileRef

JsonObject = dict[str, Any]
RSC_TRANSPORT = "flagship-rsc"
PROFILE_URN_PATTERN = re.compile(
    r"urn(?::|%3A)li(?::|%3A)(?:fsd_profile|member)(?::|%3A)(ACo[A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
DATE_TOKEN_PATTERN = re.compile(
    r"(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(\d{4})",
    re.IGNORECASE,
)
SECTION_HEADINGS = {
    "About",
    "Activity",
    "Connected apps",
    "Experience",
    "Education",
    "Featured",
    "Skills",
    "Licenses & certifications",
    "Certifications",
    "Languages",
    "Projects",
    "Public profile & URL",
    "Interests",
}
SECTION_COUNT_PATTERN = re.compile(r"\s*\(\d+\)$")
DURATION_ONLY_PATTERN = re.compile(
    r"^(?:\d+\s+yrs?)(?:\s+\d+\s+mos?)?$|^\d+\s+mos?$",
    re.IGNORECASE,
)
EMPLOYMENT_TYPES = {
    "apprenticeship",
    "contract",
    "freelance",
    "full time",
    "full-time",
    "internship",
    "part-time",
    "seasonal",
    "self-employed",
    "temporary",
    "trainee",
}


def _walk(value: Any) -> Iterator[JsonObject]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _dig(value: Any, *path: str) -> Any:
    current = value
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _first(value: JsonObject, paths: Iterable[tuple[str, ...]]) -> Any:
    for path in paths:
        candidate = _dig(value, *path)
        if candidate not in (None, "", [], {}):
            return candidate
    return None


def _text(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, dict):
        for key in ("text", "localizedName", "name", "value"):
            candidate = _text(value.get(key))
            if candidate:
                return candidate
    return None


def _entity_type(value: JsonObject) -> str:
    return str(value.get("$type") or value.get("__typename") or "").lower()


def _partial_date(value: Any) -> PartialDate | None:
    if not isinstance(value, dict):
        return None
    year = value.get("year")
    month = value.get("month")
    day = value.get("day")
    if not any(isinstance(item, int) for item in (year, month, day)):
        return None
    return PartialDate(
        year=year if isinstance(year, int) else None,
        month=month if isinstance(month, int) else None,
        day=day if isinstance(day, int) else None,
    )


def _date_range(value: JsonObject) -> DateRange | None:
    period = _first(
        value,
        (
            ("timePeriod",),
            ("dateRange",),
            ("dateRange", "dateRange"),
        ),
    )
    if not isinstance(period, dict):
        return None
    start = _partial_date(period.get("startDate") or period.get("start"))
    end = _partial_date(period.get("endDate") or period.get("end"))
    if not start and not end:
        return None
    return DateRange(start=start, end=end, is_current=end is None)


def _linkedin_company_url(value: JsonObject) -> str | None:
    identifier = _first(
        value,
        (
            ("companyDetails", "company", "publicIdentifier"),
            ("company", "publicIdentifier"),
            ("companyPublicIdentifier",),
        ),
    )
    text = _text(identifier)
    return f"https://www.linkedin.com/company/{text}/" if text else None


def _linkedin_school_url(value: JsonObject) -> str | None:
    identifier = _first(
        value,
        (
            ("school", "publicIdentifier"),
            ("schoolDetails", "school", "publicIdentifier"),
            ("schoolPublicIdentifier",),
        ),
    )
    text = _text(identifier)
    return f"https://www.linkedin.com/school/{text}/" if text else None


def _images(objects: list[JsonObject]) -> list[ProfileImage]:
    results: list[ProfileImage] = []
    seen: set[str] = set()
    for obj in objects:
        root_url = obj.get("rootUrl")
        artifacts = obj.get("artifacts")
        if not isinstance(root_url, str) or not isinstance(artifacts, list):
            continue
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            segment = artifact.get("fileIdentifyingUrlPathSegment")
            if not isinstance(segment, str):
                continue
            url = f"{root_url}{segment}"
            if url in seen:
                continue
            seen.add(url)
            results.append(
                ProfileImage(
                    url=url,
                    width=artifact.get("width") if isinstance(artifact.get("width"), int) else None,
                    height=(
                        artifact.get("height") if isinstance(artifact.get("height"), int) else None
                    ),
                )
            )
    return sorted(results, key=lambda image: (image.width or 0, image.height or 0), reverse=True)


def _dedupe_by(items: Iterable[Any], key: Any) -> list[Any]:
    output: list[Any] = []
    seen: set[Any] = set()
    for item in items:
        marker = key(item)
        if marker in seen:
            continue
        seen.add(marker)
        output.append(item)
    return output


def _rsc_documents(payloads: Iterable[Any]) -> list[tuple[str, RscDocument]]:
    output: list[tuple[str, RscDocument]] = []
    for payload in payloads:
        if not isinstance(payload, dict) or payload.get("$transport") != RSC_TRANSPORT:
            continue
        component_id = payload.get("component_id")
        records = payload.get("records")
        record_ids = payload.get("record_ids")
        if isinstance(component_id, str) and isinstance(records, list):
            output.append(
                (
                    component_id,
                    RscDocument(
                        records=tuple(records),
                        record_ids=(
                            tuple(record_ids)
                            if isinstance(record_ids, list)
                            and all(isinstance(value, str) for value in record_ids)
                            else ()
                        ),
                    ),
                )
            )
    return output


def _rsc_identity(
    documents: list[tuple[str, RscDocument]], identifier: str
) -> tuple[str | None, str | None, str]:
    first_name: str | None = None
    last_name: str | None = None
    for _, document in documents:
        for record in document.records:
            for obj in _walk(record):
                if obj.get("vanityName") != identifier:
                    continue
                given_name = _text(obj.get("givenName"))
                family_name = _text(obj.get("familyName"))
                if given_name or family_name:
                    first_name = given_name
                    last_name = family_name
                    break
            if first_name or last_name:
                break
        if first_name or last_name:
            break

    main_text = documents[0][1].visible_text() if documents else []
    titled_name = next(
        (
            text.removesuffix(" | LinkedIn").strip()
            for text in main_text
            if text.endswith(" | LinkedIn")
        ),
        None,
    )
    full_name = " ".join(part for part in (first_name, last_name) if part) or titled_name
    return first_name, last_name, full_name or identifier


def _rsc_member_urn(documents: list[tuple[str, RscDocument]]) -> str | None:
    identifiers: Counter[str] = Counter()
    for _, document in documents:
        for value in document.all_strings():
            for match in PROFILE_URN_PATTERN.finditer(unquote(value)):
                identifiers[match.group(1)] += 1
    if not identifiers:
        return None
    member_id, _ = identifiers.most_common(1)[0]
    return f"urn:li:fsd_profile:{member_id}"


def _rsc_headline(main_text: list[str], full_name: str) -> str | None:
    try:
        name_index = main_text.index(full_name)
    except ValueError:
        return None
    ignored = {"Connect", "Pending", "Follow", "Following", "Message", "More"}
    for candidate in main_text[name_index + 1 : name_index + 6]:
        if candidate not in ignored and not candidate.startswith("·"):
            return candidate
    return None


def _rsc_location(main_text: list[str]) -> str | None:
    try:
        contact_index = main_text.index("Contact info")
    except ValueError:
        return None
    candidates = [
        value
        for value in main_text[max(0, contact_index - 8) : contact_index]
        if value not in {"·", "· 1st", "· 2nd", "· 3rd"}
    ]
    for candidate in reversed(candidates):
        if "," in candidate or candidate.startswith("Greater "):
            return candidate
    return candidates[-1] if candidates else None


def _rsc_about_and_top_skills(
    documents: list[tuple[str, RscDocument]],
) -> tuple[str | None, list[Skill]]:
    about: str | None = None
    skills: list[Skill] = []
    for component_id, document in documents:
        if not component_id.endswith("profileCardsAboveActivity"):
            continue
        text = document.visible_text(preserve_duplicates=True)
        try:
            about_index = text.index("About")
        except ValueError:
            about_index = -1
        about_end = next(
            (
                index
                for index in range(about_index + 1, len(text))
                if text[index] in {"Top skills", "Featured", "Activity"}
            ),
            len(text),
        )
        if about_index < 0:
            continue
        prose = [value for value in text[about_index + 1 : about_end] if len(value) >= 40]
        if prose:
            about = "\n\n".join(prose)
        try:
            skill_index = text.index("Top skills")
        except ValueError:
            continue
        if skill_index + 1 < len(text):
            for name in text[skill_index + 1].split(" • "):
                stripped = name.strip()
                if stripped:
                    skills.append(Skill(name=stripped))
    return about, _dedupe_by(skills, lambda item: item.name.casefold())


def _rsc_profile_images(documents: list[tuple[str, RscDocument]]) -> list[ProfileImage]:
    candidates: list[tuple[int, JsonObject]] = []
    for _, document in documents:
        for record in document.records:
            for value in walk_json(record):
                if (
                    not isinstance(value, list)
                    or len(value) < 4
                    or value[0] != "$"
                    or not isinstance(value[3], dict)
                ):
                    continue
                props = value[3]
                render_payload = props.get("renderPayload")
                if not isinstance(render_payload, dict):
                    continue
                root_url = render_payload.get("rootUrl")
                renditions = render_payload.get("imageRenditions")
                if not isinstance(root_url, str) or not isinstance(renditions, list):
                    continue
                if "profile-displayphoto" not in root_url:
                    continue
                display_width = props.get("width")
                rank = 10 if display_width == "fillAvailable" else 8 if display_width == "4x" else 1
                candidates.append((rank, render_payload))
    if not candidates:
        return []
    selected = max(candidates, key=lambda candidate: candidate[0])[1]
    root_url = str(selected["rootUrl"])
    output: list[ProfileImage] = []
    for rendition in selected.get("imageRenditions", []):
        if not isinstance(rendition, dict):
            continue
        suffix = rendition.get("suffixUrl")
        if not isinstance(suffix, str):
            continue
        output.append(
            ProfileImage(
                url=f"{root_url}{suffix}",
                width=(rendition.get("width") if isinstance(rendition.get("width"), int) else None),
                height=(
                    rendition.get("height") if isinstance(rendition.get("height"), int) else None
                ),
            )
        )
    return sorted(output, key=lambda image: (image.width or 0, image.height or 0), reverse=True)


def _section_lines(documents: list[tuple[str, RscDocument]], headings: set[str]) -> list[list[str]]:
    output: list[list[str]] = []
    for _, document in documents:
        text = document.visible_text(preserve_duplicates=True)
        for index, value in enumerate(text):
            heading = _section_heading(value)
            if heading not in headings:
                continue
            end = len(text)
            for next_index in range(index + 1, len(text)):
                if _section_heading(text[next_index]) in SECTION_HEADINGS:
                    end = next_index
                    break
            output.append(text[index + 1 : end])
    return output


def _section_heading(value: str) -> str | None:
    normalized = SECTION_COUNT_PATTERN.sub("", value).strip()
    if normalized == "Profile language":
        return "Languages"
    return normalized if normalized in SECTION_HEADINGS else None


def _clean_section_lines(lines: list[str]) -> list[str]:
    output: list[str] = []
    for value in lines:
        stripped = value.strip()
        lowered = stripped.casefold()
        if (
            not stripped
            or stripped in {"·", ","}
            or lowered.endswith(" logo")
            or lowered.startswith(("show all", "add ", "edit ", "loading", "view "))
            or lowered in {"message", "more", "follow", "connect"}
        ):
            continue
        output.append(stripped)
    return output


def _partial_date_from_match(match: re.Match[str]) -> PartialDate:
    month_name, year = match.groups()
    month = MONTHS.get(month_name[:3].casefold()) if month_name else None
    return PartialDate(year=int(year), month=month)


def _rsc_date_range(value: str) -> DateRange | None:
    normalized = value.replace("–", "-").replace("—", "-")
    matches = list(DATE_TOKEN_PATTERN.finditer(normalized))
    if not matches:
        return None
    start = _partial_date_from_match(matches[0])
    end = _partial_date_from_match(matches[1]) if len(matches) > 1 else None
    is_current = "present" in normalized.casefold()
    return DateRange(start=start, end=None if is_current else end, is_current=is_current)


def _looks_like_timeline(value: str) -> bool:
    normalized = value.replace("–", "-").replace("—", "-")
    if value.casefold().startswith(("issued ", "expires ")):
        return False
    if not DATE_TOKEN_PATTERN.search(normalized):
        return False
    return " - " in normalized or bool(
        re.search(r"·\s*\d+\s+(?:yrs?|mos?)\b", normalized, re.IGNORECASE)
    )


def _looks_like_description(value: str) -> bool:
    return value.lstrip().startswith(("-", "•"))


def _looks_like_attachment(value: str) -> bool:
    return value.casefold().endswith((".pdf", ".png", ".jpg", ".jpeg"))


def _looks_like_skill_summary(value: str) -> bool:
    return bool(re.search(r"\band \+\d+ skills$", value, re.IGNORECASE))


def _experience_header_start(lines: list[str], timeline_index: int) -> int:
    start = timeline_index
    while start > 0 and timeline_index - start < 4:
        candidate = lines[start - 1]
        if (
            _looks_like_timeline(candidate)
            or _looks_like_description(candidate)
            or _looks_like_attachment(candidate)
            or _looks_like_skill_summary(candidate)
        ):
            break
        start -= 1
    return start


def _rsc_experiences(documents: list[tuple[str, RscDocument]]) -> list[Experience]:
    output: list[Experience] = []
    for block in _section_lines(documents, {"Experience"}):
        lines = _clean_section_lines(block)
        timeline_indexes = [
            index for index, value in enumerate(lines) if _looks_like_timeline(value)
        ]
        header_starts = [
            _experience_header_start(lines, timeline_index) for timeline_index in timeline_indexes
        ]
        group_company: str | None = None
        for role_index, timeline_index in enumerate(timeline_indexes):
            header = lines[header_starts[role_index] : timeline_index]
            if not header:
                continue

            title: str | None = None
            company_name: str | None = None
            employment_type: str | None = None
            if len(header) >= 4 and DURATION_ONLY_PATTERN.fullmatch(header[-3]):
                group_company = header[-4]
                title = header[-2]
                employment_type = header[-1]
                company_name = group_company
            elif len(header) >= 3 and DURATION_ONLY_PATTERN.fullmatch(header[-2]):
                group_company = header[-3]
                title = header[-1]
                company_name = group_company
            elif len(header) >= 2 and " · " in header[-1]:
                title = header[-2]
                company_parts = [part.strip() for part in header[-1].split(" · ") if part.strip()]
                company_name = company_parts[0] if company_parts else header[-1]
                employment_type = company_parts[1] if len(company_parts) > 1 else None
                group_company = None
            elif group_company and len(header) >= 2 and header[-1].casefold() in EMPLOYMENT_TYPES:
                title = header[-2]
                company_name = group_company
                employment_type = header[-1]
            elif group_company:
                title = header[-1]
                company_name = group_company
            elif len(header) >= 2:
                title = header[-2]
                company_name = header[-1]
                group_company = None

            if not title:
                continue

            content_end = (
                header_starts[role_index + 1] if role_index + 1 < len(header_starts) else len(lines)
            )
            content = lines[timeline_index + 1 : content_end]
            description_lines = [line for line in content if _looks_like_description(line)]
            location = next(
                (
                    line
                    for line in content
                    if not _looks_like_description(line)
                    and not _looks_like_attachment(line)
                    and not _looks_like_skill_summary(line)
                    and not DURATION_ONLY_PATTERN.fullmatch(line)
                ),
                None,
            )
            output.append(
                Experience(
                    title=title,
                    company_name=company_name,
                    employment_type=employment_type,
                    location=location,
                    description="\n".join(description_lines) or None,
                    date_range=_rsc_date_range(lines[timeline_index]),
                )
            )
    return _dedupe_by(
        output,
        lambda item: (
            item.title,
            item.company_name,
            item.date_range.start.year if item.date_range and item.date_range.start else None,
        ),
    )


def _rsc_educations(documents: list[tuple[str, RscDocument]]) -> list[Education]:
    output: list[Education] = []
    for block in _section_lines(documents, {"Education"}):
        lines = _clean_section_lines(block)
        for index, value in enumerate(lines):
            if not _looks_like_timeline(value):
                continue
            preceding = [line for line in lines[max(0, index - 3) : index] if len(line) <= 180]
            if not preceding:
                continue
            school_name = preceding[-2] if len(preceding) >= 2 else preceding[-1]
            degree = preceding[-1] if len(preceding) >= 2 else None
            output.append(
                Education(
                    school_name=school_name,
                    degree_name=degree,
                    date_range=_rsc_date_range(value),
                )
            )
    return _dedupe_by(output, lambda item: (item.school_name, item.degree_name))


def _rsc_certifications(documents: list[tuple[str, RscDocument]]) -> list[Certification]:
    output: list[Certification] = []
    blocks = _section_lines(documents, {"Licenses & certifications", "Certifications"})
    if not blocks:
        blocks = [
            document.visible_text(preserve_duplicates=True)
            for _, document in documents
            if any(value.casefold().startswith("issued ") for value in document.visible_text())
        ]
    for block in blocks:
        lines = _clean_section_lines(block)
        for index, value in enumerate(lines):
            if not value.casefold().startswith("issued "):
                continue
            preceding = lines[max(0, index - 2) : index]
            if not preceding:
                continue
            name = preceding[-2] if len(preceding) >= 2 else preceding[-1]
            authority = preceding[-1] if len(preceding) >= 2 else None
            credential = next(
                (line for line in lines[index + 1 : index + 4] if line.startswith("Credential ID")),
                None,
            )
            output.append(
                Certification(
                    name=name,
                    authority=authority,
                    license_number=(
                        credential.removeprefix("Credential ID").strip() if credential else None
                    ),
                    date_range=_rsc_date_range(value),
                )
            )
    return _dedupe_by(output, lambda item: (item.name, item.authority))


def _rsc_languages(documents: list[tuple[str, RscDocument]]) -> list[Language]:
    output: list[Language] = []
    for block in _section_lines(documents, {"Languages"}):
        lines = _clean_section_lines(block)
        block_output: list[Language] = []
        for index, value in enumerate(lines):
            if "proficiency" not in value.casefold() or index == 0:
                continue
            block_output.append(Language(name=lines[index - 1], proficiency=value))
        if not block_output:
            for value in lines:
                if len(value) <= 80 and value.casefold() not in {"show all", "add language"}:
                    block_output.append(Language(name=value))
        output.extend(block_output)
    if not output:
        for _, document in documents:
            lines = document.stored_text()
            try:
                heading_index = lines.index("Profile language")
            except ValueError:
                continue
            for value in lines[heading_index + 1 : heading_index + 5]:
                if value not in {"Public profile & URL", "English (English)"}:
                    output.append(Language(name=value))
                    break
    return _dedupe_by(output, lambda item: item.name.casefold())


def _rsc_skills(documents: list[tuple[str, RscDocument]]) -> list[Skill]:
    output: list[Skill] = []
    for block in _section_lines(documents, {"Skills"}):
        for value in _clean_section_lines(block):
            lowered = value.casefold()
            if "endorsement" in lowered or len(value) > 120:
                continue
            for name in value.split(" • "):
                stripped = name.strip()
                if stripped:
                    output.append(Skill(name=stripped))
    if not output:
        for _, document in documents:
            if not any(
                value.startswith("Skills") and value.endswith("-count")
                for value in document.all_strings()
            ):
                continue
            lines = _clean_section_lines(document.visible_text(preserve_duplicates=True))
            counts = Counter(lines)
            output.extend(
                Skill(name=value) for value in lines if counts[value] == 1 and len(value) <= 120
            )
    return _dedupe_by(output, lambda item: item.name.casefold())


class LinkedInNormalizer:
    """Maps Voyager JSON or Flagship RSC records into our stable public schema."""

    def normalize(
        self, payloads: Iterable[Any], profile_ref: LinkedInProfileRef
    ) -> LinkedInProfile:
        payload_list = list(payloads)
        documents = _rsc_documents(payload_list)
        if documents:
            return self._normalize_rsc(documents, profile_ref)

        objects = [obj for payload in payload_list for obj in _walk(payload)]
        profile = self._select_profile(objects, profile_ref.public_identifier)

        first_name = _text(profile.get("firstName"))
        last_name = _text(profile.get("lastName"))
        full_name = _text(profile.get("fullName")) or " ".join(
            part for part in (first_name, last_name) if part
        )
        if not full_name:
            full_name = profile_ref.public_identifier

        experiences = self._experiences(objects)
        educations = self._educations(objects)
        skills = self._skills(objects)
        certifications = self._certifications(objects)
        languages = self._languages(objects)

        return LinkedInProfile(
            linkedin_url=profile_ref.canonical_url,
            public_identifier=(
                _text(profile.get("publicIdentifier")) or profile_ref.public_identifier
            ),
            linkedin_urn=_text(profile.get("entityUrn") or profile.get("trackingUrn")),
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            headline=_text(profile.get("headline")),
            location=_text(
                _first(
                    profile,
                    (
                        ("geoLocationName",),
                        ("locationName",),
                        ("geoLocation", "geo", "defaultLocalizedNameWithoutCountryName"),
                        ("geoLocation", "geo", "defaultLocalizedName"),
                    ),
                )
            ),
            about=_text(profile.get("summary") or profile.get("about")),
            profile_images=_images(objects),
            experience=experiences,
            education=educations,
            skills=skills,
            certifications=certifications,
            languages=languages,
            fetched_at=datetime.now(UTC),
        )

    @staticmethod
    def _normalize_rsc(
        documents: list[tuple[str, RscDocument]], profile_ref: LinkedInProfileRef
    ) -> LinkedInProfile:
        first_name, last_name, full_name = _rsc_identity(documents, profile_ref.public_identifier)
        main_text = documents[0][1].visible_text()
        about, top_skills = _rsc_about_and_top_skills(documents)
        skills = _dedupe_by(
            [*top_skills, *_rsc_skills(documents)],
            lambda item: item.name.casefold(),
        )
        return LinkedInProfile(
            linkedin_url=profile_ref.canonical_url,
            public_identifier=profile_ref.public_identifier,
            linkedin_urn=_rsc_member_urn(documents),
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            headline=_rsc_headline(main_text, full_name),
            location=_rsc_location(main_text),
            about=about,
            profile_images=_rsc_profile_images(documents),
            experience=_rsc_experiences(documents),
            education=_rsc_educations(documents),
            skills=skills,
            certifications=_rsc_certifications(documents),
            languages=_rsc_languages(documents),
            fetched_at=datetime.now(UTC),
        )

    @staticmethod
    def _select_profile(objects: list[JsonObject], identifier: str) -> JsonObject:
        def score(obj: JsonObject) -> int:
            entity_type = _entity_type(obj)
            result = 0
            if entity_type.endswith("profile") or ".profile" in entity_type:
                result += 5
            if obj.get("publicIdentifier") == identifier:
                result += 10
            for key in ("firstName", "lastName", "headline", "summary"):
                if obj.get(key):
                    result += 1
            return result

        return max(objects, key=score, default={})

    @staticmethod
    def _experiences(objects: list[JsonObject]) -> list[Experience]:
        items: list[Experience] = []
        for obj in objects:
            entity_type = _entity_type(obj)
            title = _text(obj.get("title"))
            if "position" not in entity_type or "group" in entity_type or not title:
                continue
            company_name = _text(
                _first(
                    obj,
                    (
                        ("companyName",),
                        ("companyDetails", "company", "name"),
                        ("company", "name"),
                    ),
                )
            )
            items.append(
                Experience(
                    title=title,
                    company_name=company_name,
                    employment_type=_text(obj.get("employmentType")),
                    location=_text(obj.get("locationName") or obj.get("location")),
                    description=_text(obj.get("description")),
                    date_range=_date_range(obj),
                    company_linkedin_url=_linkedin_company_url(obj),
                )
            )
        return _dedupe_by(
            items,
            lambda item: (
                item.title,
                item.company_name,
                item.date_range.start.year if item.date_range and item.date_range.start else None,
            ),
        )

    @staticmethod
    def _educations(objects: list[JsonObject]) -> list[Education]:
        items: list[Education] = []
        for obj in objects:
            entity_type = _entity_type(obj)
            school_name = _text(
                _first(
                    obj,
                    (
                        ("schoolName",),
                        ("school", "name"),
                        ("schoolDetails", "school", "name"),
                    ),
                )
            )
            if "education" not in entity_type or "view" in entity_type or not school_name:
                continue
            items.append(
                Education(
                    school_name=school_name,
                    degree_name=_text(obj.get("degreeName") or obj.get("degree")),
                    field_of_study=_text(obj.get("fieldOfStudy")),
                    description=_text(obj.get("description") or obj.get("activities")),
                    date_range=_date_range(obj),
                    school_linkedin_url=_linkedin_school_url(obj),
                )
            )
        return _dedupe_by(
            items, lambda item: (item.school_name, item.degree_name, item.field_of_study)
        )

    @staticmethod
    def _skills(objects: list[JsonObject]) -> list[Skill]:
        items: list[Skill] = []
        for obj in objects:
            entity_type = _entity_type(obj)
            name = _text(obj.get("name") or obj.get("skillName"))
            if "skill" not in entity_type or "view" in entity_type or not name:
                continue
            count = obj.get("endorsementCount")
            items.append(
                Skill(name=name, endorsement_count=count if isinstance(count, int) else None)
            )
        return _dedupe_by(items, lambda item: item.name.casefold())

    @staticmethod
    def _certifications(objects: list[JsonObject]) -> list[Certification]:
        items: list[Certification] = []
        for obj in objects:
            entity_type = _entity_type(obj)
            name = _text(obj.get("name"))
            if "certification" not in entity_type or "view" in entity_type or not name:
                continue
            items.append(
                Certification(
                    name=name,
                    authority=_text(obj.get("authority") or obj.get("companyName")),
                    license_number=_text(obj.get("licenseNumber")),
                    credential_url=_text(obj.get("url") or obj.get("credentialUrl")),
                    date_range=_date_range(obj),
                )
            )
        return _dedupe_by(items, lambda item: (item.name, item.authority))

    @staticmethod
    def _languages(objects: list[JsonObject]) -> list[Language]:
        items: list[Language] = []
        for obj in objects:
            entity_type = _entity_type(obj)
            name = _text(obj.get("name"))
            if "language" not in entity_type or "view" in entity_type or not name:
                continue
            items.append(Language(name=name, proficiency=_text(obj.get("proficiency"))))
        return _dedupe_by(items, lambda item: item.name.casefold())
