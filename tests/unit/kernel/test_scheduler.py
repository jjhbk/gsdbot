"""
Unit tests for the Scheduler with safety features.

Tests cover:
- Loop detection (repeated syscalls, no progress, excessive tokens)
- Timeout enforcement
- Emergency kill switches
- Queue management
- Blocked agent tracking
"""

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from gsdbot.kernel.scheduler import AgentExecutionStats, LoopDetector, Scheduler
from gsdbot.models import Agent, AgentConfig, Syscall, SyscallArgs, SyscallType


class TestAgentExecutionStats:
    """Test AgentExecutionStats tracking."""

    def test_initialization(self):
        """Test stats initialization."""
        agent_id = uuid4()
        stats = AgentExecutionStats(agent_id=agent_id)

        assert stats.agent_id == agent_id
        assert stats.token_usage == 0
        assert stats.cycles_without_progress == 0
        assert stats.last_state_hash is None
        assert len(stats.syscall_history) == 0

    def test_record_syscall(self):
        """Test syscall recording."""
        agent_id = uuid4()
        stats = AgentExecutionStats(agent_id=agent_id)

        stats.record_syscall("task_create")
        stats.record_syscall("agent_spawn")

        assert len(stats.syscall_history) == 2
        assert list(stats.syscall_history) == ["task_create", "agent_spawn"]

    def test_syscall_history_maxlen(self):
        """Test syscall history respects maxlen."""
        agent_id = uuid4()
        stats = AgentExecutionStats(agent_id=agent_id)

        # Add more than maxlen (20) syscalls
        for i in range(25):
            stats.record_syscall(f"syscall_{i}")

        # Should only keep last 20
        assert len(stats.syscall_history) == 20
        assert stats.syscall_history[0] == "syscall_5"
        assert stats.syscall_history[-1] == "syscall_24"

    def test_record_tokens(self):
        """Test token usage recording."""
        agent_id = uuid4()
        stats = AgentExecutionStats(agent_id=agent_id)

        stats.record_tokens(100)
        stats.record_tokens(250)
        stats.record_tokens(50)

        assert stats.token_usage == 400

    def test_record_state_change_with_change(self):
        """Test state change recording when state actually changes."""
        agent_id = uuid4()
        stats = AgentExecutionStats(agent_id=agent_id)

        stats.record_state_change(hash("state1"))
        assert stats.cycles_without_progress == 0
        assert stats.last_state_hash == hash("state1")

        stats.record_state_change(hash("state2"))
        assert stats.cycles_without_progress == 0
        assert stats.last_state_hash == hash("state2")

    def test_record_state_change_without_change(self):
        """Test state change recording when state doesn't change."""
        agent_id = uuid4()
        stats = AgentExecutionStats(agent_id=agent_id)

        state_hash = hash("unchanged_state")

        stats.record_state_change(state_hash)
        assert stats.cycles_without_progress == 0

        stats.record_state_change(state_hash)
        assert stats.cycles_without_progress == 1

        stats.record_state_change(state_hash)
        assert stats.cycles_without_progress == 2


class TestLoopDetector:
    """Test LoopDetector for runaway agent detection."""

    def test_initialization(self):
        """Test loop detector initialization."""
        detector = LoopDetector(
            max_repeated_syscalls=5,
            max_cycles_without_progress=3,
            max_tokens_per_agent=50000,
        )

        assert detector.max_repeated_syscalls == 5
        assert detector.max_cycles_without_progress == 3
        assert detector.max_tokens_per_agent == 50000

    def test_track_agent(self):
        """Test agent tracking."""
        detector = LoopDetector()
        agent_id = uuid4()

        detector.track_agent(agent_id)

        assert agent_id in detector.stats
        assert detector.stats[agent_id].agent_id == agent_id

    def test_untrack_agent(self):
        """Test agent untracking."""
        detector = LoopDetector()
        agent_id = uuid4()

        detector.track_agent(agent_id)
        assert agent_id in detector.stats

        detector.untrack_agent(agent_id)
        assert agent_id not in detector.stats

    def test_detect_repeated_syscalls(self):
        """Test detection of repeated syscalls."""
        detector = LoopDetector(max_repeated_syscalls=5)
        agent_id = uuid4()

        # Record 5 identical syscalls
        for _ in range(5):
            detector.record_syscall(agent_id, "task_get")

        is_looping, reason = detector.check_for_loop(agent_id)

        assert is_looping is True
        assert "Repeated syscall task_get 5 times" in reason

    def test_no_loop_with_varied_syscalls(self):
        """Test no loop detection with varied syscalls."""
        detector = LoopDetector(max_repeated_syscalls=5)
        agent_id = uuid4()

        # Record varied syscalls
        detector.record_syscall(agent_id, "task_get")
        detector.record_syscall(agent_id, "task_create")
        detector.record_syscall(agent_id, "agent_spawn")
        detector.record_syscall(agent_id, "task_get")

        is_looping, reason = detector.check_for_loop(agent_id)

        assert is_looping is False
        assert reason is None

    def test_detect_no_progress(self):
        """Test detection of no state progress."""
        detector = LoopDetector(max_cycles_without_progress=3)
        agent_id = uuid4()

        state_hash = hash("stuck_state")

        # Record same state 4 times (initial + 3 no-progress cycles)
        for _ in range(4):
            detector.record_state_change(agent_id, state_hash)

        is_looping, reason = detector.check_for_loop(agent_id)

        assert is_looping is True
        assert "No state progress for 3 cycles" in reason

    def test_detect_excessive_tokens(self):
        """Test detection of excessive token usage."""
        detector = LoopDetector(max_tokens_per_agent=1000)
        agent_id = uuid4()

        # Use 1500 tokens
        detector.record_tokens(agent_id, 800)
        detector.record_tokens(agent_id, 700)

        is_looping, reason = detector.check_for_loop(agent_id)

        assert is_looping is True
        assert "Excessive token usage: 1500 tokens" in reason

    def test_detect_execution_timeout(self):
        """Test detection of execution timeout."""
        detector = LoopDetector(max_execution_time=timedelta(seconds=1))
        agent_id = uuid4()

        # Manually create old stats
        detector.track_agent(agent_id)
        detector.stats[agent_id].started_at = datetime.utcnow() - timedelta(seconds=2)

        is_looping, reason = detector.check_for_loop(agent_id)

        assert is_looping is True
        assert "Execution timeout" in reason

    def test_get_stats(self):
        """Test getting agent statistics."""
        detector = LoopDetector()
        agent_id = uuid4()

        detector.record_syscall(agent_id, "task_create")
        detector.record_tokens(agent_id, 100)

        stats = detector.get_stats(agent_id)

        assert stats is not None
        assert stats.agent_id == agent_id
        assert stats.token_usage == 100
        assert len(stats.syscall_history) == 1


class TestScheduler:
    """Test Scheduler queue management and safety features."""

    def test_initialization(self):
        """Test scheduler initialization."""
        scheduler = Scheduler(
            cycle_timeout=30,
            max_queue_size=50,
        )

        assert scheduler.cycle_timeout == 30
        assert scheduler.max_queue_size == 50
        assert len(scheduler.ready_queue) == 0
        assert len(scheduler.blocked_agents) == 0
        assert len(scheduler.killed_agents) == 0
        assert scheduler.paused is False

    def test_enqueue_agent(self):
        """Test adding agent to ready queue."""
        scheduler = Scheduler()
        agent_id = uuid4()

        result = scheduler.enqueue_agent(agent_id)

        assert result is True
        assert agent_id in scheduler.ready_queue
        assert len(scheduler.ready_queue) == 1

    def test_enqueue_duplicate_agent(self):
        """Test enqueueing same agent twice doesn't duplicate."""
        scheduler = Scheduler()
        agent_id = uuid4()

        scheduler.enqueue_agent(agent_id)
        scheduler.enqueue_agent(agent_id)

        assert len(scheduler.ready_queue) == 1

    def test_enqueue_max_queue_size(self):
        """Test queue size limit enforcement."""
        scheduler = Scheduler(max_queue_size=3)

        agent1 = uuid4()
        agent2 = uuid4()
        agent3 = uuid4()
        agent4 = uuid4()

        assert scheduler.enqueue_agent(agent1) is True
        assert scheduler.enqueue_agent(agent2) is True
        assert scheduler.enqueue_agent(agent3) is True
        assert scheduler.enqueue_agent(agent4) is False

        assert len(scheduler.ready_queue) == 3

    def test_enqueue_killed_agent(self):
        """Test cannot enqueue killed agent."""
        scheduler = Scheduler()
        agent_id = uuid4()

        scheduler.kill_agent(agent_id, "Test kill")

        result = scheduler.enqueue_agent(agent_id)

        assert result is False
        assert agent_id not in scheduler.ready_queue

    def test_block_agent(self):
        """Test blocking agent."""
        scheduler = Scheduler()
        agent_id = uuid4()
        task_ids = {uuid4(), uuid4()}

        scheduler.enqueue_agent(agent_id)
        scheduler.block_agent(agent_id, task_ids)

        assert scheduler.is_agent_blocked(agent_id) is True
        assert scheduler.get_blocking_tasks(agent_id) == task_ids
        assert agent_id not in scheduler.ready_queue

    def test_unblock_agent(self):
        """Test unblocking agent."""
        scheduler = Scheduler()
        agent_id = uuid4()
        task_ids = {uuid4()}

        scheduler.block_agent(agent_id, task_ids)
        assert scheduler.is_agent_blocked(agent_id) is True

        result = scheduler.unblock_agent(agent_id)

        assert result is True
        assert scheduler.is_agent_blocked(agent_id) is False
        assert agent_id in scheduler.ready_queue

    def test_kill_agent(self):
        """Test emergency kill switch."""
        scheduler = Scheduler()
        agent_id = uuid4()

        scheduler.enqueue_agent(agent_id)
        scheduler.block_agent(agent_id, {uuid4()})

        scheduler.kill_agent(agent_id, "Test kill")

        assert agent_id in scheduler.killed_agents
        assert agent_id not in scheduler.ready_queue
        assert agent_id not in scheduler.blocked_agents

    def test_pause_resume_scheduling(self):
        """Test pause and resume functionality."""
        scheduler = Scheduler()

        assert scheduler.is_paused() is False

        scheduler.pause_scheduling()
        assert scheduler.is_paused() is True

        scheduler.resume_scheduling()
        assert scheduler.is_paused() is False

    def test_get_stats(self):
        """Test getting scheduler statistics."""
        scheduler = Scheduler(cycle_timeout=45, max_queue_size=200)
        agent_id = uuid4()

        scheduler.enqueue_agent(agent_id)

        stats = scheduler.get_stats()

        assert stats["ready_queue_size"] == 1
        assert stats["blocked_agents"] == 0
        assert stats["killed_agents"] == 0
        assert stats["paused"] is False
        assert stats["max_queue_size"] == 200
        assert stats["cycle_timeout"] == 45

    @pytest.mark.asyncio
    async def test_run_cycle_empty_queue(self):
        """Test run_cycle with empty queue."""
        scheduler = Scheduler()

        result = await scheduler.run_cycle()

        assert result["status"] == "idle"
        assert result["agent_id"] is None
        assert result["queue_size"] == 0

    @pytest.mark.asyncio
    async def test_run_cycle_paused(self):
        """Test run_cycle when scheduler is paused."""
        scheduler = Scheduler()
        scheduler.pause_scheduling()

        result = await scheduler.run_cycle()

        assert result["status"] == "paused"
        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_run_cycle_killed_agent(self):
        """Test run_cycle skips killed agent."""
        scheduler = Scheduler()
        agent_id = uuid4()

        scheduler.kill_agent(agent_id, "Pre-killed")
        scheduler.ready_queue.append(agent_id)  # Force add to queue

        result = await scheduler.run_cycle()

        assert result["status"] == "killed"
        assert result["agent_id"] == str(agent_id)
        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_run_cycle_success(self):
        """Test successful run_cycle execution."""
        scheduler = Scheduler()
        agent_id = uuid4()

        # Mock callbacks
        async def mock_run_agent(aid):
            return {"syscalls": []}

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            agent = MagicMock()
            agent.status = "idle"
            return agent

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        scheduler.enqueue_agent(agent_id)

        result = await scheduler.run_cycle()

        assert result["status"] == "completed"
        assert result["agent_id"] == str(agent_id)
        assert result["success"] is True
        assert result["syscalls_processed"] == 0

    @pytest.mark.asyncio
    async def test_run_cycle_with_timeout(self):
        """Test run_cycle with agent timeout."""
        scheduler = Scheduler(cycle_timeout=1)
        agent_id = uuid4()

        # Mock callback that times out
        async def mock_run_agent_slow(aid):
            await asyncio.sleep(5)  # Longer than timeout
            return {"syscalls": []}

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            return None

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent_slow,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        scheduler.enqueue_agent(agent_id)

        result = await scheduler.run_cycle()

        assert result["success"] is False
        assert "Timeout" in result["error"]

    @pytest.mark.asyncio
    async def test_run_cycle_with_loop_detection(self):
        """Test run_cycle kills agent on loop detection."""
        scheduler = Scheduler()
        scheduler.loop_detector = LoopDetector(max_repeated_syscalls=3)
        agent_id = uuid4()

        # Pre-populate loop detector with repeated syscalls
        for _ in range(3):
            scheduler.loop_detector.record_syscall(agent_id, "task_get")

        # Mock callbacks
        async def mock_run_agent(aid):
            return {
                "syscalls": [
                    Syscall(
                        syscall_type=SyscallType.TASK_GET,
                        agent_id=aid,
                        args=SyscallArgs(),
                    )
                ]
            }

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            return None

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        scheduler.enqueue_agent(agent_id)

        result = await scheduler.run_cycle()

        assert result["status"] == "killed"
        assert "loop" in result["reason"].lower()
        assert agent_id in scheduler.killed_agents

    @pytest.mark.asyncio
    async def test_run_cycle_requeues_active_agent(self):
        """Test run_cycle re-queues active agent."""
        scheduler = Scheduler()
        agent_id = uuid4()

        # Mock callbacks
        async def mock_run_agent(aid):
            return {"syscalls": []}

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            agent = MagicMock()
            agent.status = "active"
            return agent

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        scheduler.enqueue_agent(agent_id)
        initial_queue_size = len(scheduler.ready_queue)

        result = await scheduler.run_cycle()

        assert result["success"] is True
        # Agent should be re-queued
        assert len(scheduler.ready_queue) == initial_queue_size

    @pytest.mark.asyncio
    async def test_run_cycle_error_handling(self):
        """Test run_cycle handles execution errors."""
        scheduler = Scheduler()
        agent_id = uuid4()

        # Mock callback that raises exception
        async def mock_run_agent_error(aid):
            raise RuntimeError("Agent execution failed")

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            return None

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent_error,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        scheduler.enqueue_agent(agent_id)

        result = await scheduler.run_cycle()

        assert result["success"] is False
        assert "Agent execution failed" in result["error"]

    def test_get_agent_stats(self):
        """Test getting agent-specific statistics."""
        scheduler = Scheduler()
        agent_id = uuid4()

        # Record some activity
        scheduler.loop_detector.record_syscall(agent_id, "task_create")
        scheduler.loop_detector.record_tokens(agent_id, 500)

        stats = scheduler.get_agent_stats(agent_id)

        assert stats is not None
        assert stats["agent_id"] == str(agent_id)
        assert stats["token_usage"] == 500
        assert "task_create" in stats["recent_syscalls"]
        assert stats["is_blocked"] is False
        assert stats["is_killed"] is False

    def test_get_agent_stats_blocked(self):
        """Test agent stats shows blocked status."""
        scheduler = Scheduler()
        agent_id = uuid4()

        scheduler.loop_detector.track_agent(agent_id)
        scheduler.block_agent(agent_id, {uuid4()})

        stats = scheduler.get_agent_stats(agent_id)

        assert stats["is_blocked"] is True

    def test_get_agent_stats_killed(self):
        """Test agent stats shows killed status."""
        scheduler = Scheduler()
        agent_id = uuid4()

        scheduler.loop_detector.track_agent(agent_id)
        scheduler.kill_agent(agent_id, "Test")

        stats = scheduler.get_agent_stats(agent_id)

        assert stats["is_killed"] is True

    def test_register_callbacks(self):
        """Test callback registration."""
        scheduler = Scheduler()

        run_callback = AsyncMock()
        process_callback = AsyncMock()
        get_callback = MagicMock()

        scheduler.register_callbacks(
            run_agent_callback=run_callback,
            process_syscalls_callback=process_callback,
            get_agent_callback=get_callback,
        )

        assert scheduler.run_agent_callback == run_callback
        assert scheduler.process_syscalls_callback == process_callback
        assert scheduler.get_agent_callback == get_callback


class TestSchedulerIntegration:
    """Integration tests for scheduler components working together."""

    @pytest.mark.asyncio
    async def test_full_cycle_with_multiple_agents(self):
        """Test multiple agents cycling through scheduler."""
        scheduler = Scheduler()
        agent1_id = uuid4()
        agent2_id = uuid4()

        call_count = {"count": 0}

        async def mock_run_agent(aid):
            call_count["count"] += 1
            return {"syscalls": []}

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            agent = MagicMock()
            agent.status = "idle"
            return agent

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        scheduler.enqueue_agent(agent1_id)
        scheduler.enqueue_agent(agent2_id)

        # Run two cycles
        result1 = await scheduler.run_cycle()
        result2 = await scheduler.run_cycle()

        assert result1["success"] is True
        assert result2["success"] is True
        assert call_count["count"] == 2

    @pytest.mark.asyncio
    async def test_block_unblock_workflow(self):
        """Test blocking and unblocking agent workflow."""
        scheduler = Scheduler()
        agent_id = uuid4()
        task_id = uuid4()

        async def mock_run_agent(aid):
            return {"syscalls": []}

        async def mock_process_syscalls(aid, syscalls):
            return []

        def mock_get_agent(aid):
            return None

        scheduler.register_callbacks(
            run_agent_callback=mock_run_agent,
            process_syscalls_callback=mock_process_syscalls,
            get_agent_callback=mock_get_agent,
        )

        # Enqueue agent
        scheduler.enqueue_agent(agent_id)
        assert len(scheduler.ready_queue) == 1

        # Block agent
        scheduler.block_agent(agent_id, {task_id})
        assert len(scheduler.ready_queue) == 0
        assert scheduler.is_agent_blocked(agent_id)

        # Try to run cycle - should be idle
        result = await scheduler.run_cycle()
        assert result["status"] == "idle"

        # Unblock agent
        scheduler.unblock_agent(agent_id)
        assert len(scheduler.ready_queue) == 1
        assert not scheduler.is_agent_blocked(agent_id)

        # Run cycle - should succeed
        result = await scheduler.run_cycle()
        assert result["success"] is True
