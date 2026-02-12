"""
Kernel State Store - Event-sourced state management for GSDBot.

This module implements an event-sourced state store with:
- Append-only event log
- Snapshot mechanism (every 100 events)
- Time-travel capabilities
- Filesystem persistence
"""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from uuid import UUID, uuid4

from ..models.state import SystemState


@dataclass
class Event:
    """
    Represents a state change event in the system.

    Attributes:
        id: Unique event identifier
        timestamp: When the event occurred
        event_type: Type of event (e.g., "agent_added", "task_updated")
        payload: Event-specific data
        version: State version after this event
        metadata: Additional event metadata
    """

    id: UUID = field(default_factory=uuid4)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    event_type: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    version: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize event to dictionary.

        Returns:
            Dictionary representation of event
        """
        return {
            "id": str(self.id),
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type,
            "payload": self.payload,
            "version": self.version,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Event":
        """
        Deserialize event from dictionary.

        Args:
            data: Dictionary containing event data

        Returns:
            Event instance
        """
        return cls(
            id=UUID(data["id"]) if isinstance(data["id"], str) else data["id"],
            timestamp=datetime.fromisoformat(data["timestamp"])
            if isinstance(data["timestamp"], str)
            else data["timestamp"],
            event_type=data["event_type"],
            payload=data.get("payload", {}),
            version=data.get("version", 0),
            metadata=data.get("metadata", {}),
        )


class StateStore:
    """
    Event-sourced state store for GSDBot kernel.

    This class manages the system state using event sourcing principles:
    - All state changes are recorded as immutable events
    - Current state is derived by replaying events
    - Snapshots are created periodically for performance
    - Time-travel allows querying historical state

    Attributes:
        storage_dir: Directory for persisting events and snapshots
        events: Append-only list of all events
        current_state: Current system state
        snapshots: Dictionary of version -> snapshot
        snapshot_interval: Number of events between snapshots
    """

    def __init__(
        self,
        storage_dir: Optional[Path] = None,
        snapshot_interval: int = 100,
    ):
        """
        Initialize the state store.

        Args:
            storage_dir: Directory for persistence (default: .gsdbot/state)
            snapshot_interval: Number of events between snapshots
        """
        self.storage_dir = storage_dir or Path.home() / ".gsdbot" / "state"
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        self.snapshot_interval = snapshot_interval
        self.events: list[Event] = []
        self.current_state = SystemState()
        self.snapshots: dict[int, SystemState] = {0: SystemState()}

        # Load existing state if available
        self._load_from_disk()

    def append_event(self, event_type: str, payload: dict[str, Any]) -> Event:
        """
        Append a new event to the log and update state.

        Args:
            event_type: Type of event
            payload: Event-specific data

        Returns:
            The created event
        """
        # Create the event
        event = Event(
            event_type=event_type,
            payload=payload,
            version=self.current_state.version + 1,
        )

        # Append to event log
        self.events.append(event)

        # Apply event to current state
        self._apply_event(event, self.current_state)

        # Create snapshot if needed
        if len(self.events) % self.snapshot_interval == 0:
            self.create_snapshot()

        # Persist to disk
        self._persist_event(event)

        return event

    def get_current_state(self) -> SystemState:
        """
        Get the current system state.

        Returns:
            Current SystemState instance
        """
        return self.current_state

    def get_state_at(self, timestamp: datetime) -> SystemState:
        """
        Time-travel: Get system state at a specific point in time.

        This method reconstructs the state by:
        1. Finding the most recent snapshot before the timestamp
        2. Replaying events from that snapshot up to the timestamp

        Args:
            timestamp: Point in time to query

        Returns:
            SystemState at the specified timestamp
        """
        # Find events up to the timestamp
        events_until = [e for e in self.events if e.timestamp <= timestamp]

        if not events_until:
            # Return initial state if no events before timestamp
            return SystemState()

        # Find the most recent snapshot before this point
        snapshot_version = 0
        for version in sorted(self.snapshots.keys(), reverse=True):
            if version <= len(events_until):
                snapshot_version = version
                break

        # Start with the snapshot
        if snapshot_version in self.snapshots:
            # Create a copy of the snapshot state
            state_dict = self.snapshots[snapshot_version].to_dict()
            state = SystemState.from_dict(state_dict)
        else:
            state = SystemState()

        # Replay events from snapshot to timestamp
        for event in events_until[snapshot_version:]:
            self._apply_event(event, state)

        return state

    def create_snapshot(self, label: Optional[str] = None) -> None:
        """
        Create a snapshot of the current state.

        Snapshots are stored at specific version numbers for efficient
        state reconstruction during time-travel queries.

        Args:
            label: Optional snapshot label for caller context.
                Currently informational only.
        """
        version = self.current_state.version

        # Create a deep copy of the current state
        state_dict = self.current_state.to_dict()
        snapshot = SystemState.from_dict(state_dict)

        self.snapshots[version] = snapshot

        # Persist snapshot to disk
        self._persist_snapshot(version, snapshot)

    def get_event_count(self) -> int:
        """
        Get the total number of events in the log.

        Returns:
            Number of events
        """
        return len(self.events)

    def get_events_since(self, version: int) -> list[Event]:
        """
        Get all events since a specific version.

        Args:
            version: Version number to start from

        Returns:
            List of events after the specified version
        """
        return [e for e in self.events if e.version > version]

    def get_events_between(
        self, start_time: datetime, end_time: datetime
    ) -> list[Event]:
        """
        Get events within a time range.

        Args:
            start_time: Start of time range
            end_time: End of time range

        Returns:
            List of events in the time range
        """
        return [
            e
            for e in self.events
            if start_time <= e.timestamp <= end_time
        ]

    def _apply_event(self, event: Event, state: SystemState) -> None:
        """
        Apply an event to a state object.

        Args:
            event: Event to apply
            state: State object to modify
        """
        from ..models.agent import Agent
        from ..models.task import Task

        event_type = event.event_type
        payload = event.payload

        # Agent events
        if event_type == "agent_added":
            agent = Agent.from_dict(payload["agent"])
            state.add_agent(agent)
        elif event_type == "agent_removed":
            agent_id = UUID(payload["agent_id"])
            state.remove_agent(agent_id)
        elif event_type == "agent_updated":
            agent = Agent.from_dict(payload["agent"])
            if agent.id in state.agents:
                state.agents[agent.id] = agent
                if agent.status == "active":
                    state.active_agents.add(agent.id)
                else:
                    state.active_agents.discard(agent.id)
                state.increment_version()

        # Task events
        elif event_type == "task_added":
            task = Task.from_dict(payload["task"])
            state.add_task(task)
        elif event_type == "task_updated":
            task = Task.from_dict(payload["task"])
            state.update_task(task)
        elif event_type == "task_removed":
            task_id = UUID(payload["task_id"])
            state.remove_task(task_id)

        # Resource events
        elif event_type == "resource_updated":
            state.resource_usage.update(payload["resource_usage"])
            state.increment_version()

        # Metadata events
        elif event_type == "metadata_updated":
            state.metadata.update(payload["metadata"])
            state.increment_version()

        # Set the state version to match the event version
        state.version = event.version
        state.timestamp = event.timestamp

    def _persist_event(self, event: Event) -> None:
        """
        Persist an event to disk.

        Events are appended to an events.jsonl file (JSON Lines format).

        Args:
            event: Event to persist
        """
        events_file = self.storage_dir / "events.jsonl"

        with open(events_file, "a") as f:
            f.write(json.dumps(event.to_dict()) + "\n")

    def _persist_snapshot(self, version: int, state: SystemState) -> None:
        """
        Persist a snapshot to disk.

        Snapshots are saved as JSON files named snapshot_<version>.json.

        Args:
            version: Version number of the snapshot
            state: State to snapshot
        """
        snapshot_file = self.storage_dir / f"snapshot_{version}.json"

        with open(snapshot_file, "w") as f:
            json.dump(state.to_dict(), f, indent=2)

    def _load_from_disk(self) -> None:
        """
        Load events and snapshots from disk.

        This method:
        1. Loads all snapshots
        2. Loads all events from the event log
        3. Reconstructs the current state by replaying events
        """
        # Load snapshots
        for snapshot_file in sorted(self.storage_dir.glob("snapshot_*.json")):
            try:
                version = int(snapshot_file.stem.split("_")[1])
                with open(snapshot_file, "r") as f:
                    snapshot_data = json.load(f)
                    self.snapshots[version] = SystemState.from_dict(snapshot_data)
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                print(f"Warning: Failed to load snapshot {snapshot_file}: {e}")

        # Load events
        events_file = self.storage_dir / "events.jsonl"
        if events_file.exists():
            with open(events_file, "r") as f:
                for line in f:
                    try:
                        event_data = json.loads(line.strip())
                        event = Event.from_dict(event_data)
                        self.events.append(event)
                    except json.JSONDecodeError as e:
                        print(f"Warning: Failed to parse event: {e}")

        # Reconstruct current state from events
        if self.events:
            # Find the most recent snapshot
            snapshot_version = 0
            for version in sorted(self.snapshots.keys(), reverse=True):
                if version <= len(self.events):
                    snapshot_version = version
                    break

            # Start with snapshot
            if snapshot_version in self.snapshots:
                state_dict = self.snapshots[snapshot_version].to_dict()
                self.current_state = SystemState.from_dict(state_dict)
            else:
                self.current_state = SystemState()

            # Replay events from snapshot to current
            for event in self.events[snapshot_version:]:
                self._apply_event(event, self.current_state)

    def clear(self) -> None:
        """
        Clear all events and snapshots.

        WARNING: This is a destructive operation that removes all state history.
        """
        self.events = []
        self.current_state = SystemState()
        self.snapshots = {0: SystemState()}

        # Clear disk storage
        events_file = self.storage_dir / "events.jsonl"
        if events_file.exists():
            events_file.unlink()

        for snapshot_file in self.storage_dir.glob("snapshot_*.json"):
            snapshot_file.unlink()

    def get_statistics(self) -> dict[str, Any]:
        """
        Get statistics about the state store.

        Returns:
            Dictionary of state store statistics
        """
        return {
            "total_events": len(self.events),
            "current_version": self.current_state.version,
            "snapshots_count": len(self.snapshots),
            "snapshot_versions": sorted(self.snapshots.keys()),
            "state_stats": self.current_state.get_statistics(),
            "storage_dir": str(self.storage_dir),
        }
