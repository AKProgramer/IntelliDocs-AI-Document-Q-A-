import pytest

from app.config import settings
from app.services.ai_provider import AIServiceError, OpenAIService


def test_missing_api_key_fails_with_clear_configuration_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "openai_api_key", None)
    with pytest.raises(AIServiceError, match="OPENAI_API_KEY is not configured"):
        OpenAIService().embed_texts(["test text"])
