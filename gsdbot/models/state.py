"""System state models for GSDBot."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from .agent import Agent
from .task import Task


@dataclass
class SystemState:
    """
    Represents the complete state of the GSDBot system.

    This is the authoritative state managed by the kernel's event sourcing store.

    Attributes:
        version: State version number (incremented on each change)
        timestamp: When this state snapshot was created
        agents: Dictionary of all agents by ID
        tasks: Dictionary of all tasks by ID
        task_tree: Hierarchical task tree structure
        active_agents: Set of currently active agent IDs
        pending_tasks: Set of pending task IDs
        completed_tasks: Set of completed task IDs
        resource_usage: Current resource usage metrics
        metadata: Additional state metadata
    """

    version: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    agents: dict[UUID, Agent] = field(default_factory=dict)
    tasks: dict[UUID, Task] = field(default_factory=dict)
    task_tree: dict[UUID, list[UUID]] = field(default_factory=dict)  # parent_id -> [child_ids]
    active_agents: set[UUID] = field(default_factory=set)
    pending_tasks: set[UUID] = field(default_factory=set)
    completed_tasks: set[UUID] = field(default_factory=set)
    resource_usage: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize system state to dictionary.

        Returns:
            Dictionary representation of system state
        """
        return {
            "version": self.version,
            "timestamp": self.timestamp.isoformat(),
            "agents": {str(agent_id): agent.to_dict() for agent_id, agent in self.agents.items()},
            "tasks": {str(task_id): task.to_dict() for task_id, task in self.tasks.items()},
            "task_tree": {
                str(parent_id): [str(child_id) for child_id in children]
                for parent_id, children in self.task_tree.items()
            },
            "active_agents": [str(agent_id) for agent_id in self.active_agents],
            "pending_tasks": [str(task_id) for task_id in self.pending_tasks],
            "completed_tasks": [str(task_id) for task_id in self.completed_tasks],
            "resource_usage": self.resource_usage,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SystemState":
        """
        Deserialize system state from dictionary.

        Args:
            data: Dictionary containing system state data

        Returns:
            SystemState instance
        """
        return cls(
            version=data.get("version", 0),
            timestamp=datetime.fromisoformat(data["timestamp"])
            if isinstance(data["timestamp"], str)
            else data["timestamp"],
            agents={
                UUID(agent_id) if isinstance(agent_id, str) else agent_id: Agent.from_dict(agent_data)
                for agent_id, agent_data in data.get("agents", {}).items()
            },
            tasks={
                UUID(task_id) if isinstance(task_id, str) else task_id: Task.from_dict(task_data)
                for task_id, task_data in data.get("tasks", {}).items()
            },
            task_tree={
                UUID(parent_id) if isinstance(parent_id, str) else parent_id: [
                    UUID(child_id) if isinstance(child_id, str) else child_id
                    for child_id in children
                ]
                for parent_id, children in data.get("task_tree", {}).items()
            },
            active_agents={
                UUID(agent_id) if isinstance(agent_id, str) else agent_id
                for agent_id in data.get("active_agents", [])
            },
            pending_tasks={
                UUID(task_id) if isinstance(task_id, str) else task_id
                for task_id in data.get("pending_tasks", [])
            },
            completed_tasks={
                UUID(task_id) if isinstance(task_id, str) else task_id
                for task_id in data.get("completed_tasks", [])
            },
            resource_usage=data.get("resource_usage", {}),
            metadata=data.get("metadata", {}),
        )

    def add_agent(self, agent: Agent) -> None:
        """Add an agent to the state."""
        self.agents[agent.id] = agent
        if agent.status == "active":
            self.active_agents.add(agent.id)
        self.increment_version()

    def remove_agent(self, agent_id: UUID) -> None:
        """Remove an agent from the state."""
        if agent_id in self.agents:
            del self.agents[agent_id]
            self.active_agents.discard(agent_id)
            self.increment_version()

    def add_task(self, task: Task) -> None:
        """Add a task to the state."""
        self.tasks[task.id] = task

        # Update task tree
        if task.parent_id:
            if task.parent_id not in self.task_tree:
                self.task_tree[task.parent_id] = []
            if task.id not in self.task_tree[task.parent_id]:
                self.task_tree[task.parent_id].append(task.id)

        # Update task sets
        if task.status.value == "pending":
            self.pending_tasks.add(task.id)
        elif task.status.value == "completed":
            self.completed_tasks.add(task.id)

        self.increment_version()

    def update_task(self, task: Task) -> None:
        """Update a task in the state."""
        if task.id not in self.tasks:
            return

        old_status = self.tasks[task.id].status.value
        new_status = task.status.value

        # Update task sets based on status change
        if old_status != new_status:
            if old_status == "pending":
                self.pending_tasks.discard(task.id)
            elif old_status == "completed":
                self.completed_tasks.discard(task.id)

            if new_status == "pending":
                self.pending_tasks.add(task.id)
            elif new_status == "completed":
                self.completed_tasks.add(task.id)

        self.tasks[task.id] = task
        self.increment_version()

    def remove_task(self, task_id: UUID) -> None:
        """Remove a task from the state."""
        if task_id not in self.tasks:
            return

        task = self.tasks[task_id]

        # Remove from task tree
        if task.parent_id and task.parent_id in self.task_tree:
            self.task_tree[task.parent_id] = [
                child_id for child_id in self.task_tree[task.parent_id]
                if child_id != task_id
            ]

        # Remove task's children from tree
        if task_id in self.task_tree:
            del self.task_tree[task_id]

        # Remove from task sets
        self.pending_tasks.discard(task_id)
        self.completed_tasks.discard(task_id)

        del self.tasks[task_id]
        self.increment_version()

    def get_agent(self, agent_id: UUID) -> Optional[Agent]:
        """Get an agent by ID."""
        return self.agents.get(agent_id)

    def get_task(self, task_id: UUID) -> Optional[Task]:
        """Get a task by ID."""
        return self.tasks.get(task_id)

    def get_task_children(self, task_id: UUID) -> list[UUID]:
        """Get child task IDs for a given task."""
        return self.task_tree.get(task_id, [])

    def increment_version(self) -> None:
        """Increment the state version and update timestamp."""
        self.version += 1
        self.timestamp = datetime.utcnow()

    def get_state_hash(self) -> str:
        """
        Generate a hash of the current state for integrity checking.

        Returns:
            Hash string representing current state
        """
        import hashlib
        import json

        # Create a canonical representation of the state
        state_dict = self.to_dict()
        state_json = json.dumps(state_dict, sort_keys=True)

        return hashlib.sha256(state_json.encode()).hexdigest()

    def get_statistics(self) -> dict[str, Any]:
        """
        Get statistics about the current state.

        Returns:
            Dictionary of state statistics
        """
        return {
            "version": self.version,
            "total_agents": len(self.agents),
            "active_agents": len(self.active_agents),
            "total_tasks": len(self.tasks),
            "pending_tasks": len(self.pending_tasks),
            "completed_tasks": len(self.completed_tasks),
            "task_completion_rate": (
                len(self.completed_tasks) / len(self.tasks) if self.tasks else 0.0
            ),
            "timestamp": self.timestamp.isoformat(),
        }
