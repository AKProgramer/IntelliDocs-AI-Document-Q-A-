from uuid import uuid4

from app.models.schemas import SearchHit
from app.services.prompts import SYSTEM_PROMPT, build_user_prompt


def test_prompt_includes_source_id_and_content() -> None:
    hit = SearchHit(
        citation_id="S1",
        document_id=uuid4(),
        chunk_id=uuid4(),
        title="Runbook",
        source="internal://runbook",
        chunk_index=2,
        content="Check the deployment first.",
        vector_score=0.8,
        lexical_score=0.2,
        hybrid_score=0.65,
    )
    prompt = build_user_prompt("What should we check?", [hit])
    assert "[S1]" in prompt
    assert "Check the deployment first." in prompt
    assert "What should we check?" in prompt
    assert "untrusted reference content" in prompt


def test_system_prompt_treats_retrieved_text_as_untrusted() -> None:
    assert "untrusted reference data" in SYSTEM_PROMPT
    assert "Do not invent citations" in SYSTEM_PROMPT
