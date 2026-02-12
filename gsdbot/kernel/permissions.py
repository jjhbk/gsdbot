"""Permission checking and enforcement for GSDBot kernel."""

import fnmatch
import hashlib
import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from gsdbot.models.permission import (
    PathPattern,
    PermissionLevel,
    PermissionSet,
    RateLimit,
    ToolPermission,
)
from gsdbot.models.syscall import SyscallType


@dataclass
class RateLimitState:
    """
    Tracks rate limit state for a specific operation.

    Attributes:
        calls: List of recent call timestamps
        last_reset: Last time the window was reset
        burst_used: Current burst credits used
    """

    calls: list[float] = field(default_factory=list)
    last_reset: float = field(default_factory=time.time)
    burst_used: int = 0

    def cleanup_old_calls(self, window_seconds: int) -> None:
        """Remove calls outside the current window."""
        cutoff = time.time() - window_seconds
        self.calls = [t for t in self.calls if t > cutoff]

    def add_call(self) -> None:
        """Record a new call."""
        self.calls.append(time.time())

    def get_call_count(self, window_seconds: int) -> int:
        """Get number of calls in the current window."""
        self.cleanup_old_calls(window_seconds)
        return len(self.calls)


@dataclass
class PermissionCheckResult:
    """
    Result of a permission check.

    Attributes:
        allowed: Whether the operation is allowed
        reason: Reason for denial if not allowed
        requires_approval: Whether operation requires human approval
        matched_pattern: Matched path pattern if applicable
        rate_limited: Whether request was rate limited
        metadata: Additional check metadata
    """

    allowed: bool
    reason: Optional[str] = None
    requires_approval: bool = False
    matched_pattern: Optional[str] = None
    rate_limited: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        """Allow result to be used in boolean context."""
        return self.allowed


class PermissionChecker:
    """
    Enforces permission policies and rate limits for agent operations.

    This class is the central security enforcement point for the kernel,
    validating all agent operations against permission sets and enforcing
    resource limits.
    """

    def __init__(self) -> None:
        """Initialize permission checker."""
        self._permission_sets: dict[UUID, PermissionSet] = {}
        self._agent_permissions: dict[UUID, UUID] = {}  # agent_id -> permission_set_id
        self._rate_limit_state: dict[str, RateLimitState] = defaultdict(RateLimitState)

    def register_permission_set(self, perm_set: PermissionSet) -> None:
        """
        Register a permission set.

        Args:
            perm_set: Permission set to register
        """
        self._permission_sets[perm_set.id] = perm_set

    def assign_permissions(self, agent_id: UUID, permission_set_id: UUID) -> None:
        """
        Assign a permission set to an agent.

        Args:
            agent_id: Agent to assign permissions to
            permission_set_id: Permission set to assign

        Raises:
            ValueError: If permission set not found
        """
        if permission_set_id not in self._permission_sets:
            raise ValueError(f"Permission set {permission_set_id} not found")
        self._agent_permissions[agent_id] = permission_set_id

    def get_agent_permissions(self, agent_id: UUID) -> Optional[PermissionSet]:
        """
        Get permission set for an agent.

        Args:
            agent_id: Agent ID

        Returns:
            Permission set or None if not assigned
        """
        perm_set_id = self._agent_permissions.get(agent_id)
        if perm_set_id:
            return self._permission_sets.get(perm_set_id)
        return None

    def check_access(
        self,
        agent_id: UUID,
        tool: str,
        operation: str,
        args: dict[str, Any],
    ) -> PermissionCheckResult:
        """
        Check if an agent has permission to perform an operation.

        This is the main entry point for permission checking. It validates:
        1. Agent has a permission set assigned
        2. Operation is not explicitly denied
        3. Tool is allowed with any argument restrictions
        4. Path access patterns (if applicable)
        5. Rate limits are not exceeded
        6. Whether operation requires human approval

        Args:
            agent_id: ID of agent requesting access
            tool: Tool/syscall being invoked
            operation: Specific operation (e.g., "read", "write", "execute")
            args: Operation arguments

        Returns:
            PermissionCheckResult with decision and metadata
        """
        # Get permission set for agent
        perm_set = self.get_agent_permissions(agent_id)
        if not perm_set:
            return PermissionCheckResult(
                allowed=False,
                reason=f"No permission set assigned to agent {agent_id}",
            )

        # Check if operation requires approval
        requires_approval = perm_set.requires_approval(tool) or perm_set.requires_approval(
            f"{tool}:{operation}"
        )

        # Check syscall-level permissions
        if not self._check_syscall_allowed(perm_set, tool):
            return PermissionCheckResult(
                allowed=False,
                reason=f"Syscall {tool} is not allowed",
                requires_approval=requires_approval,
            )

        # Check tool-specific permissions
        tool_check = self._check_tool_permission(perm_set, tool, args)
        if not tool_check.allowed:
            return tool_check

        # Check path patterns if path argument provided
        path = args.get("path") or args.get("file_path") or args.get("directory")
        if path:
            path_check = self._check_path_access(
                perm_set, str(path), self._operation_to_permission_level(operation)
            )
            if not path_check.allowed:
                return path_check

        # Check rate limits
        rate_check = self._check_rate_limit(perm_set, agent_id, tool)
        if not rate_check.allowed:
            return rate_check

        # All checks passed
        return PermissionCheckResult(
            allowed=True,
            requires_approval=requires_approval,
            metadata={
                "permission_level": perm_set.level.value,
                "tool": tool,
                "operation": operation,
            },
        )

    def _check_syscall_allowed(self, perm_set: PermissionSet, syscall: str) -> bool:
        """
        Check if a syscall is allowed by the permission set.

        Args:
            perm_set: Permission set to check
            syscall: Syscall name to check

        Returns:
            True if allowed, False otherwise
        """
        # Convert to SyscallType if possible
        try:
            syscall_type = SyscallType(syscall)
            return perm_set.is_syscall_allowed(syscall_type.value)
        except ValueError:
            # Not a standard syscall, check as string
            return perm_set.is_syscall_allowed(syscall)

    def _check_tool_permission(
        self, perm_set: PermissionSet, tool: str, args: dict[str, Any]
    ) -> PermissionCheckResult:
        """
        Check tool-specific permissions.

        Args:
            perm_set: Permission set
            tool: Tool name
            args: Tool arguments

        Returns:
            Permission check result
        """
        tool_perm = perm_set.get_tool_permission(tool)

        # If no specific tool permission, allow by default
        if not tool_perm:
            return PermissionCheckResult(allowed=True)

        # Check if tool is explicitly denied
        if not tool_perm.allowed:
            return PermissionCheckResult(
                allowed=False,
                reason=f"Tool {tool} is explicitly denied",
            )

        # Check denied args patterns
        for arg_name, patterns in tool_perm.denied_args.items():
            if arg_name in args:
                arg_value = str(args[arg_name])
                for pattern in patterns:
                    if fnmatch.fnmatch(arg_value, pattern):
                        return PermissionCheckResult(
                            allowed=False,
                            reason=f"Argument {arg_name}={arg_value} matches denied pattern {pattern}",
                        )

        # Check allowed args patterns (if any are specified)
        if tool_perm.allowed_args:
            for arg_name, patterns in tool_perm.allowed_args.items():
                if arg_name in args:
                    arg_value = str(args[arg_name])
                    matched = any(fnmatch.fnmatch(arg_value, pattern) for pattern in patterns)
                    if not matched:
                        return PermissionCheckResult(
                            allowed=False,
                            reason=f"Argument {arg_name}={arg_value} does not match any allowed pattern",
                        )

        return PermissionCheckResult(allowed=True)

    def _check_path_access(
        self, perm_set: PermissionSet, path: str, required_level: PermissionLevel
    ) -> PermissionCheckResult:
        """
        Check if path access is allowed based on path patterns.

        Args:
            perm_set: Permission set
            path: Path to check
            required_level: Required permission level

        Returns:
            Permission check result
        """
        if not perm_set.path_patterns:
            # No patterns defined, use base permission level
            if self._permission_level_sufficient(perm_set.level, required_level):
                return PermissionCheckResult(allowed=True)
            return PermissionCheckResult(
                allowed=False,
                reason=f"Base permission level {perm_set.level.value} insufficient for {required_level.value}",
            )

        # Normalize path
        normalized_path = str(Path(path).resolve())

        # Check patterns in order (first match wins)
        for pattern in perm_set.path_patterns:
            if self._path_matches_pattern(normalized_path, pattern.pattern):
                if pattern.allow and self._permission_level_sufficient(
                    pattern.permission, required_level
                ):
                    return PermissionCheckResult(
                        allowed=True,
                        matched_pattern=pattern.pattern,
                    )
                elif not pattern.allow:
                    return PermissionCheckResult(
                        allowed=False,
                        reason=f"Path {path} denied by pattern {pattern.pattern}",
                        matched_pattern=pattern.pattern,
                    )

        # No pattern matched, deny by default
        return PermissionCheckResult(
            allowed=False,
            reason=f"Path {path} does not match any allowed patterns",
        )

    def _path_matches_pattern(self, path: str, pattern: str) -> bool:
        """
        Check if a path matches a glob pattern.

        Supports standard glob patterns:
        - * matches any characters except /
        - ** matches any characters including /
        - ? matches a single character
        - [abc] matches any character in the set

        Args:
            path: Normalized path to check
            pattern: Glob pattern

        Returns:
            True if path matches pattern
        """
        # Handle ** for recursive matching
        if "**" in pattern:
            # Convert ** to special marker, then to regex-like pattern
            pattern_parts = pattern.split("**")
            for i, part in enumerate(pattern_parts):
                pattern_parts[i] = fnmatch.translate(part).strip("\\Z(?ms)")
            regex_pattern = ".*".join(pattern_parts)
            import re

            return bool(re.match(regex_pattern, path))

        # Standard glob matching
        return fnmatch.fnmatch(path, pattern)

    def _check_rate_limit(
        self, perm_set: PermissionSet, agent_id: UUID, tool: str
    ) -> PermissionCheckResult:
        """
        Check if operation is rate limited.

        Args:
            perm_set: Permission set
            agent_id: Agent ID
            tool: Tool name

        Returns:
            Permission check result
        """
        # Check tool-specific rate limit
        tool_perm = perm_set.get_tool_permission(tool)
        if tool_perm and tool_perm.rate_limit:
            limit = tool_perm.rate_limit
            key = f"{agent_id}:{tool}"
            if not self._check_rate_limit_window(key, limit):
                return PermissionCheckResult(
                    allowed=False,
                    reason=f"Rate limit exceeded for {tool}: {limit.max_calls} calls per {limit.window_seconds}s",
                    rate_limited=True,
                )

        # Check global rate limits
        for op_type, limit in perm_set.rate_limits.items():
            if op_type == tool or op_type == "*":
                key = f"{agent_id}:{op_type}"
                if not self._check_rate_limit_window(key, limit):
                    return PermissionCheckResult(
                        allowed=False,
                        reason=f"Global rate limit exceeded: {limit.max_calls} calls per {limit.window_seconds}s",
                        rate_limited=True,
                    )

        return PermissionCheckResult(allowed=True)

    def _check_rate_limit_window(self, key: str, limit: RateLimit) -> bool:
        """
        Check if rate limit is exceeded for a specific key.

        Args:
            key: Rate limit key (agent_id:operation)
            limit: Rate limit configuration

        Returns:
            True if under limit, False if exceeded
        """
        state = self._rate_limit_state[key]
        call_count = state.get_call_count(limit.window_seconds)

        # Check if we're under the limit
        if call_count < limit.max_calls:
            state.add_call()
            return True

        # Check burst allowance
        if state.burst_used < limit.burst_size:
            state.burst_used += 1
            state.add_call()
            return True

        return False

    def _operation_to_permission_level(self, operation: str) -> PermissionLevel:
        """
        Map operation string to permission level.

        Args:
            operation: Operation name

        Returns:
            Corresponding permission level
        """
        operation_lower = operation.lower()
        if operation_lower in ("read", "get", "list", "query"):
            return PermissionLevel.READ
        elif operation_lower in ("write", "update", "create", "delete"):
            return PermissionLevel.WRITE
        elif operation_lower in ("execute", "run", "spawn"):
            return PermissionLevel.EXECUTE
        elif operation_lower in ("admin", "configure", "grant"):
            return PermissionLevel.ADMIN
        else:
            # Default to EXECUTE for unknown operations
            return PermissionLevel.EXECUTE

    def _permission_level_sufficient(
        self, granted: PermissionLevel, required: PermissionLevel
    ) -> bool:
        """
        Check if granted permission level is sufficient for required level.

        Permission hierarchy: NONE < READ < WRITE < EXECUTE < ADMIN

        Args:
            granted: Permission level granted
            required: Permission level required

        Returns:
            True if granted >= required
        """
        hierarchy = {
            PermissionLevel.NONE: 0,
            PermissionLevel.READ: 1,
            PermissionLevel.WRITE: 2,
            PermissionLevel.EXECUTE: 3,
            PermissionLevel.ADMIN: 4,
        }
        return hierarchy[granted] >= hierarchy[required]

    def reset_rate_limits(self, agent_id: Optional[UUID] = None, tool: Optional[str] = None) -> None:
        """
        Reset rate limits.

        Args:
            agent_id: If provided, reset only this agent's limits
            tool: If provided, reset only this tool's limits
        """
        if agent_id and tool:
            # Reset specific agent+tool
            key = f"{agent_id}:{tool}"
            if key in self._rate_limit_state:
                del self._rate_limit_state[key]
        elif agent_id:
            # Reset all limits for agent
            prefix = f"{agent_id}:"
            keys_to_delete = [k for k in self._rate_limit_state if k.startswith(prefix)]
            for key in keys_to_delete:
                del self._rate_limit_state[key]
        elif tool:
            # Reset all limits for tool
            suffix = f":{tool}"
            keys_to_delete = [k for k in self._rate_limit_state if k.endswith(suffix)]
            for key in keys_to_delete:
                del self._rate_limit_state[key]
        else:
            # Reset all
            self._rate_limit_state.clear()

    def get_rate_limit_status(
        self, agent_id: UUID, tool: str
    ) -> dict[str, Any]:
        """
        Get current rate limit status for an agent and tool.

        Args:
            agent_id: Agent ID
            tool: Tool name

        Returns:
            Dictionary with rate limit status
        """
        perm_set = self.get_agent_permissions(agent_id)
        if not perm_set:
            return {"error": "No permission set assigned"}

        # Check tool-specific rate limit
        tool_perm = perm_set.get_tool_permission(tool)
        if tool_perm and tool_perm.rate_limit:
            limit = tool_perm.rate_limit
            key = f"{agent_id}:{tool}"
            state = self._rate_limit_state[key]
            call_count = state.get_call_count(limit.window_seconds)

            return {
                "tool": tool,
                "max_calls": limit.max_calls,
                "window_seconds": limit.window_seconds,
                "current_calls": call_count,
                "remaining": max(0, limit.max_calls - call_count),
                "burst_size": limit.burst_size,
                "burst_used": state.burst_used,
            }

        return {"tool": tool, "rate_limit": None}
