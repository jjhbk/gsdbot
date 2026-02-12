"""Permission and access control models for GSDBot."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator


class PermissionLevel(str, Enum):
    """Permission levels for operations."""

    NONE = "none"
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    ADMIN = "admin"


class PathPattern(BaseModel):
    """
    Path pattern for file system access control.

    Attributes:
        pattern: Glob-style path pattern (e.g., "/home/*", "*.txt")
        permission: Permission level for matching paths
        allow: Whether to allow or deny access
    """

    pattern: str = Field(..., min_length=1)
    permission: PermissionLevel = PermissionLevel.READ
    allow: bool = True

    @field_validator("pattern")
    @classmethod
    def validate_pattern(cls, v: str) -> str:
        """Validate path pattern."""
        if not v or v.isspace():
            raise ValueError("Path pattern cannot be empty")
        return v


class RateLimit(BaseModel):
    """
    Rate limiting configuration.

    Attributes:
        max_calls: Maximum number of calls
        window_seconds: Time window in seconds
        burst_size: Maximum burst size
    """

    max_calls: int = Field(..., gt=0)
    window_seconds: int = Field(..., gt=0)
    burst_size: int = Field(default=1, gt=0)

    @field_validator("burst_size")
    @classmethod
    def validate_burst_size(cls, v: int, info) -> int:
        """Ensure burst size doesn't exceed max calls."""
        if "max_calls" in info.data and v > info.data["max_calls"]:
            raise ValueError("Burst size cannot exceed max_calls")
        return v


class ResourceLimits(BaseModel):
    """
    Resource usage limits for agents.

    Attributes:
        max_memory_mb: Maximum memory in megabytes
        max_cpu_percent: Maximum CPU usage percentage
        max_disk_mb: Maximum disk usage in megabytes
        max_network_kb_per_sec: Maximum network bandwidth in KB/s
        max_file_handles: Maximum open file handles
        max_processes: Maximum spawned processes
    """

    max_memory_mb: int = Field(default=1024, gt=0)
    max_cpu_percent: float = Field(default=50.0, gt=0.0, le=100.0)
    max_disk_mb: int = Field(default=1024, gt=0)
    max_network_kb_per_sec: int = Field(default=1024, gt=0)
    max_file_handles: int = Field(default=100, gt=0)
    max_processes: int = Field(default=5, gt=0)


class ToolPermission(BaseModel):
    """
    Permission configuration for a specific tool.

    Attributes:
        tool_name: Name of the tool
        allowed: Whether tool is allowed
        rate_limit: Optional rate limiting
        allowed_args: Allowed argument patterns
        denied_args: Denied argument patterns
    """

    tool_name: str = Field(..., min_length=1)
    allowed: bool = True
    rate_limit: Optional[RateLimit] = None
    allowed_args: dict[str, list[str]] = Field(default_factory=dict)
    denied_args: dict[str, list[str]] = Field(default_factory=dict)


@dataclass
class PermissionSet:
    """
    Complete permission set for an agent.

    Attributes:
        id: Unique permission set identifier
        name: Human-readable name
        description: Description of permission set
        level: Base permission level
        allowed_syscalls: List of allowed syscall types
        denied_syscalls: List of denied syscall types
        tool_permissions: Per-tool permission configuration
        path_patterns: File system path access patterns
        resource_limits: Resource usage limits
        rate_limits: Global rate limits by operation type
        require_approval: List of operations requiring human approval
        created_at: When permission set was created
        updated_at: Last update timestamp
        metadata: Additional metadata
    """

    name: str
    description: str
    id: UUID = field(default_factory=uuid4)
    level: PermissionLevel = PermissionLevel.READ
    allowed_syscalls: list[str] = field(default_factory=list)
    denied_syscalls: list[str] = field(default_factory=list)
    tool_permissions: dict[str, ToolPermission] = field(default_factory=dict)
    path_patterns: list[PathPattern] = field(default_factory=list)
    resource_limits: ResourceLimits = field(default_factory=ResourceLimits)
    rate_limits: dict[str, RateLimit] = field(default_factory=dict)
    require_approval: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize permission set to dictionary."""
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "level": self.level.value,
            "allowed_syscalls": self.allowed_syscalls,
            "denied_syscalls": self.denied_syscalls,
            "tool_permissions": {
                name: perm.model_dump() for name, perm in self.tool_permissions.items()
            },
            "path_patterns": [pattern.model_dump() for pattern in self.path_patterns],
            "resource_limits": self.resource_limits.model_dump(),
            "rate_limits": {
                op_type: limit.model_dump() for op_type, limit in self.rate_limits.items()
            },
            "require_approval": self.require_approval,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PermissionSet":
        """Deserialize permission set from dictionary."""
        return cls(
            id=UUID(data["id"]) if isinstance(data["id"], str) else data["id"],
            name=data["name"],
            description=data["description"],
            level=PermissionLevel(data.get("level", "read")),
            allowed_syscalls=data.get("allowed_syscalls", []),
            denied_syscalls=data.get("denied_syscalls", []),
            tool_permissions={
                name: ToolPermission(**perm) if isinstance(perm, dict) else perm
                for name, perm in data.get("tool_permissions", {}).items()
            },
            path_patterns=[
                PathPattern(**pattern) if isinstance(pattern, dict) else pattern
                for pattern in data.get("path_patterns", [])
            ],
            resource_limits=ResourceLimits(**data.get("resource_limits", {}))
            if isinstance(data.get("resource_limits"), dict)
            else data.get("resource_limits", ResourceLimits()),
            rate_limits={
                op_type: RateLimit(**limit) if isinstance(limit, dict) else limit
                for op_type, limit in data.get("rate_limits", {}).items()
            },
            require_approval=data.get("require_approval", []),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data["created_at"], str)
            else data["created_at"],
            updated_at=datetime.fromisoformat(data["updated_at"])
            if isinstance(data["updated_at"], str)
            else data["updated_at"],
            metadata=data.get("metadata", {}),
        )

    def is_syscall_allowed(self, syscall_type: str) -> bool:
        """
        Check if a syscall type is allowed.

        Args:
            syscall_type: Type of syscall to check

        Returns:
            True if allowed, False otherwise
        """
        if syscall_type in self.denied_syscalls:
            return False
        if self.allowed_syscalls and syscall_type not in self.allowed_syscalls:
            return False
        return True

    def get_tool_permission(self, tool_name: str) -> Optional[ToolPermission]:
        """Get permission configuration for a tool."""
        return self.tool_permissions.get(tool_name)

    def requires_approval(self, operation: str) -> bool:
        """Check if operation requires human approval."""
        return operation in self.require_approval

    def update(self) -> None:
        """Update the updated_at timestamp."""
        self.updated_at = datetime.utcnow()
