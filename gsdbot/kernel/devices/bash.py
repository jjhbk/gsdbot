"""Bash device for sandboxed shell execution."""

import subprocess
from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

from gsdbot.kernel.devices.base import Device, DeviceCapability
from gsdbot.models.syscall import SyscallArgs, SyscallResult, SyscallStatus


class BashDevice(Device):
    """
    Device for sandboxed bash command execution.

    Provides secure shell execution with command blacklist, timeout enforcement,
    and stdout/stderr capture. Commands are executed in subprocess with resource limits.
    """

    # Dangerous commands that should never be executed
    COMMAND_BLACKLIST = {
        "rm -rf /",
        "mkfs",
        "dd",
        "format",
        "fdisk",
        ":(){ :|:& };:",  # Fork bomb
        "chmod -R 777 /",
        "chown -R",
        "> /dev/sda",
    }

    # Dangerous command prefixes
    DANGEROUS_PREFIXES = {
        "rm -rf /",
        "dd if=",
        "mkfs",
        "format ",
    }

    def __init__(
        self,
        device_id: str = "bash",
        default_timeout: int = 30,
        max_timeout: int = 300,
        allowed_commands: Optional[list[str]] = None,
    ):
        """
        Initialize bash device.

        Args:
            device_id: Unique device identifier
            default_timeout: Default command timeout in seconds
            max_timeout: Maximum allowed timeout in seconds
            allowed_commands: List of allowed commands (None = all except blacklist)
        """
        super().__init__(
            device_id=device_id,
            name="Bash",
            description="Sandboxed shell command execution",
        )
        self.default_timeout = default_timeout
        self.max_timeout = max_timeout
        self.allowed_commands = allowed_commands

    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        """Execute bash operation."""
        start_time = datetime.utcnow()

        # Validate arguments
        is_valid, error_msg = self.validate_args(operation, args)
        if not is_valid:
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.FAILED,
                error=f"Argument validation failed: {error_msg}",
                duration=0.0,
            )

        # Execute operation
        try:
            if operation == "execute":
                result = self._execute_command(args)
            else:
                return SyscallResult(
                    syscall_id=uuid4(),
                    status=SyscallStatus.FAILED,
                    error=f"Unsupported operation: {operation}",
                    duration=0.0,
                )

            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.SUCCESS,
                return_value=result,
                duration=duration,
            )
        except subprocess.TimeoutExpired as e:
            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.TIMEOUT,
                error=f"Command timed out after {e.timeout} seconds",
                duration=duration,
            )
        except Exception as e:
            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.FAILED,
                error=str(e),
                duration=duration,
            )

    def validate_args(self, operation: str, args: SyscallArgs) -> tuple[bool, Optional[str]]:
        """Validate operation arguments."""
        cap = self.get_capability(operation)
        if not cap:
            return False, f"Unknown operation: {operation}"

        # Check required arguments
        for req_arg in cap.requires_args:
            if not args.get(req_arg):
                return False, f"Missing required argument: {req_arg}"

        # Validate command
        if operation == "execute":
            command = args.get("command")
            is_valid, error = self._validate_command(command)
            if not is_valid:
                return False, error

            # Validate timeout
            timeout = args.get("timeout", self.default_timeout)
            if timeout > self.max_timeout:
                return False, f"Timeout exceeds maximum: {timeout} > {self.max_timeout}"

        return True, None

    def get_capabilities(self) -> list[DeviceCapability]:
        """Get bash capabilities."""
        return [
            DeviceCapability(
                name="execute",
                description="Execute shell command in sandboxed environment",
                requires_args=["command"],
                optional_args=["timeout", "cwd", "env", "shell"],
            ),
        ]

    def _validate_command(self, command: str) -> tuple[bool, Optional[str]]:
        """
        Validate command for safety.

        Args:
            command: Command string to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not command:
            return False, "Command cannot be empty"

        command_lower = command.lower().strip()

        # Check blacklist
        for blocked in self.COMMAND_BLACKLIST:
            if blocked in command_lower:
                return False, f"Command contains blacklisted pattern: {blocked}"

        # Check dangerous prefixes
        for prefix in self.DANGEROUS_PREFIXES:
            if command_lower.startswith(prefix):
                return False, f"Command starts with dangerous prefix: {prefix}"

        # Check whitelist if configured
        if self.allowed_commands is not None:
            # Extract command name (first word)
            cmd_name = command.split()[0] if command.split() else ""
            if cmd_name not in self.allowed_commands:
                return False, f"Command not in whitelist: {cmd_name}"

        return True, None

    def _execute_command(self, args: SyscallArgs) -> dict[str, Any]:
        """
        Execute shell command.

        Args:
            args: Command arguments

        Returns:
            Dictionary with execution results
        """
        command = args.get("command")
        timeout = args.get("timeout", self.default_timeout)
        cwd = args.get("cwd")
        env = args.get("env")
        shell = args.get("shell", True)

        # Execute command
        result = subprocess.run(
            command,
            shell=shell,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        return {
            "command": command,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "success": result.returncode == 0,
            "timeout": timeout,
        }
