from app.linkedin.rsc import RscDocument


def test_parses_visible_text_and_discovers_only_profile_data_components() -> None:
    wanted = "com.linkedin.sdui.generated.profile.dsl.impl.profileCardsExperienceOnly"
    ignored = "com.linkedin.sdui.generated.profile.dsl.impl.profileCardsActivity"
    text = "\n".join(
        [
            '1:I["module",[],"default"]',
            '2:["$","p",null,{"children":["Experience"]}]',
            (
                '3:{"$type":"proto.sdui.actions.core.AsyncComponentRequest",'
                f'"newComponentId":"{wanted}","requestedArguments":{{"payload":{{}}}}}}'
            ),
            (
                '4:{"$type":"proto.sdui.actions.core.AsyncComponentRequest",'
                f'"newComponentId":"{ignored}","requestedArguments":{{"payload":{{}}}}}}'
            ),
        ]
    )

    document = RscDocument.parse(text)

    assert document.visible_text() == ["Experience"]
    assert [request.component_id for request in document.profile_component_requests()] == [wanted]


def test_resolves_flight_records_in_render_order_and_can_preserve_duplicates() -> None:
    text = "\n".join(
        [
            '0:["$","div",null,{"children":["$L4","$L2","$L3"]}]',
            '2:["$","p",null,{"children":"Full-time"}]',
            '3:["$","p",null,{"children":"Full-time"}]',
            '4:["$","p",null,{"children":"Experience"}]',
        ]
    )

    document = RscDocument.parse(text)

    assert document.visible_text() == ["Experience", "Full-time"]
    assert document.visible_text(preserve_duplicates=True) == [
        "Experience",
        "Full-time",
        "Full-time",
    ]
    assert document.to_payload("profile")["record_ids"] == ["0", "2", "3", "4"]
