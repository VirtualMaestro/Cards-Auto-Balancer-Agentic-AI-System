"""Async LLM client for parallel AI-powered balance analysis.

This module provides AsyncLLMClient for making parallel LLM calls
using AsyncOpenAI with retry logic and exponential backoff.
"""

import asyncio
import json
import logging
import os
from typing import Any, cast

from dotenv import load_dotenv
from openai import AsyncOpenAI, RateLimitError
from openai.types.chat.chat_completion import ChatCompletion
from openai.types.chat.completion_create_params import ResponseFormat

from src import config

# Load environment variables
_ = load_dotenv()

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Custom exception for LLM-related errors with hybrid messaging.

    Attributes:
        user_message: User-friendly error message
        technical_details: Technical details for debugging
    """

    def __init__(self, user_message: str, technical_details: str):
        """Initialize LLM error.

        Args:
            user_message: User-friendly error message
            technical_details: Technical details for debugging
        """
        self.user_message = user_message
        self.technical_details = technical_details
        super().__init__(user_message)

    def __str__(self) -> str:
        """Return formatted error message."""
        return f"{self.user_message}\n\nTechnical Details:\n{self.technical_details}"


class AsyncLLMClient:
    """Async client for interacting with OpenAI's GPT models.

    Enables parallel LLM calls using AsyncOpenAI with retry logic
    and exponential backoff for production reliability.
    """

    def __init__(
        self,
        model: str = config.LLM_MODEL,
        max_retries: int = config.LLM_MAX_RETRIES,
    ):
        """Initialize async LLM client.

        Args:
            model: OpenAI model to use (default from config: gpt-6-luna)
            max_retries: Maximum retry attempts on failure (default from config: 3)

        Raises:
            LLMError: If OPENAI_API_KEY is not set
        """
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            user_msg = (
                "OpenAI API key not found. Please provide your API key to use the AI balancing service."
            )
            tech_details = (
                "OPENAI_API_KEY environment variable not set.\n"
                "Solution: Create a .env file in the project root with:\n"
                "OPENAI_API_KEY=your_key_here"
            )
            raise LLMError(user_msg, tech_details)

        # Create async client with generous timeout
        # Configured timeout to handle complex prompts
        self.client = AsyncOpenAI(
            api_key=api_key,
            timeout=config.LLM_TIMEOUT_SECONDS,  # Timeout per request (from config)
            max_retries=0,  # We handle retries ourselves with exponential backoff
        )
        self.model = model
        self.max_retries = max_retries
        self._closed = False

    async def invoke(
        self,
        prompt: str,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke LLM with prompt and return parsed JSON response.

        Implements exponential backoff retry logic (1s, 2s, 4s delays).

        Args:
            prompt: The prompt to send to the LLM
            response_format: Response format specification (e.g., {"type": "json_object"})

        Returns:
            Parsed JSON response as dictionary

        Raises:
            LLMError: If all retry attempts fail (includes user message + technical details)
        """
        resp_format = response_format or {"type": "json_object"}

        last_error: Exception | None = None
        content: str | None = None

        for attempt in range(self.max_retries):
            try:
                response: ChatCompletion = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    reasoning_effort=config.LLM_REASONING_EFFORT,
                    response_format=cast(ResponseFormat, cast(object, resp_format)),
                )

                if response.usage:
                    logger.info(
                        f"LLM usage: model={self.model} "
                        f"input_tokens={response.usage.prompt_tokens} "
                        f"output_tokens={response.usage.completion_tokens}"
                    )

                # Extract content
                content = response.choices[0].message.content
                if not content:
                    raise ValueError("Empty response from LLM")

                # Parse JSON
                parsed: dict[str, Any] = json.loads(content)
                return parsed

            except json.JSONDecodeError as e:
                last_error = e
                if attempt < self.max_retries - 1:
                    # Exponential backoff
                    wait_time = 2 ** attempt
                    logger.warning(
                        f"JSON parse error on attempt {attempt + 1}/{self.max_retries}, "
                        f"retrying in {wait_time}s: {e}"
                    )
                    await asyncio.sleep(wait_time)
                    continue
                else:
                    user_msg = (
                        "The AI service returned an invalid response format. "
                        "This may be a temporary issue. Please try again."
                    )
                    tech_details = (
                        f"Failed to parse JSON after {self.max_retries} attempts.\n"
                        f"Model: {self.model}\n"
                        f"Last error: {str(e)}\n"
                        f"Response content (first 200 chars): {content[:200] if content else 'None'}"
                    )
                    raise LLMError(user_msg, tech_details) from e

            except (ConnectionResetError, OSError) as e:
                # Windows-specific socket errors (WinError 995, etc.)
                # These are usually transient and worth retrying
                last_error = e
                if attempt < self.max_retries - 1:
                    wait_time = 2 ** attempt
                    logger.warning(
                        f"Network/socket error on attempt {attempt + 1}/{self.max_retries}, "
                        f"retrying in {wait_time}s: {type(e).__name__}: {e}"
                    )
                    await asyncio.sleep(wait_time)
                    continue
                else:
                    user_msg = (
                        "Network connection error occurred. "
                        "Please check your internet connection and try again."
                    )
                    tech_details = (
                        f"Network error after {self.max_retries} retry attempts.\n"
                        f"Model: {self.model}\n"
                        f"Error type: {type(e).__name__}\n"
                        f"Error details: {str(e)}\n"
                        "This is often a transient Windows socket error (WinError 995)."
                    )
                    raise LLMError(user_msg, tech_details) from e

            except Exception as e:
                last_error = e
                # Retrying cannot help once the account is out of credits
                if isinstance(e, RateLimitError) and e.type == "insufficient_quota":
                    raise LLMError(
                        "The OpenAI account has no credits left. Add credits and try again.",
                        f"Model: {self.model}\nError: {e}",
                    ) from e
                if attempt < self.max_retries - 1:
                    # Exponential backoff
                    wait_time = 2 ** attempt
                    logger.warning(
                        f"LLM error on attempt {attempt + 1}/{self.max_retries}, "
                        f"retrying in {wait_time}s: {e}"
                    )
                    await asyncio.sleep(wait_time)
                    continue
                else:
                    user_msg = (
                        "Unable to connect to AI service. "
                        "Please check your API key and internet connection."
                    )
                    tech_details = (
                        f"LLM API call failed after {self.max_retries} retry attempts.\n"
                        f"Model: {self.model}\n"
                        f"Retry delays: 1s, 2s, 4s\n"
                        f"Last error: {type(e).__name__}: {str(e)}"
                    )
                    raise LLMError(user_msg, tech_details) from e

        # Should never reach here, but just in case
        user_msg = "Unexpected error during AI service communication."
        tech_details = f"Unexpected fallthrough in retry logic. Last error: {last_error}"
        raise LLMError(user_msg, tech_details)

    async def invoke_batch(
        self,
        prompts: list[str],
    ) -> list[dict[str, Any]]:
        """Invoke multiple LLM prompts in parallel.

        Args:
            prompts: List of prompts to send

        Returns:
            List of parsed JSON responses (same order as prompts)

        Raises:
            LLMError: If any invocation fails after retries
        """
        tasks = [self.invoke(prompt) for prompt in prompts]
        results = await asyncio.gather(*tasks)
        return results

    async def aclose(self) -> None:
        """Close underlying HTTP resources."""
        if self._closed:
            return
        try:
            await self.client.close()
        finally:
            self._closed = True


# Global client instance for convenience
_global_client: AsyncLLMClient | None = None


def get_global_async_client() -> AsyncLLMClient:
    """Get or create global async LLM client instance.

    Returns:
        Global AsyncLLMClient instance
    """
    global _global_client
    if _global_client is None:
        _global_client = AsyncLLMClient()
    return _global_client


async def invoke_llm_async(
    prompt: str,
) -> dict[str, Any]:
    """Convenience function to invoke LLM with prompt asynchronously.

    Uses a global async client instance for efficiency.

    Args:
        prompt: The prompt to send

    Returns:
        Parsed JSON response as dictionary

    Raises:
        LLMError: If LLM invocation fails after retries
    """
    client = get_global_async_client()
    return await client.invoke(prompt)
