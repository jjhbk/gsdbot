"""LLM client wrapper using LiteLLM for multiple provider support."""

import logging
from typing import Any, Optional

import litellm

logger = logging.getLogger(__name__)


class LLMClient:
    """
    Wrapper for LiteLLM providing a unified interface for multiple LLM providers.

    Supports OpenAI, Anthropic, Ollama, Azure, and other providers through LiteLLM.

    Attributes:
        model_name: Name of the LLM model to use
        temperature: Sampling temperature (0.0-1.0)
        max_tokens: Maximum tokens for responses
        timeout: Request timeout in seconds
    """

    def __init__(
        self,
        model_name: str = "ollama/llama3.1",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        timeout: int = 300,
    ) -> None:
        """
        Initialize the LLM client.

        Args:
            model_name: Name of the LLM model (e.g., 'gpt-4', 'claude-3-opus', 'ollama/llama2')
            temperature: Sampling temperature for response generation
            max_tokens: Maximum tokens in the response
            timeout: Request timeout in seconds
        """
        self.model_name = model_name
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout

        # Configure litellm
        litellm.drop_params = True  # Drop unsupported params
        litellm.set_verbose = False  # Reduce logging noise

        logger.info(f"Initialized LLMClient with model: {model_name}")

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Send a chat completion request to the LLM.

        Args:
            messages: List of message dicts with 'role' and 'content' keys
            temperature: Override temperature for this request
            max_tokens: Override max_tokens for this request
            **kwargs: Additional arguments to pass to litellm

        Returns:
            Response dictionary containing the LLM's response

        Raises:
            Exception: If the LLM request fails
        """
        try:
            # Use instance defaults if not overridden
            temp = temperature if temperature is not None else self.temperature
            max_tok = max_tokens if max_tokens is not None else self.max_tokens

            logger.debug(f"Sending chat completion request to {self.model_name}")
            logger.debug(f"Messages: {len(messages)} messages, {sum(len(m.get('content', '')) for m in messages)} chars")

            response = litellm.completion(
                model=self.model_name,
                messages=messages,
                temperature=temp,
                max_tokens=max_tok,
                timeout=self.timeout,
                **kwargs,
            )

            logger.debug(f"Received response from {self.model_name}")

            # Convert response to dict for easier handling
            response_dict = {
                "id": response.id,
                "model": response.model,
                "content": response.choices[0].message.content,
                "role": response.choices[0].message.role,
                "finish_reason": response.choices[0].finish_reason,
                "usage": {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                },
            }

            return response_dict

        except Exception as e:
            logger.error(f"LLM request failed: {str(e)}")
            raise

    def get_model_info(self) -> dict[str, Any]:
        """
        Get information about the current model configuration.

        Returns:
            Dictionary with model configuration details
        """
        return {
            "model_name": self.model_name,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "timeout": self.timeout,
        }

    def validate_model(self) -> bool:
        """
        Validate that the model is accessible.

        Returns:
            True if model is accessible, False otherwise
        """
        try:
            # Try a minimal request to validate the model
            test_messages = [{"role": "user", "content": "test"}]
            self.chat_completion(test_messages, max_tokens=1)
            return True
        except Exception as e:
            logger.error(f"Model validation failed: {str(e)}")
            return False
