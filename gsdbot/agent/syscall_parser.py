"""Parser for extracting syscalls from LLM output."""

import json
import logging
import re
from typing import Any, Optional
from uuid import UUID

from gsdbot.models.syscall import Syscall, SyscallArgs, SyscallType

logger = logging.getLogger(__name__)


class SyscallParser:
    """
    Parses syscalls from LLM text output.

    Expected format:
    SYSCALL: syscall_name
    ARGS: {"arg1": "value1", "arg2": "value2"}

    The parser is tolerant of whitespace and case variations.
    """

    def __init__(self) -> None:
        """Initialize the syscall parser."""
        # Regex pattern to match SYSCALL declarations
        self.syscall_pattern = re.compile(
            r"SYSCALL:\s*([a-zA-Z_]+)\s*\n\s*ARGS:\s*(\{[^}]*\}|\[[^\]]*\])",
            re.MULTILINE | re.IGNORECASE,
        )
        logger.info("Initialized SyscallParser")

    def parse(self, text: str, agent_id: UUID) -> list[Syscall]:
        """
        Parse syscalls from LLM output text.

        Args:
            text: LLM output text containing syscalls
            agent_id: ID of agent making the syscalls

        Returns:
            List of parsed Syscall objects

        Raises:
            ValueError: If syscall format is invalid
        """
        logger.debug(f"Parsing syscalls from text ({len(text)} chars)")

        syscalls: list[Syscall] = []
        matches = self.syscall_pattern.findall(text)

        if not matches:
            logger.debug("No syscalls found in text")
            return syscalls

        logger.debug(f"Found {len(matches)} potential syscalls")

        for i, (syscall_name, args_str) in enumerate(matches, 1):
            try:
                # Normalize syscall name to lowercase with underscores
                normalized_name = syscall_name.strip().lower()

                # Validate syscall type
                try:
                    syscall_type = SyscallType(normalized_name)
                except ValueError:
                    logger.warning(f"Invalid syscall type: {normalized_name}, skipping")
                    continue

                # Parse arguments JSON
                try:
                    args_dict = json.loads(args_str.strip())
                    if not isinstance(args_dict, dict):
                        logger.warning(f"Syscall args must be a dict, got {type(args_dict)}, skipping")
                        continue
                except json.JSONDecodeError as e:
                    logger.warning(f"Failed to parse args JSON: {e}, skipping")
                    continue

                # Create syscall args
                syscall_args = SyscallArgs(data=args_dict)

                # Create syscall object
                syscall = Syscall(
                    syscall_type=syscall_type,
                    agent_id=agent_id,
                    args=syscall_args,
                )

                syscalls.append(syscall)
                logger.debug(f"Parsed syscall {i}: {syscall_type.value} with {len(args_dict)} args")

            except Exception as e:
                logger.error(f"Error parsing syscall {i}: {str(e)}")
                continue

        logger.info(f"Successfully parsed {len(syscalls)} syscalls")
        return syscalls

    def extract_reasoning(self, text: str) -> str:
        """
        Extract reasoning/explanation text before syscalls.

        Args:
            text: Full LLM output text

        Returns:
            Text before first syscall (reasoning/explanation)
        """
        match = self.syscall_pattern.search(text)
        if match:
            reasoning = text[: match.start()].strip()
            logger.debug(f"Extracted reasoning ({len(reasoning)} chars)")
            return reasoning
        return text.strip()

    def validate_syscall_format(self, text: str) -> tuple[bool, Optional[str]]:
        """
        Validate that text contains properly formatted syscalls.

        Args:
            text: Text to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        matches = self.syscall_pattern.findall(text)

        if not matches:
            return True, None  # No syscalls is valid

        for syscall_name, args_str in matches:
            # Check syscall type
            normalized_name = syscall_name.strip().lower()
            try:
                SyscallType(normalized_name)
            except ValueError:
                return False, f"Invalid syscall type: {normalized_name}"

            # Check JSON format
            try:
                args_dict = json.loads(args_str.strip())
                if not isinstance(args_dict, dict):
                    return False, f"Syscall args must be a dict, got {type(args_dict)}"
            except json.JSONDecodeError as e:
                return False, f"Invalid JSON in args: {str(e)}"

        return True, None

    def format_syscall_example(self, syscall_type: SyscallType, example_args: dict[str, Any]) -> str:
        """
        Format a syscall example for documentation or prompts.

        Args:
            syscall_type: Type of syscall
            example_args: Example arguments dict

        Returns:
            Formatted syscall string
        """
        args_json = json.dumps(example_args, indent=2)
        return f"SYSCALL: {syscall_type.value}\nARGS: {args_json}"

    def parse_single_syscall(
        self,
        syscall_text: str,
        agent_id: UUID,
    ) -> Optional[Syscall]:
        """
        Parse a single syscall from text.

        Args:
            syscall_text: Text containing one syscall
            agent_id: ID of agent making the syscall

        Returns:
            Parsed Syscall object or None if parsing fails
        """
        syscalls = self.parse(syscall_text, agent_id)
        if syscalls:
            return syscalls[0]
        return None

    def list_syscall_types(self) -> list[str]:
        """
        Get list of all valid syscall type names.

        Returns:
            List of syscall type strings
        """
        return [syscall_type.value for syscall_type in SyscallType]

    def get_syscall_description(self, syscall_type: SyscallType) -> str:
        """
        Get a human-readable description of a syscall type.

        Args:
            syscall_type: Type of syscall

        Returns:
            Description string
        """
        descriptions = {
            SyscallType.TASK_CREATE: "Create a new task in the system",
            SyscallType.TASK_UPDATE: "Update an existing task's properties",
            SyscallType.TASK_GET: "Retrieve details of a specific task",
            SyscallType.TASK_LIST: "List all tasks in the system",
            SyscallType.TASK_DELETE: "Delete a task from the system",
            SyscallType.AGENT_SPAWN: "Spawn a new agent process",
            SyscallType.AGENT_TERMINATE: "Terminate an agent process",
            SyscallType.AGENT_GET: "Get details of a specific agent",
            SyscallType.AGENT_LIST: "List all active agents",
            SyscallType.DEVICE_READ: "Read data from a device (file, API, etc.)",
            SyscallType.DEVICE_WRITE: "Write data to a device",
            SyscallType.DEVICE_EXECUTE: "Execute an operation on a device",
            SyscallType.DEVICE_LIST: "List all available devices",
            SyscallType.STATE_GET: "Get current system state",
            SyscallType.STATE_SNAPSHOT: "Get a snapshot of system state",
            SyscallType.PERMISSION_CHECK: "Check if an operation is permitted",
            SyscallType.PERMISSION_REQUEST: "Request additional permissions",
        }
        return descriptions.get(syscall_type, "Unknown syscall type")
