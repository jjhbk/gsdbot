"""Agent data models for GSDBot."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class AgentConfig(BaseModel):
    """
    Configuration for an agent.

    Attributes:
        model_name: Name of the LLM model to use
        temperature: Sampling temperature (0.0-1.0)
        max_tokens: Maximum tokens for responses
        timeout: Request timeout in seconds
        system_prompt: Optional system prompt override
        tools_enabled: List of enabled tool names
        permissions_ref: Reference to permission set ID
        max_iterations: Maximum reasoning iterations
        metadata: Additional configuration metadata
    """

    model_name: str = Field(default="ollama/llama3.1")
    temperature: float = Field(default=0.7, ge=0.0, le=1.0)
    max_tokens: int = Field(default=4096, gt=0)
    timeout: int = Field(default=300, gt=0)
    system_prompt: Optional[str] = None
    tools_enabled: list[str] = Field(default_factory=list)
    permissions_ref: Optional[UUID] = None
    max_iterations: int = Field(default=10, gt=0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    class Config:
        """Pydantic config."""

        frozen = False


@dataclass
class Agent:
    """
    Represents an agent in the GSDBot system.

    Attributes:
        id: Unique agent identifier
        name: Human-readable agent name
        role: Agent role/purpose
        config: Agent configuration
        parent_id: ID of parent agent (if spawned)
        created_at: Agent creation timestamp
        last_active: Last activity timestamp
        status: Current agent status
        current_task_id: ID of currently assigned task
        completed_tasks: Number of completed tasks
        metadata: Additional agent metadata
    """

    name: str
    role: str
    config: AgentConfig
    id: UUID = field(default_factory=uuid4)
    parent_id: Optional[UUID] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_active: datetime = field(default_factory=datetime.utcnow)
    status: str = "idle"  # idle, active, blocked, terminated
    current_task_id: Optional[UUID] = None
    completed_tasks: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize agent to dictionary.

        Returns:
            Dictionary representation of agent
        """
        return {
            "id": str(self.id),
            "name": self.name,
            "role": self.role,
            "config": self.config.model_dump(),
            "parent_id": str(self.parent_id) if self.parent_id else None,
            "created_at": self.created_at.isoformat(),
            "last_active": self.last_active.isoformat(),
            "status": self.status,
            "current_task_id": str(self.current_task_id) if self.current_task_id else None,
            "completed_tasks": self.completed_tasks,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Agent":
        """
        Deserialize agent from dictionary.

        Args:
            data: Dictionary containing agent data

        Returns:
            Agent instance
        """
        return cls(
            id=UUID(data["id"]) if isinstance(data["id"], str) else data["id"],
            name=data["name"],
            role=data["role"],
            config=AgentConfig(**data["config"]) if isinstance(data["config"], dict) else data["config"],
            parent_id=UUID(data["parent_id"]) if data.get("parent_id") else None,
            created_at=datetime.fromisoformat(data["created_at"]) if isinstance(data["created_at"], str) else data["created_at"],
            last_active=datetime.fromisoformat(data["last_active"]) if isinstance(data["last_active"], str) else data["last_active"],
            status=data.get("status", "idle"),
            current_task_id=UUID(data["current_task_id"]) if data.get("current_task_id") else None,
            completed_tasks=data.get("completed_tasks", 0),
            metadata=data.get("metadata", {}),
        )

    def update_activity(self) -> None:
        """Update last activity timestamp."""
        self.last_active = datetime.utcnow()

    def assign_task(self, task_id: UUID) -> None:
        """
        Assign a task to this agent.

        Args:
            task_id: ID of task to assign
        """
        self.current_task_id = task_id
        self.status = "active"
        self.update_activity()

    def complete_task(self) -> None:
        """Mark current task as completed."""
        self.current_task_id = None
        self.status = "idle"
        self.completed_tasks += 1
        self.update_activity()
