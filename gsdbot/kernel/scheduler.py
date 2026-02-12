"""
Scheduler with safety features for GSDBot kernel.

Implements time-slicing, agent queue management, loop detection,
and emergency kill switches to prevent runaway agents.
"""

import asyncio
import logging
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Optional
from uuid import UUID

from ..models import Agent, Syscall, SyscallResult, SyscallStatus

logger = logging.getLogger(__name__)


@dataclass
class AgentExecutionStats:
    """
    Statistics for tracking agent execution behavior.

    Attributes:
        agent_id: Agent identifier
        syscall_history: Recent syscall types (for loop detection)
        token_usage: Total tokens used by agent
        cycles_without_progress: Number of cycles with no state change
        last_state_hash: Hash of last known state
        started_at: When agent started executing
        last_activity: Last meaningful activity timestamp
    """

    agent_id: UUID
    syscall_history: deque = field(default_factory=lambda: deque(maxlen=20))
    token_usage: int = 0
    cycles_without_progress: int = 0
    last_state_hash: Optional[int] = None
    started_at: datetime = field(default_factory=datetime.utcnow)
    last_activity: datetime = field(default_factory=datetime.utcnow)

    def record_syscall(self, syscall_type: str) -> None:
        """Record a syscall in the history."""
        self.syscall_history.append(syscall_type)
        self.last_activity = datetime.utcnow()

    def record_tokens(self, tokens: int) -> None:
        """Record token usage."""
        self.token_usage += tokens
        self.last_activity = datetime.utcnow()

    def record_state_change(self, state_hash: int) -> None:
        """Record a state change."""
        if self.last_state_hash != state_hash:
            self.cycles_without_progress = 0
            self.last_state_hash = state_hash
        else:
            self.cycles_without_progress += 1
        self.last_activity = datetime.utcnow()


class LoopDetector:
    """
    Detects runaway agent behavior patterns.

    Monitors for:
    - Repeated identical syscalls
    - No state progress over multiple cycles
    - Excessive token usage
    - Execution timeouts
    """

    def __init__(
        self,
        max_repeated_syscalls: int = 10,
        max_cycles_without_progress: int = 5,
        max_tokens_per_agent: int = 100000,
        max_execution_time: timedelta = timedelta(minutes=30),
    ):
        """
        Initialize loop detector with thresholds.

        Args:
            max_repeated_syscalls: Maximum identical syscalls in a row
            max_cycles_without_progress: Maximum cycles with no state change
            max_tokens_per_agent: Maximum tokens per agent session
            max_execution_time: Maximum total execution time per agent
        """
        self.max_repeated_syscalls = max_repeated_syscalls
        self.max_cycles_without_progress = max_cycles_without_progress
        self.max_tokens_per_agent = max_tokens_per_agent
        self.max_execution_time = max_execution_time
        self.stats: dict[UUID, AgentExecutionStats] = {}

    def track_agent(self, agent_id: UUID) -> None:
        """Start tracking an agent."""
        if agent_id not in self.stats:
            self.stats[agent_id] = AgentExecutionStats(agent_id=agent_id)

    def untrack_agent(self, agent_id: UUID) -> None:
        """Stop tracking an agent."""
        if agent_id in self.stats:
            del self.stats[agent_id]

    def record_syscall(self, agent_id: UUID, syscall_type: str) -> None:
        """Record a syscall for an agent."""
        self.track_agent(agent_id)
        self.stats[agent_id].record_syscall(syscall_type)

    def record_tokens(self, agent_id: UUID, tokens: int) -> None:
        """Record token usage for an agent."""
        self.track_agent(agent_id)
        self.stats[agent_id].record_tokens(tokens)

    def record_state_change(self, agent_id: UUID, state_hash: int) -> None:
        """Record state change for an agent."""
        self.track_agent(agent_id)
        self.stats[agent_id].record_state_change(state_hash)

    def check_for_loop(self, agent_id: UUID) -> tuple[bool, Optional[str]]:
        """
        Check if agent is in a runaway loop.

        Args:
            agent_id: Agent to check

        Returns:
            Tuple of (is_looping, reason)
        """
        if agent_id not in self.stats:
            return False, None

        stats = self.stats[agent_id]

        # Check for repeated syscalls
        if len(stats.syscall_history) >= self.max_repeated_syscalls:
            recent = list(stats.syscall_history)[-self.max_repeated_syscalls:]
            if len(set(recent)) == 1:
                return True, f"Repeated syscall {recent[0]} {self.max_repeated_syscalls} times"

        # Check for no progress
        if stats.cycles_without_progress >= self.max_cycles_without_progress:
            return True, f"No state progress for {stats.cycles_without_progress} cycles"

        # Check for excessive token usage
        if stats.token_usage >= self.max_tokens_per_agent:
            return True, f"Excessive token usage: {stats.token_usage} tokens"

        # Check for execution timeout
        execution_time = datetime.utcnow() - stats.started_at
        if execution_time > self.max_execution_time:
            return True, f"Execution timeout: {execution_time.total_seconds():.1f}s"

        return False, None

    def get_stats(self, agent_id: UUID) -> Optional[AgentExecutionStats]:
        """Get execution statistics for an agent."""
        return self.stats.get(agent_id)


class Scheduler:
    """
    Agent scheduler with safety features.

    Manages agent execution queue, enforces timeouts, detects loops,
    and provides emergency kill switches for runaway agents.
    """

    def __init__(
        self,
        cycle_timeout: int = 60,
        max_queue_size: int = 1000,
        loop_detector: Optional[LoopDetector] = None,
    ):
        """
        Initialize scheduler.

        Args:
            cycle_timeout: Maximum time per agent cycle in seconds
            max_queue_size: Maximum ready queue size
            loop_detector: Optional custom loop detector
        """
        self.cycle_timeout = cycle_timeout
        self.max_queue_size = max_queue_size
        self.loop_detector = loop_detector or LoopDetector()

        # Agent queues
        self.ready_queue: deque[UUID] = deque()
        self.blocked_agents: dict[UUID, set[UUID]] = defaultdict(set)  # agent_id -> blocking_task_ids
        self.active_agent: Optional[UUID] = None

        # Emergency controls
        self.killed_agents: set[UUID] = set()
        self.paused: bool = False

        # Callbacks (to be set by kernel)
        self.run_agent_callback: Optional[Callable] = None
        self.process_syscalls_callback: Optional[Callable] = None
        self.get_agent_callback: Optional[Callable] = None

        logger.info(
            f"Scheduler initialized: cycle_timeout={cycle_timeout}s, "
            f"max_queue_size={max_queue_size}"
        )

    def register_callbacks(
        self,
        run_agent_callback: Callable,
        process_syscalls_callback: Callable,
        get_agent_callback: Callable,
    ) -> None:
        """
        Register kernel callbacks.

        Args:
            run_agent_callback: Function to run an agent's reasoning cycle
            process_syscalls_callback: Function to process agent syscalls
            get_agent_callback: Function to get agent by ID
        """
        self.run_agent_callback = run_agent_callback
        self.process_syscalls_callback = process_syscalls_callback
        self.get_agent_callback = get_agent_callback

    def enqueue_agent(self, agent_id: UUID) -> bool:
        """
        Add agent to ready queue.

        Args:
            agent_id: Agent to enqueue

        Returns:
            True if enqueued successfully, False if queue full or agent killed
        """
        if agent_id in self.killed_agents:
            logger.warning(f"Cannot enqueue killed agent {agent_id}")
            return False

        if len(self.ready_queue) >= self.max_queue_size:
            logger.error(f"Ready queue full ({self.max_queue_size}), cannot enqueue agent {agent_id}")
            return False

        if agent_id not in self.ready_queue:
            self.ready_queue.append(agent_id)
            logger.debug(f"Enqueued agent {agent_id}, queue size: {len(self.ready_queue)}")

        return True

    def block_agent(self, agent_id: UUID, blocking_task_ids: set[UUID]) -> None:
        """
        Mark agent as blocked on specific tasks.

        Args:
            agent_id: Agent to block
            blocking_task_ids: Set of task IDs blocking the agent
        """
        self.blocked_agents[agent_id] = blocking_task_ids

        # Remove from ready queue if present
        if agent_id in self.ready_queue:
            self.ready_queue.remove(agent_id)

        logger.debug(f"Blocked agent {agent_id} on tasks {blocking_task_ids}")

    def unblock_agent(self, agent_id: UUID) -> bool:
        """
        Unblock agent and add back to ready queue.

        Args:
            agent_id: Agent to unblock

        Returns:
            True if unblocked and enqueued successfully
        """
        if agent_id in self.blocked_agents:
            del self.blocked_agents[agent_id]
            logger.debug(f"Unblocked agent {agent_id}")
            return self.enqueue_agent(agent_id)
        return False

    def is_agent_blocked(self, agent_id: UUID) -> bool:
        """Check if agent is currently blocked."""
        return agent_id in self.blocked_agents

    def get_blocking_tasks(self, agent_id: UUID) -> set[UUID]:
        """Get task IDs blocking an agent."""
        return self.blocked_agents.get(agent_id, set())

    def kill_agent(self, agent_id: UUID, reason: str = "Manual kill") -> None:
        """
        Emergency kill an agent.

        Args:
            agent_id: Agent to kill
            reason: Reason for killing
        """
        self.killed_agents.add(agent_id)

        # Remove from all queues
        if agent_id in self.ready_queue:
            self.ready_queue.remove(agent_id)
        if agent_id in self.blocked_agents:
            del self.blocked_agents[agent_id]

        # Clean up loop detector
        self.loop_detector.untrack_agent(agent_id)

        logger.warning(f"KILLED agent {agent_id}: {reason}")

    def pause_scheduling(self) -> None:
        """Pause all scheduling (emergency stop)."""
        self.paused = True
        logger.warning("Scheduler PAUSED")

    def resume_scheduling(self) -> None:
        """Resume scheduling."""
        self.paused = False
        logger.info("Scheduler RESUMED")

    def is_paused(self) -> bool:
        """Check if scheduler is paused."""
        return self.paused

    async def _run_agent_with_timeout(
        self,
        agent_id: UUID,
        timeout: int,
    ) -> tuple[bool, Optional[str], list[Syscall]]:
        """
        Run agent with timeout enforcement.

        Args:
            agent_id: Agent to run
            timeout: Timeout in seconds

        Returns:
            Tuple of (success, error, syscalls)
        """
        try:
            # Run agent with timeout
            result = await asyncio.wait_for(
                self.run_agent_callback(agent_id),
                timeout=timeout,
            )
            return True, None, result.get("syscalls", [])

        except asyncio.TimeoutError:
            logger.error(f"Agent {agent_id} timed out after {timeout}s")
            return False, f"Timeout after {timeout}s", []

        except Exception as e:
            logger.error(f"Agent {agent_id} execution error: {e}", exc_info=True)
            return False, str(e), []

    async def run_cycle(self) -> dict[str, Any]:
        """
        Run one scheduler cycle.

        Process flow:
        1. Check if paused
        2. Pop agent from ready queue
        3. Run agent with timeout
        4. Process syscalls
        5. Check for loops/runaway behavior
        6. Re-queue agent or kill if needed

        Returns:
            Cycle statistics and status
        """
        if self.paused:
            logger.debug("Scheduler paused, skipping cycle")
            return {
                "status": "paused",
                "agent_id": None,
                "success": False,
            }

        # Check if queue is empty
        if not self.ready_queue:
            logger.debug("Ready queue empty")
            return {
                "status": "idle",
                "agent_id": None,
                "success": True,
                "queue_size": 0,
                "blocked_agents": len(self.blocked_agents),
            }

        # Pop next agent from queue
        agent_id = self.ready_queue.popleft()
        self.active_agent = agent_id

        # Check if agent was killed
        if agent_id in self.killed_agents:
            logger.warning(f"Skipping killed agent {agent_id}")
            self.active_agent = None
            return {
                "status": "killed",
                "agent_id": str(agent_id),
                "success": False,
            }

        logger.info(f"Running cycle for agent {agent_id}")
        cycle_start = datetime.utcnow()

        # Run agent with timeout
        success, error, syscalls = await self._run_agent_with_timeout(
            agent_id, self.cycle_timeout
        )

        cycle_duration = (datetime.utcnow() - cycle_start).total_seconds()

        # Record syscalls in loop detector
        for syscall in syscalls:
            self.loop_detector.record_syscall(agent_id, syscall.syscall_type.value)

        # Process syscalls
        syscall_results = []
        if success and syscalls:
            try:
                syscall_results = await self.process_syscalls_callback(agent_id, syscalls)
            except Exception as e:
                logger.error(f"Error processing syscalls for agent {agent_id}: {e}", exc_info=True)
                error = f"Syscall processing error: {e}"
                success = False

        # Check for loops/runaway behavior
        is_looping, loop_reason = self.loop_detector.check_for_loop(agent_id)

        if is_looping:
            logger.error(f"Agent {agent_id} detected in loop: {loop_reason}")
            self.kill_agent(agent_id, f"Loop detected: {loop_reason}")
            self.active_agent = None

            return {
                "status": "killed",
                "agent_id": str(agent_id),
                "success": False,
                "reason": loop_reason,
                "cycle_duration": cycle_duration,
            }

        # Re-queue agent if still active
        agent = self.get_agent_callback(agent_id) if self.get_agent_callback else None

        if agent and agent.status == "active":
            self.enqueue_agent(agent_id)

        self.active_agent = None

        return {
            "status": "completed",
            "agent_id": str(agent_id),
            "success": success,
            "error": error,
            "syscalls_processed": len(syscall_results),
            "cycle_duration": cycle_duration,
            "queue_size": len(self.ready_queue),
            "blocked_agents": len(self.blocked_agents),
        }

    def get_stats(self) -> dict[str, Any]:
        """
        Get scheduler statistics.

        Returns:
            Dictionary with scheduler stats
        """
        return {
            "ready_queue_size": len(self.ready_queue),
            "blocked_agents": len(self.blocked_agents),
            "killed_agents": len(self.killed_agents),
            "active_agent": str(self.active_agent) if self.active_agent else None,
            "paused": self.paused,
            "max_queue_size": self.max_queue_size,
            "cycle_timeout": self.cycle_timeout,
        }

    def get_agent_stats(self, agent_id: UUID) -> Optional[dict[str, Any]]:
        """
        Get execution statistics for a specific agent.

        Args:
            agent_id: Agent to get stats for

        Returns:
            Agent statistics or None
        """
        stats = self.loop_detector.get_stats(agent_id)
        if not stats:
            # Return minimal stats for known agents that were killed/untracked.
            if agent_id in self.killed_agents or self.is_agent_blocked(agent_id):
                return {
                    "agent_id": str(agent_id),
                    "token_usage": 0,
                    "cycles_without_progress": 0,
                    "recent_syscalls": [],
                    "started_at": None,
                    "last_activity": None,
                    "is_blocked": self.is_agent_blocked(agent_id),
                    "is_killed": agent_id in self.killed_agents,
                }
            return None

        return {
            "agent_id": str(agent_id),
            "token_usage": stats.token_usage,
            "cycles_without_progress": stats.cycles_without_progress,
            "recent_syscalls": list(stats.syscall_history)[-10:],
            "started_at": stats.started_at.isoformat(),
            "last_activity": stats.last_activity.isoformat(),
            "is_blocked": self.is_agent_blocked(agent_id),
            "is_killed": agent_id in self.killed_agents,
        }
