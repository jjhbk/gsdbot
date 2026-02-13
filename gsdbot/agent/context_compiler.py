"""Context compiler for building LLM context from system state."""

import logging
from typing import Any, Optional
from uuid import UUID

from gsdbot.models.agent import Agent
from gsdbot.models.syscall import SyscallType
from gsdbot.models.task import Task

logger = logging.getLogger(__name__)


class ContextCompiler:
    """
    Compiles context for LLM from system state.

    Builds comprehensive context including:
    - System prompt explaining syscall interface
    - Current agent context and configuration
    - Assigned task details
    - Available tools/syscalls (filtered by permissions)
    - Conversation history
    - Current system state snapshot
    """

    def __init__(self) -> None:
        """Initialize the context compiler."""
        self.base_system_prompt = self._create_base_system_prompt()
        logger.info("Initialized ContextCompiler")

    def _create_base_system_prompt(self) -> str:
        """
        Create the base system prompt explaining the syscall interface.

        Returns:
            Base system prompt string
        """
        return """You are an AI agent running in GSDBot, a kernel-based operating system for agents.

You interact with the system through syscalls (system calls). To perform actions, you must output syscalls in the following format:

SYSCALL: syscall_name
ARGS: {"arg1": "value1", "arg2": "value2"}

Available syscall types:
- TASK_CREATE: Create a new task
- TASK_UPDATE: Update an existing task
- TASK_GET: Get task details
- TASK_LIST: List all tasks
- TASK_DELETE: Delete a task
- AGENT_SPAWN: Spawn a new agent
- AGENT_TERMINATE: Terminate an agent
- AGENT_GET: Get agent details
- AGENT_LIST: List all agents
- DEVICE_READ: Read from a device (file, API, etc.)
- DEVICE_WRITE: Write to a device
- DEVICE_EXECUTE: Execute on a device
- DEVICE_LIST: List available devices
- STATE_GET: Get system state
- STATE_SNAPSHOT: Get state snapshot
- PERMISSION_CHECK: Check permissions
- PERMISSION_REQUEST: Request additional permissions

The kernel will execute your syscalls and provide results. You can only perform actions through syscalls.
The kernel enforces permissions and safety constraints on all operations.

Example syscall:
SYSCALL: task_create
ARGS: {"title": "Research topic", "description": "Research and summarize the topic", "agent_id": "agent-123"}

Device syscall usage notes:
- For device_read/device_write/device_execute/device_list, pass a device selector:
  - "device": "filesystem" (preferred) or "device_type": "filesystem"
- Optionally pass "operation" (e.g., read, list, stat, search, execute, fetch).
- Prefer batching 2-4 syscalls in one response when the steps are obvious.
- Examples:
  - SYSCALL: device_list
    ARGS: {"device": "filesystem"}
  - SYSCALL: device_list
    ARGS: {"device": "filesystem", "path": "."}
  - SYSCALL: device_read
    ARGS: {"device": "filesystem", "operation": "read", "path": "./README.md"}
  - SYSCALL: device_read
    ARGS: {"device": "search", "operation": "search", "query": "GSDBot architecture", "max_results": 5}
  - SYSCALL: device_read
    ARGS: {"device": "web", "operation": "fetch", "url": "https://example.com"}
  - SYSCALL: device_execute
    ARGS: {"device": "bash", "operation": "execute", "command": "curl -s https://example.com"}
  - SYSCALL: device_execute
    ARGS: {"device": "bash", "operation": "execute", "command": "rg --files ."}

Task strategy:
- For repository tasks: first discover files (`device_list` path="." or bash `rg --files`),
  then read specific files, then summarize.
- For web research tasks: use `search` first, then `web fetch` or `curl` for selected URLs.
- Avoid made-up paths. Discover paths before reading files.

You can include reasoning and explanation before your syscalls, but syscalls must follow the exact format above.
"""

    def compile_context(
        self,
        agent: Agent,
        current_task: Optional[Task] = None,
        history: Optional[list[dict[str, str]]] = None,
        available_tools: Optional[list[str]] = None,
        state_snapshot: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, str]]:
        """
        Compile complete context for LLM from system state.

        Args:
            agent: Current agent instance
            current_task: Currently assigned task (if any)
            history: Previous conversation history
            available_tools: List of available tools/syscalls (filtered by permissions)
            state_snapshot: Current system state snapshot

        Returns:
            List of message dictionaries for LLM context
        """
        logger.debug(f"Compiling context for agent {agent.name} (ID: {agent.id})")

        messages: list[dict[str, str]] = []

        # Start with system prompt
        system_prompt = self._build_system_prompt(agent, available_tools)
        messages.append({"role": "system", "content": system_prompt})

        # Add conversation history if available
        if history:
            messages.extend(history)
            logger.debug(f"Added {len(history)} history messages")

        # Add current task context if available
        if current_task:
            task_context = self._build_task_context(current_task)
            messages.append({"role": "user", "content": task_context})
            logger.debug(f"Added task context for task: {current_task.title}")

        # Add state snapshot if available
        if state_snapshot:
            state_context = self._build_state_context(state_snapshot)
            messages.append({"role": "system", "content": state_context})
            logger.debug("Added state snapshot to context")

        logger.debug(f"Compiled context with {len(messages)} messages")
        return messages

    def _build_system_prompt(
        self,
        agent: Agent,
        available_tools: Optional[list[str]] = None,
    ) -> str:
        """
        Build complete system prompt including agent-specific information.

        Args:
            agent: Agent instance
            available_tools: List of available tools

        Returns:
            Complete system prompt
        """
        prompt_parts = [self.base_system_prompt]

        # Add agent-specific information
        agent_info = f"""
Your Agent Information:
- Name: {agent.name}
- Role: {agent.role}
- Agent ID: {agent.id}
- Status: {agent.status}
- Completed Tasks: {agent.completed_tasks}
"""
        prompt_parts.append(agent_info)

        # Add custom system prompt if configured
        if agent.config.system_prompt:
            prompt_parts.append(f"\nAdditional Instructions:\n{agent.config.system_prompt}")

        # Add available tools/devices if specified
        if available_tools:
            tools_list = "\n".join(f"- {tool}" for tool in available_tools)
            prompt_parts.append(f"\nAvailable Devices (based on your permissions):\n{tools_list}")
        else:
            # Default to all syscall types
            all_tools = [syscall_type.value for syscall_type in SyscallType]
            tools_list = "\n".join(f"- {tool}" for tool in all_tools)
            prompt_parts.append(f"\nAvailable Syscalls:\n{tools_list}")

        return "\n".join(prompt_parts)

    def _build_task_context(self, task: Task) -> str:
        """
        Build context message for the current task.

        Args:
            task: Task instance

        Returns:
            Task context string
        """
        context = f"""Current Task:
Title: {task.title}
Description: {task.description}
Status: {task.status.value}
Created: {task.created_at.isoformat()}
"""

        if task.dependencies:
            deps = ", ".join(str(dep_id) for dep_id in task.dependencies)
            context += f"Dependencies: {deps}\n"

        if task.metadata:
            context += f"Metadata: {task.metadata}\n"

        context += "\nPlease work on this task. Use syscalls to perform necessary actions."

        return context

    def _build_state_context(self, state_snapshot: dict[str, Any]) -> str:
        """
        Build context from system state snapshot.

        Args:
            state_snapshot: State snapshot dictionary

        Returns:
            State context string
        """
        context_parts = ["Current System State:"]

        # Add relevant state information
        if "agents" in state_snapshot:
            agent_count = len(state_snapshot["agents"])
            context_parts.append(f"- Active Agents: {agent_count}")

        if "tasks" in state_snapshot:
            task_info = state_snapshot["tasks"]
            if isinstance(task_info, dict):
                pending = 0
                in_progress = 0
                completed = 0
                for task_data in task_info.values():
                    if not isinstance(task_data, dict):
                        continue
                    status = task_data.get("status")
                    if status == "pending":
                        pending += 1
                    elif status == "in_progress":
                        in_progress += 1
                    elif status == "completed":
                        completed += 1

                context_parts.append(
                    f"- Tasks: {pending} pending, {in_progress} in progress, {completed} completed"
                )

        if "devices" in state_snapshot:
            device_count = len(state_snapshot["devices"])
            context_parts.append(f"- Available Devices: {device_count}")

        return "\n".join(context_parts)

    def add_history_message(
        self,
        history: list[dict[str, str]],
        role: str,
        content: str,
    ) -> list[dict[str, str]]:
        """
        Add a message to conversation history.

        Args:
            history: Existing history list
            role: Message role ('user', 'assistant', 'system')
            content: Message content

        Returns:
            Updated history list
        """
        history.append({"role": role, "content": content})
        return history

    def truncate_history(
        self,
        history: list[dict[str, str]],
        max_messages: int = 20,
    ) -> list[dict[str, str]]:
        """
        Truncate history to keep only recent messages.

        Args:
            history: Full history list
            max_messages: Maximum number of messages to keep

        Returns:
            Truncated history list
        """
        if len(history) <= max_messages:
            return history

        logger.debug(f"Truncating history from {len(history)} to {max_messages} messages")
        return history[-max_messages:]
