"""Audit and logging models for GSDBot."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from .syscall import SyscallStatus, SyscallType


@dataclass
class AuditEntry:
    """
    Audit log entry for tracking system operations.

    Attributes:
        id: Unique audit entry identifier
        timestamp: When the event occurred
        agent_id: ID of agent that initiated the operation
        syscall_id: ID of the syscall (if applicable)
        syscall_type: Type of syscall executed
        args: Arguments passed to the syscall
        result: Result of the operation
        status: Execution status
        duration: Operation duration in seconds
        permission_check: Result of permission check
        state_hash_before: Hash of system state before operation
        state_hash_after: Hash of system state after operation
        error: Error message if operation failed
        metadata: Additional audit metadata
    """

    agent_id: UUID
    syscall_type: SyscallType
    status: SyscallStatus
    id: UUID = field(default_factory=uuid4)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    syscall_id: Optional[UUID] = None
    args: dict[str, Any] = field(default_factory=dict)
    result: Optional[Any] = None
    duration: float = 0.0
    permission_check: bool = True
    state_hash_before: Optional[str] = None
    state_hash_after: Optional[str] = None
    error: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize audit entry to dictionary.

        Returns:
            Dictionary representation of audit entry
        """
        return {
            "id": str(self.id),
            "timestamp": self.timestamp.isoformat(),
            "agent_id": str(self.agent_id),
            "syscall_id": str(self.syscall_id) if self.syscall_id else None,
            "syscall_type": self.syscall_type.value,
            "args": self.args,
            "result": self.result,
            "status": self.status.value,
            "duration": self.duration,
            "permission_check": self.permission_check,
            "state_hash_before": self.state_hash_before,
            "state_hash_after": self.state_hash_after,
            "error": self.error,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AuditEntry":
        """
        Deserialize audit entry from dictionary.

        Args:
            data: Dictionary containing audit entry data

        Returns:
            AuditEntry instance
        """
        return cls(
            id=UUID(data["id"]) if isinstance(data["id"], str) else data["id"],
            timestamp=datetime.fromisoformat(data["timestamp"])
            if isinstance(data["timestamp"], str)
            else data["timestamp"],
            agent_id=UUID(data["agent_id"])
            if isinstance(data["agent_id"], str)
            else data["agent_id"],
            syscall_id=UUID(data["syscall_id"])
            if data.get("syscall_id")
            else None,
            syscall_type=SyscallType(data["syscall_type"]),
            args=data.get("args", {}),
            result=data.get("result"),
            status=SyscallStatus(data["status"]),
            duration=data.get("duration", 0.0),
            permission_check=data.get("permission_check", True),
            state_hash_before=data.get("state_hash_before"),
            state_hash_after=data.get("state_hash_after"),
            error=data.get("error"),
            metadata=data.get("metadata", {}),
        )

    def is_successful(self) -> bool:
        """Check if the audited operation was successful."""
        return self.status == SyscallStatus.SUCCESS

    def was_denied(self) -> bool:
        """Check if the audited operation was denied."""
        return self.status == SyscallStatus.DENIED or not self.permission_check

    def had_state_change(self) -> bool:
        """Check if the operation resulted in a state change."""
        return (
            self.state_hash_before is not None
            and self.state_hash_after is not None
            and self.state_hash_before != self.state_hash_after
        )

    def add_metadata(self, key: str, value: Any) -> None:
        """Add metadata to the audit entry."""
        self.metadata[key] = value
