import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

RSC_RECORD_PATTERN = re.compile(r"^(?P<record_id>[0-9a-f]+):(?P<payload>.*)$")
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

    @classmethod
    def parse(cls, text: str) -> "RscDocument":
        records: list[Any] = []
        for line in text.splitlines():
            match = RSC_RECORD_PATTERN.match(line)
            if not match:
                continue
            payload = match.group("payload")
            if not payload or payload[0] not in '[{"-0123456789tfn':
                continue
            try:
                records.append(json.loads(payload))
            except json.JSONDecodeError:
                continue
        if not records:
            raise ValueError("response did not contain React Server Component records")
        return cls(records=tuple(records))

    def to_payload(self, component_id: str) -> dict[str, Any]:
        return {
            "$transport": "flagship-rsc",
            "component_id": component_id,
            "records": list(self.records),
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

    def visible_text(self) -> list[str]:
        output: list[str] = []
        for record in self.records:
            for value in walk_json(record):
                if not self._is_element(value):
                    continue
                props = value[3]
                candidates = [props.get("children")]
                text_props = props.get("textProps")
                if isinstance(text_props, dict):
                    candidates.append(text_props.get("children"))
                button_props = props.get("buttonProps")
                if isinstance(button_props, dict):
                    candidates.append(button_props.get("text"))
                for candidate in candidates:
                    for text in self._rendered_strings(candidate):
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

    @classmethod
    def _rendered_strings(cls, value: Any) -> Iterator[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped and not stripped.startswith("$"):
                yield stripped
            return
        if isinstance(value, list):
            if cls._is_element(value):
                props = value[3]
                yield from cls._rendered_strings(props.get("children"))
                text_props = props.get("textProps")
                if isinstance(text_props, dict):
                    yield from cls._rendered_strings(text_props.get("children"))
                return
            for child in value:
                yield from cls._rendered_strings(child)

    @staticmethod
    def _is_element(value: Any) -> bool:
        return (
            isinstance(value, list)
            and len(value) >= 4
            and value[0] == "$"
            and isinstance(value[3], dict)
        )
