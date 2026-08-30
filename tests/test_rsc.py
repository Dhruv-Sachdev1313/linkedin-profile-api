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
