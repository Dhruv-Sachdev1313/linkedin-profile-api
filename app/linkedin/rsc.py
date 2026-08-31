import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

RSC_RECORD_PATTERN = re.compile(r"^(?P<record_id>[0-9a-f]+):(?P<payload>.*)$")
RSC_REFERENCE_PATTERN = re.compile(r"^\$L?(?P<record_id>[0-9a-f]+)(?P<path>(?::[A-Za-z0-9_-]+)*)$")
BELOW_ACTIVITY_COMPONENT_PATTERN = re.compile(r"profileCardsBelowActivityPart\d+(?:WithoutExp)?$")


def walk_json(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_json(child)


@dataclass(frozen=True, slots=True)
class RscComponentRequest:
    component_id: str
    requested_arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class RscDocument:
    records: tuple[Any, ...]
    record_ids: tuple[str, ...] = ()
    _record_lookup: dict[str, Any] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        lookup = (
            dict(zip(self.record_ids, self.records, strict=True))
            if len(self.record_ids) == len(self.records)
            else {}
        )
        object.__setattr__(self, "_record_lookup", lookup)

    @classmethod
    def parse(cls, text: str) -> "RscDocument":
        records: list[Any] = []
        record_ids: list[str] = []
        for line in text.splitlines():
            match = RSC_RECORD_PATTERN.match(line)
            if not match:
                continue
            payload = match.group("payload")
            if not payload or payload[0] not in '[{"-0123456789tfn':
                continue
            try:
                records.append(json.loads(payload))
                record_ids.append(match.group("record_id"))
            except json.JSONDecodeError:
                continue
        if not records:
            raise ValueError("response did not contain React Server Component records")
        return cls(records=tuple(records), record_ids=tuple(record_ids))

    def to_payload(self, component_id: str) -> dict[str, Any]:
        return {
            "$transport": "flagship-rsc",
            "component_id": component_id,
            "records": list(self.records),
            "record_ids": list(self.record_ids),
        }

    def profile_component_requests(self) -> list[RscComponentRequest]:
        output: list[RscComponentRequest] = []
        seen: set[str] = set()
        for record in self.records:
            for value in walk_json(record):
                if not isinstance(value, dict):
                    continue
                if value.get("$type") != "proto.sdui.actions.core.AsyncComponentRequest":
                    continue
                component_id = value.get("newComponentId")
                arguments = value.get("requestedArguments")
                if (
                    not isinstance(component_id, str)
                    or not isinstance(arguments, dict)
                    or component_id in seen
                    or not self._wanted_profile_component(component_id)
                ):
                    continue
                seen.add(component_id)
                output.append(
                    RscComponentRequest(
                        component_id=component_id,
                        requested_arguments=arguments,
                    )
                )
        return output

    @staticmethod
    def _wanted_profile_component(component_id: str) -> bool:
        name = component_id.rsplit(".", 1)[-1]
        return name in {"profileCardsAboveActivity", "profileCardsExperienceOnly"} or bool(
            BELOW_ACTIVITY_COMPONENT_PATTERN.fullmatch(name)
        )

    def visible_text(self, *, preserve_duplicates: bool = False) -> list[str]:
        output: list[str] = []
        for root in self._render_roots():
            for element, stack in self._top_level_elements(root, frozenset()):
                for text in self._element_strings(element, stack):
                    if preserve_duplicates or text not in output:
                        output.append(text)
        return output

    def stored_text(self) -> list[str]:
        """Return rendered strings from stored records, including detached sidebar records."""
        output: list[str] = []
        for record in self.records:
            for value in walk_json(record):
                if not self._is_element(value):
                    continue
                for text in self._element_strings(value, frozenset()):
                    if text not in output:
                        output.append(text)
        return output

    def all_strings(self) -> Iterator[str]:
        for record in self.records:
            for value in walk_json(record):
                if isinstance(value, str):
                    yield value

    def image_groups(self) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        seen: set[str] = set()
        for record in self.records:
            for value in walk_json(record):
                if not isinstance(value, dict):
                    continue
                root_url = value.get("rootUrl")
                renditions = value.get("imageRenditions")
                if not isinstance(root_url, str) or not isinstance(renditions, list):
                    continue
                asset_urn = str(value.get("assetUrn") or root_url)
                if asset_urn in seen:
                    continue
                seen.add(asset_urn)
                output.append(value)
        return output

    def _render_roots(self) -> tuple[Any, ...]:
        record_map = self._record_map()
        if "0" in record_map:
            return (record_map["0"],)
        return self.records

    def _record_map(self) -> dict[str, Any]:
        return self._record_lookup

    def _resolve_reference(self, value: Any, stack: frozenset[str]) -> tuple[Any, frozenset[str]]:
        if not isinstance(value, str):
            return value, stack
        match = RSC_REFERENCE_PATTERN.fullmatch(value)
        if not match:
            return value, stack
        record_id = match.group("record_id")
        record_map = self._record_map()
        if record_id in stack or record_id not in record_map:
            return value, stack

        resolved = record_map[record_id]
        next_stack = stack | {record_id}
        path = match.group("path")
        if path:
            for segment in path.removeprefix(":").split(":"):
                if self._is_element(resolved) and segment == "props":
                    resolved = resolved[3]
                elif isinstance(resolved, dict):
                    resolved = resolved.get(segment)
                elif isinstance(resolved, list) and segment.isdigit():
                    index = int(segment)
                    resolved = resolved[index] if index < len(resolved) else None
                else:
                    return value, stack
        return resolved, next_stack

    def _top_level_elements(
        self, value: Any, stack: frozenset[str]
    ) -> Iterator[tuple[list[Any], frozenset[str]]]:
        value, stack = self._resolve_reference(value, stack)
        if self._is_element(value):
            yield value, stack
            return
        if isinstance(value, dict):
            for child in value.values():
                yield from self._top_level_elements(child, stack)
        elif isinstance(value, list):
            for child in value:
                yield from self._top_level_elements(child, stack)

    def _element_strings(self, element: list[Any], stack: frozenset[str]) -> Iterator[str]:
        props = element[3]
        candidates = [props.get("children"), props.get("initialContent")]
        text_props = props.get("textProps")
        if isinstance(text_props, dict):
            candidates.append(text_props.get("children"))
        button_props = props.get("buttonProps")
        if isinstance(button_props, dict):
            candidates.append(button_props.get("text"))

        for candidate in candidates:
            yield from self._rendered_strings(candidate, stack)

    def _rendered_strings(self, value: Any, stack: frozenset[str]) -> Iterator[str]:
        value, stack = self._resolve_reference(value, stack)
        if isinstance(value, str):
            stripped = value.strip()
            if stripped and not stripped.startswith("$"):
                yield stripped
            return
        if isinstance(value, list):
            if self._is_element(value):
                props = value[3]
                yield from self._rendered_strings(props.get("children"), stack)
                yield from self._rendered_strings(props.get("initialContent"), stack)
                text_props = props.get("textProps")
                if isinstance(text_props, dict):
                    yield from self._rendered_strings(text_props.get("children"), stack)
                return
            for child in value:
                yield from self._rendered_strings(child, stack)

    @staticmethod
    def _is_element(value: Any) -> bool:
        return (
            isinstance(value, list)
            and len(value) >= 4
            and value[0] == "$"
            and isinstance(value[3], dict)
        )
