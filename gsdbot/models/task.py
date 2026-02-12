"""Task data model for GSDBot."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4


class TaskStatus(str, Enum):
    """Valid task status values."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    BLOCKED = "blocked"


@dataclass
class Task:
    """
    Represents a task in the GSDBot system.

    Attributes:
        id: Unique task identifier
        parent_id: ID of parent task (if subtask)
        agent_id: ID of agent assigned to this task
        title: Brief task description
        description: Detailed task description
        status: Current task status
        created_at: Task creation timestamp
        updated_at: Last update timestamp
        completed_at: Task completion timestamp
        children: List of child task IDs
        dependencies: List of task IDs this task depends on
        metadata: Additional task metadata
    """

    title: str
    description: str
    id: UUID = field(default_factory=uuid4)
    parent_id: Optional[UUID] = None
    agent_id: Optional[str] = None
    status: TaskStatus = TaskStatus.PENDING
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    children: list[UUID] = field(default_factory=list)
    dependencies: list[UUID] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize task to dictionary.

        Returns:
            Dictionary representation of task
        """
        return {
            "id": str(self.id),
            "parent_id": str(self.parent_id) if self.parent_id else None,
            "agent_id": self.agent_id,
            "title": self.title,
            "description": self.description,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "children": [str(child_id) for child_id in self.children],
            "dependencies": [str(dep_id) for dep_id in self.dependencies],
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        """
        Deserialize task from dictionary.

        Args:
            data: Dictionary containing task data

        Returns:
            Task instance
        """
        return cls(
            id=UUID(data["id"]) if isinstance(data["id"], str) else data["id"],
            parent_id=UUID(data["parent_id"]) if data.get("parent_id") else None,
            agent_id=data.get("agent_id"),
            title=data["title"],
            description=data["description"],
            status=TaskStatus(data["status"]),
            created_at=datetime.fromisoformat(data["created_at"]) if isinstance(data["created_at"], str) else data["created_at"],
            updated_at=datetime.fromisoformat(data["updated_at"]) if isinstance(data["updated_at"], str) else data["updated_at"],
            completed_at=datetime.fromisoformat(data["completed_at"]) if data.get("completed_at") else None,
            children=[UUID(child_id) if isinstance(child_id, str) else child_id for child_id in data.get("children", [])],
            dependencies=[UUID(dep_id) if isinstance(dep_id, str) else dep_id for dep_id in data.get("dependencies", [])],
            metadata=data.get("metadata", {}),
        )

    def update_status(self, new_status: TaskStatus) -> None:
        """
        Update task status with validation.

        Args:
            new_status: New status to set

        Raises:
            ValueError: If status transition is invalid
        """
        # Define valid status transitions
        valid_transitions = {
            TaskStatus.PENDING: {TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED, TaskStatus.CANCELLED},
            TaskStatus.BLOCKED: {TaskStatus.PENDING, TaskStatus.CANCELLED},
            TaskStatus.IN_PROGRESS: {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.BLOCKED, TaskStatus.CANCELLED},
            TaskStatus.COMPLETED: set(),  # Terminal state
            TaskStatus.FAILED: {TaskStatus.PENDING},  # Allow retry
            TaskStatus.CANCELLED: set(),  # Terminal state
        }

        if new_status not in valid_transitions.get(self.status, set()) and new_status != self.status:
            raise ValueError(
                f"Invalid status transition from {self.status.value} to {new_status.value}"
            )

        self.status = new_status
        self.updated_at = datetime.utcnow()

        if new_status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            self.completed_at = datetime.utcnow()

    def add_child(self, child_id: UUID) -> None:
        """Add a child task ID."""
        if child_id not in self.children:
            self.children.append(child_id)
            self.updated_at = datetime.utcnow()

    def add_dependency(self, dependency_id: UUID) -> None:
        """Add a task dependency."""
        if dependency_id not in self.dependencies:
            self.dependencies.append(dependency_id)
            self.updated_at = datetime.utcnow()
