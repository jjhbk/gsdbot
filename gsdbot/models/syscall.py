"""Syscall data models for GSDBot kernel communication."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class SyscallType(str, Enum):
    """Types of system calls supported by the kernel."""

    # Task management
    TASK_CREATE = "task_create"
    TASK_UPDATE = "task_update"
    TASK_GET = "task_get"
    TASK_LIST = "task_list"
    TASK_DELETE = "task_delete"

    # Agent management
    AGENT_SPAWN = "agent_spawn"
    AGENT_TERMINATE = "agent_terminate"
    AGENT_GET = "agent_get"
    AGENT_LIST = "agent_list"

    # Device operations
    DEVICE_READ = "device_read"
    DEVICE_WRITE = "device_write"
    DEVICE_EXECUTE = "device_execute"
    DEVICE_LIST = "device_list"

    # State operations
    STATE_GET = "state_get"
    STATE_SNAPSHOT = "state_snapshot"

    # Permission operations
    PERMISSION_CHECK = "permission_check"
    PERMISSION_REQUEST = "permission_request"


class SyscallStatus(str, Enum):
    """Status of a syscall execution."""

    PENDING = "pending"
    EXECUTING = "executing"
    SUCCESS = "success"
    FAILED = "failed"
    DENIED = "denied"
    TIMEOUT = "timeout"


class SyscallArgs(BaseModel):
    """
    Arguments for a syscall.

    Flexible container for syscall-specific arguments.
    """

    data: dict[str, Any] = Field(default_factory=dict)

    class Config:
        """Pydantic config."""

        extra = "allow"

    def get(self, key: str, default: Any = None) -> Any:
        """Get argument value."""
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Set argument value."""
        self.data[key] = value


@dataclass
class Syscall:
    """
    Represents a system call to the kernel.

    Attributes:
        id: Unique syscall identifier
        syscall_type: Type of syscall
        agent_id: ID of agent making the call
        args: Syscall arguments
        timestamp: When the syscall was created
        status: Current execution status
        priority: Execution priority (higher = more urgent)
        timeout: Maximum execution time in seconds
        metadata: Additional syscall metadata
    """

    syscall_type: SyscallType
    agent_id: UUID
    args: SyscallArgs
    id: UUID = field(default_factory=uuid4)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    status: SyscallStatus = SyscallStatus.PENDING
    priority: int = 5  # 0-10, default 5
    timeout: int = 30  # seconds
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize syscall to dictionary."""
        return {
            "id": str(self.id),
            "syscall_type": self.syscall_type.value,
            "agent_id": str(self.agent_id),
            "args": self.args.data,
            "timestamp": self.timestamp.isoformat(),
            "status": self.status.value,
            "priority": self.priority,
            "timeout": self.timeout,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Syscall":
        """Deserialize syscall from dictionary."""
        return cls(
            id=UUID(data["id"]) if isinstance(data["id"], str) else data["id"],
            syscall_type=SyscallType(data["syscall_type"]),
            agent_id=UUID(data["agent_id"]) if isinstance(data["agent_id"], str) else data["agent_id"],
            args=SyscallArgs(data=data.get("args", {})),
            timestamp=datetime.fromisoformat(data["timestamp"]) if isinstance(data["timestamp"], str) else data["timestamp"],
            status=SyscallStatus(data.get("status", "pending")),
            priority=data.get("priority", 5),
            timeout=data.get("timeout", 30),
            metadata=data.get("metadata", {}),
        )


@dataclass
class SyscallResult:
    """
    Result of a syscall execution.

    Attributes:
        syscall_id: ID of the syscall this result is for
        status: Execution status
        return_value: Return value from the syscall
        error: Error message if failed
        duration: Execution duration in seconds
        timestamp: When the result was created
        metadata: Additional result metadata
    """

    syscall_id: UUID
    status: SyscallStatus
    return_value: Optional[Any] = None
    error: Optional[str] = None
    duration: float = 0.0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result to dictionary."""
        return {
            "syscall_id": str(self.syscall_id),
            "status": self.status.value,
            "return_value": self.return_value,
            "error": self.error,
            "duration": self.duration,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SyscallResult":
        """Deserialize result from dictionary."""
        return cls(
            syscall_id=UUID(data["syscall_id"]) if isinstance(data["syscall_id"], str) else data["syscall_id"],
            status=SyscallStatus(data["status"]),
            return_value=data.get("return_value"),
            error=data.get("error"),
            duration=data.get("duration", 0.0),
            timestamp=datetime.fromisoformat(data["timestamp"]) if isinstance(data["timestamp"], str) else data["timestamp"],
            metadata=data.get("metadata", {}),
        )

    def is_success(self) -> bool:
        """Check if syscall was successful."""
        return self.status == SyscallStatus.SUCCESS

    def is_denied(self) -> bool:
        """Check if syscall was denied."""
        return self.status == SyscallStatus.DENIED
