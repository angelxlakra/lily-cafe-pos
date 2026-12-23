"""The one place the model is called."""

from datetime import date

from openai import OpenAI

from app.ask.router import (
    AskPlan,
    RouterDecision,
    build_plan_message,
    build_plan_prompt,
    build_system_prompt,
    build_user_message,
)
from app.core.config import settings


class OpenAIRouter:
    def __init__(self, client: OpenAI | None = None, model: str | None = None):
        self._client = client or OpenAI(api_key=settings.OPENAI_API_KEY)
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
        return self._parse(
            build_system_prompt(today), build_user_message(question, previous, previous_question), RouterDecision
        )

    def plan(
        self,
        question: str,
        previous: AskPlan | None,
        today: date,
        previous_question: str | None = None,
    ) -> AskPlan:
        return self._parse(build_plan_prompt(today), build_plan_message(question, previous, previous_question), AskPlan)

    def _parse(self, system: str, user: str, schema):
        # The system prompt is identical for every question on a given day,
        # so it is served from the provider's prompt cache after the first.
        completion = self._client.chat.completions.parse(
            model=self._model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format=schema,
        )
        if completion.usage:
            self.last_usage = (completion.usage.prompt_tokens, completion.usage.completion_tokens)
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise RuntimeError("The model returned no decision")
        return parsed
