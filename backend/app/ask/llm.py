"""The one place the model is called."""

from datetime import date

from openai import OpenAI

from app.ask.router import RouterDecision, build_system_prompt, build_user_message
from app.core.config import settings


class NoDecision(RuntimeError):
    """The model answered, but not with a plan."""


class OpenAIRouter:
    def __init__(self, client: OpenAI | None = None, model: str | None = None):
        self._client = client
        self._model = model or settings.ASK_MODEL
        # Input and output tokens of the last call, for scripts/ask_eval.py.
        self.last_usage: tuple[int, int] | None = None

    def decide(
        self,
        question: str,
        previous: RouterDecision | None,
        today: date,
        previous_question: str | None = None,
    ) -> RouterDecision:
        # The system prompt is identical for every question on a given day,
        # so it is served from the provider's prompt cache after the first.
        # Made on the first question: taps and changes never need it.
        # An answer takes about 5 seconds. A call that stalls is tried once more, both within the page's 30.
        self._client = self._client or OpenAI(api_key=settings.OPENAI_API_KEY, timeout=12, max_retries=1)
        completion = self._client.chat.completions.parse(
            model=self._model,
            messages=[
                {"role": "system", "content": build_system_prompt(today)},
                {"role": "user", "content": build_user_message(question, previous, previous_question)},
            ],
            response_format=RouterDecision,
        )
        if completion.usage:
            self.last_usage = (completion.usage.prompt_tokens, completion.usage.completion_tokens)
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise NoDecision("The model returned no decision")
        return parsed
