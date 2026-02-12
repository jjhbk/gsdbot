"""Audit logging and session replay for GSDBot kernel."""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional
from uuid import UUID

from gsdbot.models.audit import AuditEntry
from gsdbot.models.syscall import SyscallStatus, SyscallType


@dataclass
class AuditQuery:
    """
    Query parameters for filtering audit logs.

    Attributes:
        agent_id: Filter by agent ID
        syscall_type: Filter by syscall type
        status: Filter by execution status
        start_time: Filter entries after this time
        end_time: Filter entries before this time
        permission_denied: Filter denied operations only
        state_changed: Filter operations that changed state only
        limit: Maximum number of results
        offset: Skip this many results
    """

    agent_id: Optional[UUID] = None
    syscall_type: Optional[SyscallType] = None
    status: Optional[SyscallStatus] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    permission_denied: Optional[bool] = None
    state_changed: Optional[bool] = None
    limit: int = 100
    offset: int = 0


@dataclass
class SessionReplayFrame:
    """
    A single frame in a session replay.

    Attributes:
        sequence: Frame sequence number
        timestamp: When the operation occurred
        audit_entry: The audit entry for this frame
        state_snapshot: State snapshot at this point (if available)
        description: Human-readable description of what happened
    """

    sequence: int
    timestamp: datetime
    audit_entry: AuditEntry
    state_snapshot: Optional[dict[str, Any]] = None
    description: str = ""


class AuditLog:
    """
    Manages audit logging and session replay for the kernel.

    This class provides comprehensive audit trail capabilities:
    - Records all syscalls with full context
    - Tracks state changes via hashes
    - Enables querying and filtering of audit logs
    - Supports session replay to reconstruct system state
    """

    def __init__(self, log_directory: Optional[Path] = None) -> None:
        """
        Initialize audit log.

        Args:
            log_directory: Directory for storing audit logs. If None, uses ./audit_logs
        """
        self._log_directory = log_directory or Path("./audit_logs")
        self._log_directory.mkdir(parents=True, exist_ok=True)

        # In-memory audit entries for recent operations
        self._entries: list[AuditEntry] = []
        self._entries_by_agent: dict[UUID, list[AuditEntry]] = defaultdict(list)
        self._entries_by_syscall: dict[UUID, AuditEntry] = {}

        # State hash tracking
        self._current_state_hash: Optional[str] = None

        # Session tracking
        self._session_id = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        self._session_file = self._log_directory / f"session_{self._session_id}.jsonl"

    def log_syscall(
        self,
        agent_id: UUID,
        syscall_id: UUID,
        syscall_type: SyscallType,
        args: dict[str, Any],
        result: Optional[Any] = None,
        status: SyscallStatus = SyscallStatus.SUCCESS,
        duration: float = 0.0,
        permission_check: bool = True,
        error: Optional[str] = None,
        state_hash_before: Optional[str] = None,
        state_hash_after: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> AuditEntry:
        """
        Log a syscall execution with full audit context.

        This is the primary method for recording operations in the audit log.
        It captures all relevant information about the syscall execution and
        writes it to both memory and persistent storage.

        Args:
            agent_id: ID of agent that made the syscall
            syscall_id: ID of the syscall
            syscall_type: Type of syscall
            args: Syscall arguments
            result: Result of the syscall
            status: Execution status
            duration: Duration in seconds
            permission_check: Whether permission check passed
            error: Error message if failed
            state_hash_before: State hash before operation
            state_hash_after: State hash after operation
            metadata: Additional audit metadata

        Returns:
            Created audit entry
        """
        # Create audit entry
        entry = AuditEntry(
            agent_id=agent_id,
            syscall_id=syscall_id,
            syscall_type=syscall_type,
            args=self._sanitize_args(args),
            result=self._sanitize_result(result),
            status=status,
            duration=duration,
            permission_check=permission_check,
            state_hash_before=state_hash_before or self._current_state_hash,
            state_hash_after=state_hash_after,
            error=error,
            metadata=metadata or {},
        )

        # Update current state hash
        if state_hash_after:
            self._current_state_hash = state_hash_after

        # Store in memory
        self._entries.append(entry)
        self._entries_by_agent[agent_id].append(entry)
        self._entries_by_syscall[syscall_id] = entry

        # Write to disk
        self._write_entry_to_disk(entry)

        return entry

    def query_logs(self, query: AuditQuery) -> list[AuditEntry]:
        """
        Query audit logs with filtering.

        Args:
            query: Query parameters

        Returns:
            List of matching audit entries
        """
        results = self._entries.copy()

        # Apply filters
        if query.agent_id:
            results = [e for e in results if e.agent_id == query.agent_id]

        if query.syscall_type:
            results = [e for e in results if e.syscall_type == query.syscall_type]

        if query.status:
            results = [e for e in results if e.status == query.status]

        if query.start_time:
            results = [e for e in results if e.timestamp >= query.start_time]

        if query.end_time:
            results = [e for e in results if e.timestamp <= query.end_time]

        if query.permission_denied is not None:
            if query.permission_denied:
                results = [e for e in results if e.was_denied()]
            else:
                results = [e for e in results if not e.was_denied()]

        if query.state_changed is not None:
            if query.state_changed:
                results = [e for e in results if e.had_state_change()]
            else:
                results = [e for e in results if not e.had_state_change()]

        # Sort by timestamp (newest first)
        results.sort(key=lambda e: e.timestamp, reverse=True)

        # Apply pagination
        start_idx = query.offset
        end_idx = start_idx + query.limit
        return results[start_idx:end_idx]

    def replay_session(
        self,
        agent_id: Optional[UUID] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        state_provider: Optional[Callable[[str], dict[str, Any]]] = None,
    ) -> list[SessionReplayFrame]:
        """
        Reconstruct a session from audit trail.

        This enables replaying what happened during a session by stepping
        through audit entries in chronological order. If a state_provider
        is given, it can fetch full state snapshots for each frame.

        Args:
            agent_id: Replay specific agent's actions only
            start_time: Start of replay window
            end_time: End of replay window
            state_provider: Optional function to get state snapshot by hash

        Returns:
            List of replay frames in chronological order
        """
        # Query relevant entries
        query = AuditQuery(
            agent_id=agent_id,
            start_time=start_time,
            end_time=end_time,
            limit=10000,  # High limit for replay
        )
        entries = self.query_logs(query)

        # Sort chronologically (oldest first for replay)
        entries.sort(key=lambda e: e.timestamp)

        # Build replay frames
        frames: list[SessionReplayFrame] = []
        for idx, entry in enumerate(entries):
            # Get state snapshot if provider available
            state_snapshot = None
            if state_provider and entry.state_hash_after:
                state_snapshot = state_provider(entry.state_hash_after)

            # Generate description
            description = self._generate_frame_description(entry)

            frame = SessionReplayFrame(
                sequence=idx,
                timestamp=entry.timestamp,
                audit_entry=entry,
                state_snapshot=state_snapshot,
                description=description,
            )
            frames.append(frame)

        return frames

    def get_entry(self, syscall_id: UUID) -> Optional[AuditEntry]:
        """
        Get audit entry for a specific syscall.

        Args:
            syscall_id: Syscall ID to lookup

        Returns:
            Audit entry if found, None otherwise
        """
        return self._entries_by_syscall.get(syscall_id)

    def get_agent_activity(
        self, agent_id: UUID, hours: int = 24
    ) -> list[AuditEntry]:
        """
        Get recent activity for an agent.

        Args:
            agent_id: Agent ID
            hours: Look back this many hours

        Returns:
            List of audit entries for agent
        """
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        entries = self._entries_by_agent.get(agent_id, [])
        return [e for e in entries if e.timestamp >= cutoff]

    def get_denied_operations(
        self, agent_id: Optional[UUID] = None, hours: int = 24
    ) -> list[AuditEntry]:
        """
        Get operations that were denied.

        Args:
            agent_id: Filter by agent ID (optional)
            hours: Look back this many hours

        Returns:
            List of denied audit entries
        """
        query = AuditQuery(
            agent_id=agent_id,
            start_time=datetime.utcnow() - timedelta(hours=hours),
            permission_denied=True,
        )
        return self.query_logs(query)

    def get_state_changes(
        self, agent_id: Optional[UUID] = None, hours: int = 24
    ) -> list[AuditEntry]:
        """
        Get operations that changed system state.

        Args:
            agent_id: Filter by agent ID (optional)
            hours: Look back this many hours

        Returns:
            List of state-changing audit entries
        """
        query = AuditQuery(
            agent_id=agent_id,
            start_time=datetime.utcnow() - timedelta(hours=hours),
            state_changed=True,
        )
        return self.query_logs(query)

    def compute_state_hash(self, state: dict[str, Any]) -> str:
        """
        Compute a hash of system state.

        This creates a deterministic hash of the state that can be used
        to detect changes and verify state integrity.

        Args:
            state: State dictionary to hash

        Returns:
            Hexadecimal hash string
        """
        # Serialize state to JSON with sorted keys for determinism
        state_json = json.dumps(state, sort_keys=True, default=str)
        # Compute SHA-256 hash
        hash_obj = hashlib.sha256(state_json.encode("utf-8"))
        return hash_obj.hexdigest()

    def export_session(
        self, output_path: Optional[Path] = None, format: str = "jsonl"
    ) -> Path:
        """
        Export current session to a file.

        Args:
            output_path: Output file path (if None, uses default)
            format: Export format ("jsonl" or "json")

        Returns:
            Path to exported file
        """
        if output_path is None:
            output_path = self._log_directory / f"export_{self._session_id}.{format}"

        if format == "jsonl":
            # Write as JSON Lines (one entry per line)
            with open(output_path, "w") as f:
                for entry in self._entries:
                    f.write(json.dumps(entry.to_dict()) + "\n")
        elif format == "json":
            # Write as JSON array
            with open(output_path, "w") as f:
                entries_data = [entry.to_dict() for entry in self._entries]
                json.dump(entries_data, f, indent=2)
        else:
            raise ValueError(f"Unsupported export format: {format}")

        return output_path

    def load_session(self, session_path: Path) -> int:
        """
        Load audit entries from a previously exported session.

        Args:
            session_path: Path to session file

        Returns:
            Number of entries loaded
        """
        if not session_path.exists():
            raise FileNotFoundError(f"Session file not found: {session_path}")

        count = 0
        extension = session_path.suffix.lower()

        if extension == ".jsonl":
            # Load JSON Lines format
            with open(session_path, "r") as f:
                for line in f:
                    if line.strip():
                        entry_data = json.loads(line)
                        entry = AuditEntry.from_dict(entry_data)
                        self._entries.append(entry)
                        self._entries_by_agent[entry.agent_id].append(entry)
                        if entry.syscall_id:
                            self._entries_by_syscall[entry.syscall_id] = entry
                        count += 1
        elif extension == ".json":
            # Load JSON array format
            with open(session_path, "r") as f:
                entries_data = json.load(f)
                for entry_data in entries_data:
                    entry = AuditEntry.from_dict(entry_data)
                    self._entries.append(entry)
                    self._entries_by_agent[entry.agent_id].append(entry)
                    if entry.syscall_id:
                        self._entries_by_syscall[entry.syscall_id] = entry
                    count += 1
        else:
            raise ValueError(f"Unsupported file format: {extension}")

        return count

    def get_statistics(self) -> dict[str, Any]:
        """
        Get audit log statistics.

        Returns:
            Dictionary with statistics
        """
        total_entries = len(self._entries)
        if total_entries == 0:
            return {
                "total_entries": 0,
                "unique_agents": 0,
                "status_breakdown": {},
                "syscall_type_breakdown": {},
                "denied_operations": 0,
                "state_changes": 0,
            }

        # Count by status
        status_counts = defaultdict(int)
        for entry in self._entries:
            status_counts[entry.status.value] += 1

        # Count by syscall type
        syscall_counts = defaultdict(int)
        for entry in self._entries:
            syscall_counts[entry.syscall_type.value] += 1

        # Count denied and state changes
        denied = sum(1 for e in self._entries if e.was_denied())
        state_changes = sum(1 for e in self._entries if e.had_state_change())

        return {
            "total_entries": total_entries,
            "unique_agents": len(self._entries_by_agent),
            "status_breakdown": dict(status_counts),
            "syscall_type_breakdown": dict(syscall_counts),
            "denied_operations": denied,
            "state_changes": state_changes,
            "session_id": self._session_id,
            "oldest_entry": min(e.timestamp for e in self._entries).isoformat(),
            "newest_entry": max(e.timestamp for e in self._entries).isoformat(),
        }

    def clear_memory(self) -> None:
        """Clear in-memory audit entries (disk logs are preserved)."""
        self._entries.clear()
        self._entries_by_agent.clear()
        self._entries_by_syscall.clear()

    def _write_entry_to_disk(self, entry: AuditEntry) -> None:
        """
        Write audit entry to disk.

        Args:
            entry: Audit entry to write
        """
        try:
            with open(self._session_file, "a") as f:
                f.write(json.dumps(entry.to_dict()) + "\n")
        except Exception as e:
            # Log error but don't fail - audit logging should not break operations
            print(f"Warning: Failed to write audit entry to disk: {e}")

    def _sanitize_args(self, args: dict[str, Any]) -> dict[str, Any]:
        """
        Sanitize syscall arguments for logging.

        Removes or redacts sensitive information like passwords, tokens, etc.

        Args:
            args: Arguments to sanitize

        Returns:
            Sanitized arguments
        """
        sensitive_keys = {
            "password",
            "passwd",
            "token",
            "api_key",
            "secret",
            "credential",
            "auth",
            "private_key",
        }

        sanitized = {}
        for key, value in args.items():
            key_lower = key.lower()
            # Check if key contains any sensitive substring
            if any(sensitive in key_lower for sensitive in sensitive_keys):
                sanitized[key] = "[REDACTED]"
            else:
                # Recursively sanitize nested dicts
                if isinstance(value, dict):
                    sanitized[key] = self._sanitize_args(value)
                else:
                    sanitized[key] = value

        return sanitized

    def _sanitize_result(self, result: Any) -> Any:
        """
        Sanitize syscall result for logging.

        Args:
            result: Result to sanitize

        Returns:
            Sanitized result
        """
        if isinstance(result, dict):
            return self._sanitize_args(result)
        # For other types, return as-is
        # Could add more sophisticated sanitization here
        return result

    def _generate_frame_description(self, entry: AuditEntry) -> str:
        """
        Generate human-readable description for a replay frame.

        Args:
            entry: Audit entry

        Returns:
            Description string
        """
        agent_short = str(entry.agent_id)[:8]
        syscall_name = entry.syscall_type.value

        if entry.was_denied():
            return f"[{agent_short}] {syscall_name} - DENIED"
        elif entry.status == SyscallStatus.FAILED:
            return f"[{agent_short}] {syscall_name} - FAILED: {entry.error or 'Unknown error'}"
        elif entry.had_state_change():
            return f"[{agent_short}] {syscall_name} - Changed state"
        else:
            return f"[{agent_short}] {syscall_name} - Success"
