"""Agent process with reasoning loop for untrusted agent execution."""

import logging
import json
from typing import Any, Optional
from uuid import UUID

from gsdbot.agent.context_compiler import ContextCompiler
from gsdbot.agent.llm_client import LLMClient
from gsdbot.agent.syscall_parser import SyscallParser
from gsdbot.models.agent import Agent, AgentConfig
from gsdbot.models.syscall import Syscall, SyscallResult
from gsdbot.models.task import Task

logger = logging.getLogger(__name__)


class AgentProcess:
    """
    Agent process responsible for reasoning and generating syscalls.

    This represents the untrusted agent space that:
    1. Compiles context from system state
    2. Calls LLM for reasoning
    3. Parses LLM output to extract syscalls
    4. Returns syscalls to kernel for execution

    The agent process itself cannot perform any actions directly.
    All actions must go through syscalls that the kernel validates and executes.
    """

    def __init__(
        self,
        agent: Agent,
        llm_client: Optional[LLMClient] = None,
    ) -> None:
        """
        Initialize the agent process.

        Args:
            agent: Agent instance this process represents
            llm_client: LLM client (will create default if not provided)
        """
        self.agent = agent
        self.context_compiler = ContextCompiler()
        self.syscall_parser = SyscallParser()

        # Create LLM client from agent config
        if llm_client:
            self.llm_client = llm_client
        else:
            self.llm_client = LLMClient(
                model_name=agent.config.model_name,
                temperature=agent.config.temperature,
                max_tokens=agent.config.max_tokens,
                timeout=agent.config.timeout,
            )

        # Initialize conversation history
        self.history: list[dict[str, str]] = []

        # Iteration counter for max_iterations enforcement
        self.iteration_count = 0

        logger.info(f"Initialized AgentProcess for agent {agent.name} (ID: {agent.id})")

    def reasoning_loop(
        self,
        current_task: Optional[Task] = None,
        available_tools: Optional[list[str]] = None,
        state_snapshot: Optional[dict[str, Any]] = None,
    ) -> list[Syscall]:
        """
        Execute one iteration of the reasoning loop.

        This is the core agent reasoning process:
        1. Compile context from system state
        2. Call LLM for reasoning
        3. Parse response for syscalls
        4. Return syscalls to kernel

        Args:
            current_task: Current task being worked on
            available_tools: List of available tools (filtered by permissions)
            state_snapshot: Current system state snapshot

        Returns:
            List of Syscall objects to be executed by kernel

        Raises:
            RuntimeError: If max iterations exceeded
            Exception: If LLM call or parsing fails
        """
        logger.debug(f"Starting reasoning loop iteration {self.iteration_count + 1}")

        # Check iteration limit
        if self.iteration_count >= self.agent.config.max_iterations:
            error_msg = f"Max iterations ({self.agent.config.max_iterations}) exceeded"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        try:
            # Step 1: Compile context
            logger.debug("Compiling context...")
            messages = self.context_compiler.compile_context(
                agent=self.agent,
                current_task=current_task,
                history=self.history,
                available_tools=available_tools,
                state_snapshot=state_snapshot,
            )

            # Step 2: Call LLM
            logger.debug(f"Calling LLM ({self.llm_client.model_name})...")
            response = self.llm_client.chat_completion(messages)

            # Extract response content
            response_content = response.get("content", "")
            logger.debug(f"Received LLM response ({len(response_content)} chars)")

            # Log token usage
            usage = response.get("usage", {})
            logger.info(
                f"LLM usage: {usage.get('prompt_tokens', 0)} prompt + "
                f"{usage.get('completion_tokens', 0)} completion = "
                f"{usage.get('total_tokens', 0)} total tokens"
            )

            # Step 3: Parse syscalls from response
            logger.debug("Parsing syscalls from response...")
            syscalls = self.syscall_parser.parse(response_content, self.agent.id)

            logger.info(f"Parsed {len(syscalls)} syscalls from LLM response")

            # Extract reasoning for logging
            reasoning = self.syscall_parser.extract_reasoning(response_content)
            if reasoning:
                logger.debug(f"Agent reasoning: {reasoning[:200]}...")

            # Step 4: Update history
            self.history.append({"role": "assistant", "content": response_content})

            # Truncate history to prevent context overflow
            self.history = self.context_compiler.truncate_history(self.history)

            # Increment iteration counter
            self.iteration_count += 1

            # Update agent activity
            self.agent.update_activity()

            return syscalls

        except Exception as e:
            logger.error(f"Reasoning loop failed: {str(e)}")
            raise

    def process_syscall_results(
        self,
        results: list[SyscallResult],
    ) -> None:
        """
        Process results from executed syscalls.

        Updates conversation history with syscall results so the agent
        can see the outcomes of its actions.

        Args:
            results: List of syscall execution results
        """
        logger.debug(f"Processing {len(results)} syscall results")

        if not results:
            return

        # Format results as a user message
        result_messages: list[str] = ["Syscall Execution Results:"]

        for i, result in enumerate(results, 1):
            if result.is_success():
                summarized_value = self._summarize_value(result.return_value)
                msg = f"{i}. SUCCESS: {summarized_value}"
            elif result.is_denied():
                msg = f"{i}. DENIED: {result.error}"
            else:
                msg = f"{i}. FAILED: {result.error}"

            result_messages.append(msg)
            logger.debug(f"Result {i}: {result.status.value}")

        # Add to history as user message (system feedback)
        result_text = "\n".join(result_messages)
        self.history.append({"role": "user", "content": result_text})

        logger.debug("Added syscall results to history")

    def _summarize_value(self, value: Any) -> str:
        """Serialize and trim syscall return payloads to keep prompt size bounded."""
        try:
            text = json.dumps(value, ensure_ascii=True)
        except Exception:
            text = str(value)

        if len(text) <= self.MAX_RESULT_CHARS:
            return text
        return text[: self.MAX_RESULT_CHARS - 3] + "..."

    def reset_iteration_count(self) -> None:
        """Reset the iteration counter."""
        logger.debug(f"Resetting iteration count (was {self.iteration_count})")
        self.iteration_count = 0

    def clear_history(self) -> None:
        """Clear conversation history."""
        logger.debug(f"Clearing history ({len(self.history)} messages)")
        self.history = []

    def get_status(self) -> dict[str, Any]:
        """
        Get current agent process status.

        Returns:
            Status dictionary with process information
        """
        return {
            "agent_id": str(self.agent.id),
            "agent_name": self.agent.name,
            "agent_status": self.agent.status,
            "iteration_count": self.iteration_count,
            "max_iterations": self.agent.config.max_iterations,
            "history_length": len(self.history),
            "model": self.llm_client.model_name,
            "current_task": str(self.agent.current_task_id) if self.agent.current_task_id else None,
        }

    def update_config(self, new_config: AgentConfig) -> None:
        """
        Update agent configuration.

        This will update the agent's config and recreate the LLM client
        if model parameters have changed.

        Args:
            new_config: New agent configuration
        """
        logger.info(f"Updating agent config for {self.agent.name}")

        # Check if LLM client needs to be recreated
        if (
            new_config.model_name != self.agent.config.model_name
            or new_config.temperature != self.agent.config.temperature
            or new_config.max_tokens != self.agent.config.max_tokens
            or new_config.timeout != self.agent.config.timeout
        ):
            logger.info("LLM parameters changed, recreating client")
            self.llm_client = LLMClient(
                model_name=new_config.model_name,
                temperature=new_config.temperature,
                max_tokens=new_config.max_tokens,
                timeout=new_config.timeout,
            )

        # Update agent config
        self.agent.config = new_config

    def add_user_message(self, content: str) -> None:
        """
        Add a user message to the conversation history.

        Useful for external input or instructions.

        Args:
            content: Message content
        """
        logger.debug(f"Adding user message ({len(content)} chars)")
        self.history.append({"role": "user", "content": content})

    def validate_llm_connection(self) -> bool:
        """
        Validate that LLM connection is working.

        Returns:
            True if LLM is accessible, False otherwise
        """
        logger.info("Validating LLM connection...")
        try:
            return self.llm_client.validate_model()
        except Exception as e:
            logger.error(f"LLM validation failed: {str(e)}")
            return False
    MAX_RESULT_CHARS = 500
