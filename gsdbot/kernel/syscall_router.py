"""Syscall router for GSDBot kernel.

Routes syscalls to appropriate handlers with validation, permission checks, and audit logging.
"""

import logging
import time
from datetime import datetime
from typing import Any, Callable, Optional, Protocol
from uuid import UUID

from ..models.audit import AuditEntry
from ..models.permission import PermissionSet
from ..models.syscall import Syscall, SyscallResult, SyscallStatus, SyscallType


logger = logging.getLogger(__name__)


class PermissionChecker(Protocol):
    """Protocol for permission checking components."""

    def check_permission(
        self, agent_id: UUID, syscall_type: SyscallType, args: dict[str, Any]
    ) -> tuple[bool, Optional[str]]:
        """
        Check if agent has permission for syscall.

        Args:
            agent_id: ID of agent making the call
            syscall_type: Type of syscall
            args: Syscall arguments

        Returns:
            Tuple of (allowed: bool, reason: Optional[str])
        """
        ...


class AuditLogger(Protocol):
    """Protocol for audit logging components."""

    def log_syscall(
        self,
        syscall: Syscall,
        result: SyscallResult,
        permission_check: bool,
        duration: float,
    ) -> None:
        """
        Log syscall execution to audit trail.

        Args:
            syscall: The syscall that was executed
            result: Result of the syscall
            permission_check: Whether permission check passed
            duration: Execution duration in seconds
        """
        ...


SyscallHandler = Callable[[Syscall], SyscallResult]


class SyscallRouter:
    """
    Routes syscalls to appropriate handlers with validation and security checks.

    The router is responsible for:
    - Validating syscall format and arguments
    - Routing to registered handlers
    - Performing permission checks via PermissionChecker
    - Logging operations via AuditLogger
    - Returning structured results

    Attributes:
        handlers: Registry mapping SyscallType to handler functions
        permission_checker: Optional permission validation component
        audit_logger: Optional audit logging component
    """

    def __init__(
        self,
        permission_checker: Optional[PermissionChecker] = None,
        audit_logger: Optional[AuditLogger] = None,
    ):
        """
        Initialize the syscall router.

        Args:
            permission_checker: Component for permission validation
            audit_logger: Component for audit logging
        """
        self.handlers: dict[SyscallType, SyscallHandler] = {}
        self.permission_checker = permission_checker
        self.audit_logger = audit_logger
        logger.info("SyscallRouter initialized")

    def register_handler(
        self, syscall_type: SyscallType, handler: SyscallHandler
    ) -> None:
        """
        Register a handler for a specific syscall type.

        Args:
            syscall_type: Type of syscall to handle
            handler: Handler function that processes the syscall

        Raises:
            ValueError: If handler is already registered for this type
        """
        if syscall_type in self.handlers:
            raise ValueError(f"Handler already registered for {syscall_type.value}")

        self.handlers[syscall_type] = handler
        logger.info(f"Registered handler for {syscall_type.value}")

    def unregister_handler(self, syscall_type: SyscallType) -> None:
        """
        Unregister a handler for a specific syscall type.

        Args:
            syscall_type: Type of syscall to unregister

        Raises:
            KeyError: If no handler is registered for this type
        """
        if syscall_type not in self.handlers:
            raise KeyError(f"No handler registered for {syscall_type.value}")

        del self.handlers[syscall_type]
        logger.info(f"Unregistered handler for {syscall_type.value}")

    def has_handler(self, syscall_type: SyscallType) -> bool:
        """
        Check if a handler is registered for a syscall type.

        Args:
            syscall_type: Type of syscall to check

        Returns:
            True if handler exists, False otherwise
        """
        return syscall_type in self.handlers

    def validate_syscall(self, syscall: Syscall) -> tuple[bool, Optional[str]]:
        """
        Validate syscall format and requirements.

        Args:
            syscall: Syscall to validate

        Returns:
            Tuple of (valid: bool, error_message: Optional[str])
        """
        # Check if handler exists for this syscall type
        if syscall.syscall_type not in self.handlers:
            return False, f"No handler registered for {syscall.syscall_type.value}"

        # Validate syscall has required fields
        if not syscall.agent_id:
            return False, "Syscall must have agent_id"

        if not syscall.args:
            return False, "Syscall must have args"

        # Check timeout is reasonable
        if syscall.timeout <= 0:
            return False, "Syscall timeout must be positive"

        # Check priority is in valid range
        if not 0 <= syscall.priority <= 10:
            return False, "Syscall priority must be between 0 and 10"

        return True, None

    def check_permissions(
        self, syscall: Syscall
    ) -> tuple[bool, Optional[str]]:
        """
        Check if agent has permission to execute syscall.

        Args:
            syscall: Syscall to check permissions for

        Returns:
            Tuple of (allowed: bool, reason: Optional[str])
        """
        if not self.permission_checker:
            # No permission checker configured, allow by default
            return True, None

        try:
            allowed, reason = self.permission_checker.check_permission(
                syscall.agent_id, syscall.syscall_type, syscall.args.data
            )
            return allowed, reason
        except Exception as e:
            logger.error(f"Permission check failed: {e}")
            return False, f"Permission check error: {str(e)}"

    def route(self, syscall: Syscall) -> SyscallResult:
        """
        Route syscall to appropriate handler with full validation and logging.

        This is the main entry point for syscall execution. It:
        1. Validates syscall format
        2. Checks permissions
        3. Routes to appropriate handler
        4. Handles errors and timeouts
        5. Logs to audit trail
        6. Returns structured result

        Args:
            syscall: Syscall to route and execute

        Returns:
            SyscallResult with execution outcome
        """
        start_time = time.time()
        syscall.status = SyscallStatus.PENDING

        # Validate syscall format
        valid, error = self.validate_syscall(syscall)
        if not valid:
            result = SyscallResult(
                syscall_id=syscall.id,
                status=SyscallStatus.FAILED,
                error=error,
                duration=time.time() - start_time,
            )
            self._log_to_audit(syscall, result, True, result.duration)
            logger.warning(f"Syscall validation failed: {error}")
            return result

        # Check permissions
        allowed, reason = self.check_permissions(syscall)
        if not allowed:
            result = SyscallResult(
                syscall_id=syscall.id,
                status=SyscallStatus.DENIED,
                error=f"Permission denied: {reason}",
                duration=time.time() - start_time,
            )
            self._log_to_audit(syscall, result, False, result.duration)
            logger.warning(
                f"Syscall permission denied for agent {syscall.agent_id}: {reason}"
            )
            return result

        # Execute handler
        syscall.status = SyscallStatus.EXECUTING
        try:
            handler = self.handlers[syscall.syscall_type]
            logger.debug(
                f"Routing {syscall.syscall_type.value} from agent {syscall.agent_id}"
            )

            result = handler(syscall)
            result.duration = time.time() - start_time

            # Ensure result has correct syscall_id
            result.syscall_id = syscall.id

            # Update syscall status
            syscall.status = result.status

            logger.debug(
                f"Syscall {syscall.id} completed with status {result.status.value}"
            )

        except TimeoutError as e:
            result = SyscallResult(
                syscall_id=syscall.id,
                status=SyscallStatus.TIMEOUT,
                error=f"Syscall timed out after {syscall.timeout}s: {str(e)}",
                duration=time.time() - start_time,
            )
            syscall.status = SyscallStatus.TIMEOUT
            logger.error(f"Syscall {syscall.id} timed out: {e}")

        except Exception as e:
            result = SyscallResult(
                syscall_id=syscall.id,
                status=SyscallStatus.FAILED,
                error=f"Handler error: {str(e)}",
                duration=time.time() - start_time,
            )
            syscall.status = SyscallStatus.FAILED
            logger.error(f"Syscall {syscall.id} failed: {e}", exc_info=True)

        # Log to audit trail
        self._log_to_audit(syscall, result, allowed, result.duration)

        return result

    def _log_to_audit(
        self,
        syscall: Syscall,
        result: SyscallResult,
        permission_check: bool,
        duration: float,
    ) -> None:
        """
        Log syscall execution to audit trail.

        Args:
            syscall: The syscall that was executed
            result: Result of the syscall
            permission_check: Whether permission check passed
            duration: Execution duration in seconds
        """
        if not self.audit_logger:
            return

        try:
            self.audit_logger.log_syscall(
                syscall, result, permission_check, duration
            )
        except Exception as e:
            logger.error(f"Failed to log to audit trail: {e}", exc_info=True)

    def get_registered_handlers(self) -> list[SyscallType]:
        """
        Get list of all registered syscall types.

        Returns:
            List of SyscallType values that have handlers
        """
        return list(self.handlers.keys())

    def clear_handlers(self) -> None:
        """Clear all registered handlers."""
        self.handlers.clear()
        logger.info("Cleared all syscall handlers")
