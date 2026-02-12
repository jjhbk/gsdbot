"""Tests for SyscallRouter component."""

import pytest
from datetime import datetime
from typing import Optional, Any
from uuid import UUID, uuid4

from gsdbot.kernel.syscall_router import SyscallRouter, PermissionChecker, AuditLogger
from gsdbot.models.syscall import (
    Syscall,
    SyscallArgs,
    SyscallResult,
    SyscallStatus,
    SyscallType,
)


class MockPermissionChecker:
    """Mock permission checker for testing."""

    def __init__(self, allow: bool = True, reason: Optional[str] = None):
        self.allow = allow
        self.reason = reason
        self.checks = []

    def check_permission(
        self, agent_id: UUID, syscall_type: SyscallType, args: dict[str, Any]
    ) -> tuple[bool, Optional[str]]:
        """Mock permission check."""
        self.checks.append((agent_id, syscall_type, args))
        return self.allow, self.reason


class MockAuditLogger:
    """Mock audit logger for testing."""

    def __init__(self):
        self.logs = []

    def log_syscall(
        self,
        syscall: Syscall,
        result: SyscallResult,
        permission_check: bool,
        duration: float,
    ) -> None:
        """Mock audit logging."""
        self.logs.append({
            "syscall": syscall,
            "result": result,
            "permission_check": permission_check,
            "duration": duration,
        })


def create_test_syscall(
    syscall_type: SyscallType = SyscallType.TASK_CREATE,
    agent_id: Optional[UUID] = None,
    args: Optional[dict] = None,
) -> Syscall:
    """Create a test syscall."""
    return Syscall(
        syscall_type=syscall_type,
        agent_id=agent_id or uuid4(),
        args=SyscallArgs(data=args or {}),
    )


def test_router_initialization():
    """Test router initialization."""
    router = SyscallRouter()
    assert router.handlers == {}
    assert router.permission_checker is None
    assert router.audit_logger is None


def test_router_initialization_with_components():
    """Test router initialization with permission checker and audit logger."""
    perm_checker = MockPermissionChecker()
    audit_logger = MockAuditLogger()

    router = SyscallRouter(
        permission_checker=perm_checker,
        audit_logger=audit_logger,
    )

    assert router.permission_checker is perm_checker
    assert router.audit_logger is audit_logger


def test_register_handler():
    """Test handler registration."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(
            syscall_id=syscall.id,
            status=SyscallStatus.SUCCESS,
        )

    router.register_handler(SyscallType.TASK_CREATE, handler)
    assert SyscallType.TASK_CREATE in router.handlers
    assert router.has_handler(SyscallType.TASK_CREATE)


def test_register_duplicate_handler_raises_error():
    """Test that registering duplicate handler raises error."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    with pytest.raises(ValueError, match="already registered"):
        router.register_handler(SyscallType.TASK_CREATE, handler)


def test_unregister_handler():
    """Test handler unregistration."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)
    assert router.has_handler(SyscallType.TASK_CREATE)

    router.unregister_handler(SyscallType.TASK_CREATE)
    assert not router.has_handler(SyscallType.TASK_CREATE)


def test_unregister_nonexistent_handler_raises_error():
    """Test that unregistering non-existent handler raises error."""
    router = SyscallRouter()

    with pytest.raises(KeyError, match="No handler registered"):
        router.unregister_handler(SyscallType.TASK_CREATE)


def test_validate_syscall_success():
    """Test successful syscall validation."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    valid, error = router.validate_syscall(syscall)

    assert valid is True
    assert error is None


def test_validate_syscall_no_handler():
    """Test validation fails when no handler registered."""
    router = SyscallRouter()
    syscall = create_test_syscall()

    valid, error = router.validate_syscall(syscall)

    assert valid is False
    assert "No handler registered" in error


def test_validate_syscall_invalid_timeout():
    """Test validation fails with invalid timeout."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    syscall.timeout = -1

    valid, error = router.validate_syscall(syscall)

    assert valid is False
    assert "timeout must be positive" in error


def test_validate_syscall_invalid_priority():
    """Test validation fails with invalid priority."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    syscall.priority = 15

    valid, error = router.validate_syscall(syscall)

    assert valid is False
    assert "priority must be between 0 and 10" in error


def test_check_permissions_allowed():
    """Test permission check allows syscall."""
    perm_checker = MockPermissionChecker(allow=True)
    router = SyscallRouter(permission_checker=perm_checker)

    syscall = create_test_syscall()
    allowed, reason = router.check_permissions(syscall)

    assert allowed is True
    assert reason is None
    assert len(perm_checker.checks) == 1


def test_check_permissions_denied():
    """Test permission check denies syscall."""
    perm_checker = MockPermissionChecker(allow=False, reason="Insufficient permissions")
    router = SyscallRouter(permission_checker=perm_checker)

    syscall = create_test_syscall()
    allowed, reason = router.check_permissions(syscall)

    assert allowed is False
    assert reason == "Insufficient permissions"


def test_check_permissions_no_checker():
    """Test permission check allows by default when no checker."""
    router = SyscallRouter()

    syscall = create_test_syscall()
    allowed, reason = router.check_permissions(syscall)

    assert allowed is True
    assert reason is None


def test_route_successful_execution():
    """Test successful syscall routing and execution."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(
            syscall_id=syscall.id,
            status=SyscallStatus.SUCCESS,
            return_value={"task_id": "123"},
        )

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    result = router.route(syscall)

    assert result.status == SyscallStatus.SUCCESS
    assert result.syscall_id == syscall.id
    assert result.return_value == {"task_id": "123"}
    assert result.duration >= 0


def test_route_validation_failure():
    """Test routing fails on validation error."""
    router = SyscallRouter()

    syscall = create_test_syscall()
    result = router.route(syscall)

    assert result.status == SyscallStatus.FAILED
    assert "No handler registered" in result.error


def test_route_permission_denied():
    """Test routing fails when permission denied."""
    perm_checker = MockPermissionChecker(allow=False, reason="Access denied")
    router = SyscallRouter(permission_checker=perm_checker)

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    result = router.route(syscall)

    assert result.status == SyscallStatus.DENIED
    assert "Permission denied" in result.error
    assert "Access denied" in result.error


def test_route_handler_exception():
    """Test routing handles handler exceptions."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        raise RuntimeError("Handler failed")

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    result = router.route(syscall)

    assert result.status == SyscallStatus.FAILED
    assert "Handler error" in result.error
    assert "Handler failed" in result.error


def test_route_logs_to_audit():
    """Test routing logs to audit trail."""
    audit_logger = MockAuditLogger()
    router = SyscallRouter(audit_logger=audit_logger)

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    result = router.route(syscall)

    assert len(audit_logger.logs) == 1
    log_entry = audit_logger.logs[0]
    assert log_entry["syscall"] == syscall
    assert log_entry["result"] == result
    assert log_entry["permission_check"] is True


def test_route_logs_permission_denial():
    """Test routing logs permission denials."""
    perm_checker = MockPermissionChecker(allow=False)
    audit_logger = MockAuditLogger()
    router = SyscallRouter(
        permission_checker=perm_checker,
        audit_logger=audit_logger,
    )

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    result = router.route(syscall)

    assert len(audit_logger.logs) == 1
    log_entry = audit_logger.logs[0]
    assert log_entry["permission_check"] is False
    assert result.status == SyscallStatus.DENIED


def test_get_registered_handlers():
    """Test getting list of registered handlers."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)
    router.register_handler(SyscallType.TASK_UPDATE, handler)

    handlers = router.get_registered_handlers()

    assert len(handlers) == 2
    assert SyscallType.TASK_CREATE in handlers
    assert SyscallType.TASK_UPDATE in handlers


def test_clear_handlers():
    """Test clearing all handlers."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)
    router.register_handler(SyscallType.TASK_UPDATE, handler)

    assert len(router.handlers) == 2

    router.clear_handlers()

    assert len(router.handlers) == 0
    assert router.get_registered_handlers() == []


def test_route_updates_syscall_status():
    """Test routing updates syscall status appropriately."""
    router = SyscallRouter()

    def handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.SUCCESS)

    router.register_handler(SyscallType.TASK_CREATE, handler)

    syscall = create_test_syscall()
    assert syscall.status == SyscallStatus.PENDING

    result = router.route(syscall)

    assert syscall.status == SyscallStatus.SUCCESS
    assert result.status == SyscallStatus.SUCCESS


def test_route_multiple_syscall_types():
    """Test routing different syscall types."""
    router = SyscallRouter()

    def task_handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(
            syscall_id=syscall.id,
            status=SyscallStatus.SUCCESS,
            return_value="task_result",
        )

    def agent_handler(syscall: Syscall) -> SyscallResult:
        return SyscallResult(
            syscall_id=syscall.id,
            status=SyscallStatus.SUCCESS,
            return_value="agent_result",
        )

    router.register_handler(SyscallType.TASK_CREATE, task_handler)
    router.register_handler(SyscallType.AGENT_SPAWN, agent_handler)

    task_syscall = create_test_syscall(SyscallType.TASK_CREATE)
    task_result = router.route(task_syscall)

    agent_syscall = create_test_syscall(SyscallType.AGENT_SPAWN)
    agent_result = router.route(agent_syscall)

    assert task_result.return_value == "task_result"
    assert agent_result.return_value == "agent_result"
