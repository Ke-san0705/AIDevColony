"""Gemini generateContent adapter for the synchronous provider boundary."""

import asyncio
from dataclasses import asdict
import json
from math import isfinite
import os
from time import monotonic

import aiohttp
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from backend.provider import Patch, Proposal, ProviderResult, ProviderTimeout, Review, Usage

GEMINI_MODELS = ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
_API_ROOT = "https://generativelanguage.googleapis.com/v1beta"


class GeminiError(RuntimeError):
    """A Gemini failure with a safe, caller-facing message."""


class GeminiRateLimit(GeminiError):
    """Gemini rejected the call with HTTP 429."""


class _UsageMetadata(BaseModel, strict=True):
    promptTokenCount: int | None = Field(default=None, ge=0)
    candidatesTokenCount: int | None = Field(default=None, ge=0)


class _Part(BaseModel, strict=True):
    text: str = ""
    thought: bool = False


class _Content(BaseModel, strict=True):
    parts: list[_Part]


class _Candidate(BaseModel, strict=True):
    content: _Content
    finishReason: str = "STOP"


class _Response(BaseModel, strict=True):
    candidates: list[_Candidate] = Field(min_length=1)
    usageMetadata: _UsageMetadata = Field(default_factory=_UsageMetadata)


class _ProposedPatch(BaseModel, strict=True, extra="forbid"):
    diff: str
    changed_files: list[str]


class GeminiAdapter:
    """Stateless synchronous adapter. Use from a synchronous runner.

    A successful result counts every attempted model and reports token
    counts from the successful response.
    """

    def generate(self, prompt: str, *, timeout_seconds: float) -> ProviderResult[str]:
        return self._generate(prompt, timeout_seconds, json_output=False)

    def propose(
        self, agent_id: str, goal: str, *, timeout_seconds: float,
    ) -> ProviderResult[Proposal]:
        return self._generate_typed(
            Proposal, "Propose a task with task_id, dedupe_key, and criteria (array of strings).",
            {"agent_id": agent_id, "goal": goal}, timeout_seconds,
        )

    def implement(
        self, agent_id: str, task_id: str, base: str, feedback: Review | None,
        *, timeout_seconds: float,
    ) -> ProviderResult[Patch]:
        result = self._generate_typed(
            _ProposedPatch, "Return diff (unified diff text) and changed_files "
            "(array of repository-relative file paths).",
            {"agent_id": agent_id, "task_id": task_id, "base": base,
             "feedback": asdict(feedback) if feedback is not None else None}, timeout_seconds,
        )
        return ProviderResult(Patch(result.value.diff, tuple(result.value.changed_files)), result.usage)

    def review(
        self, agent_id: str, task_id: str, candidate: Patch,
        *, timeout_seconds: float,
    ) -> ProviderResult[Review]:
        return self._generate_typed(
            Review, "Review the patch and the runner-provided test results. "
            "Return verdict (approved or changes_requested) "
            "and a brief summary.", {
                "agent_id": agent_id, "task_id": task_id, "candidate": asdict(candidate),
            }, timeout_seconds,
        )

    def _generate_typed[T](
        self, result_type: type[T], instruction: str, inputs: dict, timeout_seconds: float,
    ) -> ProviderResult[T]:
        prompt = f"{instruction}\nReturn a JSON object.\n{json.dumps(inputs, ensure_ascii=False)}"
        result = self._generate(prompt, timeout_seconds, json_output=True)
        try:
            value = TypeAdapter(result_type).validate_json(result.value, strict=True)
        except ValidationError:
            pass
        else:
            return ProviderResult(value, result.usage)
        raise GeminiError("Gemini returned an invalid operation result")

    def _generate(
        self, prompt: str, timeout_seconds: float, *, json_output: bool,
    ) -> ProviderResult[str]:
        if not isfinite(timeout_seconds):
            raise ValueError("provider timeout must be finite")
        if timeout_seconds <= 0:
            raise ProviderTimeout("provider deadline reached")
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise GeminiError("GEMINI_API_KEY is required")
        deadline = monotonic() + timeout_seconds
        return asyncio.run(self._request(prompt, api_key, deadline, json_output=json_output))

    async def _request(
        self, prompt: str, api_key: str, deadline: float, *, json_output: bool,
    ) -> ProviderResult[str]:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if json_output:
            body["generationConfig"] = {"responseMimeType": "application/json"}

        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=None),
            cookie_jar=aiohttp.DummyCookieJar(),
        ) as session:
            for attempt, model in enumerate(GEMINI_MODELS, start=1):
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ProviderTimeout("provider deadline reached")

                # Reserve time for each remaining model if this attempt stalls.
                models_left = len(GEMINI_MODELS) - attempt + 1
                try:
                    async with asyncio.timeout(remaining / models_left):
                        async with session.post(
                            f"{_API_ROOT}/models/{model}:generateContent",
                            headers={"x-goog-api-key": api_key},
                            json=body,
                            allow_redirects=False,
                        ) as response:
                            if response.status == 429:
                                raise GeminiRateLimit("Gemini rate limit reached (HTTP 429)")
                            if response.status == 503:
                                failure = GeminiError("Gemini is unavailable (HTTP 503)")
                                continue
                            if response.status != 200:
                                raise GeminiError(f"Gemini request failed (HTTP {response.status})")
                            payload = _Response.model_validate_json(await response.read())
                        candidate = payload.candidates[0]
                        text = "".join(part.text for part in candidate.content.parts if not part.thought)
                        if candidate.finishReason != "STOP" or not text.strip():
                            raise GeminiError("Gemini returned no complete text")
                        if monotonic() >= deadline:
                            raise ProviderTimeout("provider deadline reached")
                        usage = payload.usageMetadata
                        return ProviderResult(text, Usage(
                            calls=attempt,
                            input_tokens=usage.promptTokenCount,
                            output_tokens=usage.candidatesTokenCount,
                            cost_usd="unknown",
                        ))
                except ProviderTimeout:
                    raise
                except TimeoutError:
                    failure = ProviderTimeout("Gemini request timed out")
                except (aiohttp.ClientError, ValueError):
                    failure = GeminiError("Gemini request or response was invalid")
                    break

        raise failure
