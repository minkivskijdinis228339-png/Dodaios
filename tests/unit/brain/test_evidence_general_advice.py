from dodaios.brain.evidence_gate import check_evidence_domain


def _verdict(text):
    return check_evidence_domain(
        text,
        enabled=True,
        domains={"tasks": ["tasks", "aufgaben"]},
        capability_registry=None,
        domain_tool_map={},
    )


def test_general_advice_does_not_require_account_access():
    for text in (
        "What is the best way to organize tasks?",
        "Was ist der beste Weg, Aufgaben zu organisieren?",  # i18n-allow: German input fixture
    ):
        assert _verdict(text).kind == "pass", text


def test_personal_data_lookup_still_requires_evidence():
    for text in (
        "What is the best way to read my tasks today?",
        "What tasks do I have today?",
        "Was sind meine offenen Aufgaben?",
        "What is the best way to organize tasks? Show my tasks.",
        "What is the best way to organize tasks and list them?",
    ):
        assert _verdict(text).kind == "honest_refusal", text
