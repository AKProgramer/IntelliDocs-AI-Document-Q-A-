from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from openai import OpenAI

from app.config import settings
from app.models.schemas import SearchHit
from app.services.prompts import SYSTEM_PROMPT, build_user_prompt


class AIServiceError(RuntimeError):
    """Provider configuration or request error presented safely to the API client."""


class OpenAIService:
    def __init__(self) -> None:
        self._client: OpenAI | None = None

    def _get_client(self) -> OpenAI:
        if not settings.openai_api_key:
            raise AIServiceError(
                "OPENAI_API_KEY is not configured. Set it in .env to use embeddings and answers."
            )
        from openai import OpenAI

        if self._client is None:
            self._client = OpenAI(api_key=settings.openai_api_key)
        return self._client

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            response = self._get_client().embeddings.create(
                model=settings.openai_embedding_model, input=texts
            )
            ordered = sorted(response.data, key=lambda item: item.index)
            vectors = [item.embedding for item in ordered]
            expected = settings.vector_dimensions
            if any(len(vector) != expected for vector in vectors):
                raise AIServiceError(
                    f"Embedding dimension mismatch; expected {expected}. Check vector dimensions and model settings."
                )
            return vectors
        except AIServiceError:
            raise
        except Exception as exc:
            raise AIServiceError(f"Embedding provider request failed: {type(exc).__name__}") from exc

    def generate_answer(self, question: str, passages: list[SearchHit]) -> str:
        try:
            response = self._get_client().chat.completions.create(
                model=settings.openai_chat_model,
                temperature=0.1,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(question, passages)},
                ],
            )
            answer = response.choices[0].message.content
            return answer.strip() if answer else "I couldn't generate an answer from the retrieved passages."
        except AIServiceError:
            raise
        except Exception as exc:
            raise AIServiceError(f"Answer generation failed: {type(exc).__name__}") from exc
