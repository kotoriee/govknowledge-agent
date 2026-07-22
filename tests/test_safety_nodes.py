from dataclasses import dataclass

from app.graph.nodes import guard_input_context, guard_output, safety_refuse


@dataclass
class Decision:
    safe: bool
    categories: tuple[str, ...] = ()


class FakeGuard:
    def __init__(self, decision):
        self.decision = decision

    def review_input(self, question, docs):
        return self.decision

    def review_output(self, answer, question):
        return self.decision


def test_guard_input_context_blocks_unsafe_content(monkeypatch):
    monkeypatch.setattr(
        "app.graph.nodes.get_content_guard",
        lambda: FakeGuard(Decision(False, ("prompt_injection",))),
    )

    result = guard_input_context({"question": "attack", "retrieved_docs": []})

    assert result == {
        "status": "safety_blocked",
        "safety_categories": ["prompt_injection"],
    }


def test_guard_output_preserves_generated_status_when_safe(monkeypatch):
    monkeypatch.setattr(
        "app.graph.nodes.get_content_guard", lambda: FakeGuard(Decision(True))
    )

    result = guard_output({"question": "question", "answer": "answer"})

    assert result == {"status": "generated", "safety_categories": []}


def test_safety_refuse_does_not_expose_internal_category():
    result = safety_refuse(
        {"safety_categories": ["secret_exposure"], "answer": "sensitive text"}
    )

    assert result["status"] == "refused"
    assert result["citations"] == []
    assert "secret_exposure" not in result["answer"]
    assert "sensitive text" not in result["answer"]
