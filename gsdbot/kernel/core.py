"""
GSDBot Kernel Core

The main Kernel class that orchestrates all subsystems.
This is the central integration point for the entire GSDBot system.
"""

import asyncio
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import UUID

from gsdbot.models.agent import Agent, AgentConfig
from gsdbot.models.task import Task, TaskStatus
from gsdbot.models.syscall import Syscall, SyscallArgs, SyscallResult, SyscallStatus, SyscallType
from gsdbot.models.state import SystemState
from gsdbot.config.kernel_config import KernelConfig

from gsdbot.kernel.state_store import StateStore
from gsdbot.kernel.syscall_router import SyscallRouter
from gsdbot.kernel.task_tree import TaskTreeManager
from gsdbot.kernel.permissions import PermissionChecker
from gsdbot.kernel.audit import AuditLog
from gsdbot.kernel.scheduler import Scheduler

from gsdbot.kernel.devices.base import Device
from gsdbot.kernel.devices.filesystem import FilesystemDevice
from gsdbot.kernel.devices.bash import BashDevice
from gsdbot.kernel.devices.web import WebDevice
from gsdbot.kernel.devices.search import SearchDevice

logger = logging.getLogger(__name__)


class Kernel:
    """
    Main Kernel class for GSDBot.

    Orchestrates all subsystems:
    - State management (event-sourced)
    - Syscall routing and processing
    - Task tree management
    - Permission checking
    - Audit logging
    - Agent scheduling
    - Device management

    The kernel owns control and treats agents as untrusted processes.
    All agent actions must go through the syscall interface.
    """

    def __init__(
        self,
        config: KernelConfig,
        storage_path: Optional[Path] = None
    ):
        """
        Initialize the kernel with all subsystems.

        Args:
            config: Kernel configuration
            storage_path: Base path for kernel storage (state, audit, etc.)
        """
        self.config = config
        self.storage_path = storage_path or Path.home() / ".gsdbot"
        self.storage_path.mkdir(parents=True, exist_ok=True)

        logger.info(f"Initializing GSDBot Kernel at {self.storage_path}")

        # Initialize subsystems
        self._init_state_store()
        self._init_audit_log()
        self._init_permissions()
        self._init_devices()
        self._init_task_tree()
        self._init_syscall_router()
        self._init_scheduler()

        self._running = False
        self._agents: dict[UUID, Agent] = {}
        self._agent_processes: dict[UUID, Any] = {}

        logger.info("GSDBot Kernel initialized successfully")

    def _init_state_store(self) -> None:
        """Initialize the event-sourced state store."""
        state_path = self.storage_path / "state"
        state_path.mkdir(parents=True, exist_ok=True)

        self.state_store = StateStore(
            storage_dir=state_path,
            snapshot_interval=100  # Snapshot every 100 events
        )
        logger.info(f"State store initialized at {state_path}")

    def _init_audit_log(self) -> None:
        """Initialize the audit logging system."""
        audit_path = self.storage_path / "audit"
        audit_path.mkdir(parents=True, exist_ok=True)

        self.audit_log = AuditLog(
            log_directory=audit_path
        )
        logger.info(f"Audit log initialized at {audit_path}")

    def _init_permissions(self) -> None:
        """Initialize the permission checking system."""
        self.permission_checker = PermissionChecker()
        logger.info("Permission checker initialized")

    def _init_devices(self) -> None:
        """Initialize all device handlers."""
        self.devices: Dict[str, Device] = {
            "filesystem": FilesystemDevice(),
            "bash": BashDevice(),
            "web": WebDevice(),
            "search": SearchDevice(),
        }
        logger.info(f"Initialized {len(self.devices)} devices")

    def _init_task_tree(self) -> None:
        """Initialize the task tree manager."""
        self.task_tree = TaskTreeManager()
        logger.info("Task tree manager initialized")

    def _init_syscall_router(self) -> None:
        """Initialize the syscall router."""
        self.syscall_router = SyscallRouter(
            # NOTE: permission/audit integration in SyscallRouter currently follows
            # a protocol that does not match concrete PermissionChecker/AuditLog.
            # Kernel performs audit logging in process_syscall().
            permission_checker=None,
            audit_logger=None,
        )
        self._register_syscall_handlers()
        logger.info("Syscall router initialized")

    def _register_syscall_handlers(self) -> None:
        """Register kernel syscall handlers."""
        self.syscall_router.register_handler(SyscallType.DEVICE_READ, self._handle_device_read)
        self.syscall_router.register_handler(SyscallType.DEVICE_WRITE, self._handle_device_write)
        self.syscall_router.register_handler(
            SyscallType.DEVICE_EXECUTE, self._handle_device_execute
        )
        self.syscall_router.register_handler(SyscallType.DEVICE_LIST, self._handle_device_list)

    def _resolve_device(
        self, syscall: Syscall, default_operation: Optional[str] = None
    ) -> tuple[Optional[Device], Optional[str], SyscallArgs, Optional[str]]:
        """
        Resolve target device + operation from syscall args.

        Returns:
            (device, operation, device_args, error)
        """
        args = dict(syscall.args.data)
        device_name = args.pop("device", None) or args.pop("device_type", None)
        operation = args.pop("operation", None) or default_operation
        device_args = SyscallArgs(data=args)

        if not device_name:
            return None, None, device_args, "Missing required argument: device"

        device = self.devices.get(device_name)
        if not device:
            return (
                None,
                None,
                device_args,
                f"Unknown device '{device_name}'. Available: {', '.join(sorted(self.devices.keys()))}",
            )

        return device, operation, device_args, None

    def _pick_default_operation(self, device_name: str, syscall_type: SyscallType) -> Optional[str]:
        """Best-effort default operation mapping by device and syscall type."""
        mappings: dict[SyscallType, dict[str, str]] = {
            SyscallType.DEVICE_READ: {
                "filesystem": "read",
                "web": "fetch",
                "search": "search",
            },
            SyscallType.DEVICE_WRITE: {
                "filesystem": "write",
                "web": "post",
            },
            SyscallType.DEVICE_EXECUTE: {
                "bash": "execute",
                "search": "search",
            },
        }
        return mappings.get(syscall_type, {}).get(device_name)

    def _failed_syscall(self, syscall: Syscall, error: str) -> SyscallResult:
        """Helper to create failed syscall result."""
        return SyscallResult(syscall_id=syscall.id, status=SyscallStatus.FAILED, error=error)

    def _handle_device_read(self, syscall: Syscall) -> SyscallResult:
        """Handle device read syscalls."""
        raw_device_name = syscall.args.get("device") or syscall.args.get("device_type")
        operation = syscall.args.get("operation") or (
            self._pick_default_operation(raw_device_name, SyscallType.DEVICE_READ)
            if raw_device_name
            else None
        )
        device, operation, device_args, error = self._resolve_device(
            syscall, default_operation=operation
        )
        if error:
            return self._failed_syscall(syscall, error)
        if not operation:
            return self._failed_syscall(
                syscall,
                f"No default read operation for device '{device.device_id}'. "
                "Pass operation explicitly (e.g. operation=read|fetch|search).",
            )
        if not device.supports_operation(operation):
            return self._failed_syscall(
                syscall,
                f"Device '{device.device_id}' does not support operation '{operation}'",
            )
        return device.execute(operation, device_args)

    def _handle_device_write(self, syscall: Syscall) -> SyscallResult:
        """Handle device write syscalls."""
        raw_device_name = syscall.args.get("device") or syscall.args.get("device_type")
        operation = syscall.args.get("operation") or (
            self._pick_default_operation(raw_device_name, SyscallType.DEVICE_WRITE)
            if raw_device_name
            else None
        )
        device, operation, device_args, error = self._resolve_device(
            syscall, default_operation=operation
        )
        if error:
            return self._failed_syscall(syscall, error)
        if not operation:
            return self._failed_syscall(
                syscall,
                f"No default write operation for device '{device.device_id}'. "
                "Pass operation explicitly.",
            )
        if not device.supports_operation(operation):
            return self._failed_syscall(
                syscall,
                f"Device '{device.device_id}' does not support operation '{operation}'",
            )
        return device.execute(operation, device_args)

    def _handle_device_execute(self, syscall: Syscall) -> SyscallResult:
        """Handle device execute syscalls."""
        raw_device_name = syscall.args.get("device") or syscall.args.get("device_type")
        operation = syscall.args.get("operation") or (
            self._pick_default_operation(raw_device_name, SyscallType.DEVICE_EXECUTE)
            if raw_device_name
            else None
        )
        device, operation, device_args, error = self._resolve_device(
            syscall, default_operation=operation
        )
        if error:
            return self._failed_syscall(syscall, error)
        if not operation:
            return self._failed_syscall(
                syscall,
                f"No default execute operation for device '{device.device_id}'. "
                "Pass operation explicitly.",
            )
        if not device.supports_operation(operation):
            return self._failed_syscall(
                syscall,
                f"Device '{device.device_id}' does not support operation '{operation}'",
            )
        return device.execute(operation, device_args)

    def _handle_device_list(self, syscall: Syscall) -> SyscallResult:
        """
        Handle device list syscalls.

        Behavior:
        - No device specified: list all devices and capabilities.
        - Device specified + list-like args: execute device's `list` op if supported.
        - Device specified only: return that device's capabilities.
        """
        args = syscall.args.data
        device_name = args.get("device") or args.get("device_type")

        if not device_name:
            payload = {
                "devices": {
                    name: {
                        "name": device.name,
                        "description": device.description,
                        "capabilities": [cap.name for cap in device.get_capabilities()],
                    }
                    for name, device in self.devices.items()
                },
                "count": len(self.devices),
            }
            return SyscallResult(
                syscall_id=syscall.id,
                status=SyscallStatus.SUCCESS,
                return_value=payload,
            )

        device = self.devices.get(device_name)
        if not device:
            return self._failed_syscall(
                syscall,
                f"Unknown device '{device_name}'. Available: {', '.join(sorted(self.devices.keys()))}",
            )

        # Allow directory-style list calls for devices that support list operation.
        has_list_args = any(key in args for key in ("path", "recursive", "pattern"))
        if (args.get("operation") == "list" or has_list_args) and device.supports_operation("list"):
            exec_args = SyscallArgs(
                data={k: v for k, v in args.items() if k not in ("device", "device_type", "operation")}
            )
            return device.execute("list", exec_args)

        payload = {
            "device": device_name,
            "name": device.name,
            "description": device.description,
            "capabilities": [
                {
                    "name": cap.name,
                    "description": cap.description,
                    "requires_args": cap.requires_args,
                    "optional_args": cap.optional_args,
                }
                for cap in device.get_capabilities()
            ],
        }
        return SyscallResult(
            syscall_id=syscall.id,
            status=SyscallStatus.SUCCESS,
            return_value=payload,
        )

    def _init_scheduler(self) -> None:
        """Initialize the agent scheduler."""
        self.scheduler = Scheduler(
            cycle_timeout=60,  # 60 second timeout per cycle
            max_queue_size=1000
        )
        self.scheduler.register_callbacks(
            run_agent_callback=self._run_agent_cycle_async,
            process_syscalls_callback=self._process_agent_syscalls_async,
            get_agent_callback=self.get_agent,
        )
        logger.info("Scheduler initialized")

    async def _run_agent_cycle_async(self, agent_id: UUID) -> dict[str, Any]:
        """Async wrapper used by scheduler callbacks."""
        return {"syscalls": self._execute_agent_cycle(agent_id)}

    async def _process_agent_syscalls_async(
        self, agent_id: UUID, syscalls: list[Syscall]
    ) -> list[SyscallResult]:
        """Process agent syscalls and feed results back into agent process history."""
        results = [self.process_syscall(syscall) for syscall in syscalls]

        agent_process = self._agent_processes.get(agent_id)
        if agent_process:
            agent_process.process_syscall_results(results)

        # If the agent produced no actions this cycle, mark the task complete.
        if not syscalls:
            self._complete_current_task(agent_id)

        return results

    def _complete_current_task(self, agent_id: UUID) -> None:
        """Complete the currently assigned task for an agent if possible."""
        agent = self._agents.get(agent_id)
        if not agent or not agent.current_task_id:
            return

        task = self.get_task(agent.current_task_id)
        if not task:
            return

        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            return

        task.update_status(TaskStatus.COMPLETED)
        self.state_store.append_event("task_updated", {"task": task.to_dict()})

        agent.complete_task()
        self.state_store.append_event("agent_updated", {"agent": agent.to_dict()})

    def _clear_agent_current_task(self, agent_id: UUID) -> None:
        """Clear current task pointer and set agent back to idle."""
        agent = self._agents.get(agent_id)
        if not agent:
            return
        if not agent.current_task_id:
            return
        agent.current_task_id = None
        agent.status = "idle"
        agent.update_activity()
        self.state_store.append_event("agent_updated", {"agent": agent.to_dict()})

    def _fail_task(self, task: Task, reason: str) -> None:
        """Mark task failed and persist reason in metadata."""
        if task.status not in {TaskStatus.PENDING, TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED}:
            return

        try:
            task.update_status(TaskStatus.FAILED)
        except ValueError:
            # Fallback for unexpected transition state.
            task.status = TaskStatus.FAILED
            task.updated_at = datetime.utcnow()
            task.completed_at = datetime.utcnow()

        task.metadata["failure_reason"] = reason
        self.state_store.append_event("task_updated", {"task": task.to_dict()})

        # Deactivate agent if this task was currently assigned.
        if task.agent_id:
            try:
                self._clear_agent_current_task(UUID(task.agent_id))
            except ValueError:
                logger.warning("Invalid agent id on task %s: %s", task.id, task.agent_id)

    def _finalize_stale_tasks(self) -> None:
        """
        Auto-fail tasks that remain in progress past scheduler timeout.

        This prevents the state store from accumulating permanently in-progress tasks.
        """
        timeout_seconds = self.config.scheduler.default_timeout_seconds
        now = datetime.utcnow()
        state = self.get_state()

        for task in state.tasks.values():
            if task.status != TaskStatus.IN_PROGRESS:
                continue

            age_seconds = (now - task.updated_at).total_seconds()
            if age_seconds <= timeout_seconds:
                continue

            reason = (
                f"Task timed out after {int(age_seconds)}s "
                f"(timeout={timeout_seconds}s)"
            )
            logger.warning("Auto-failing stale task %s: %s", task.id, reason)
            self._fail_task(task, reason)

    def _execute_agent_cycle(self, agent_id: UUID) -> List[Syscall]:
        """
        Execute one reasoning cycle for an agent.

        This is called by the scheduler.

        Args:
            agent_id: ID of agent to execute

        Returns:
            List of syscalls generated by the agent
        """
        agent = self._agents.get(agent_id)
        if not agent:
            logger.error(f"Agent {agent_id} not found")
            return []

        # Get agent process and run reasoning loop
        # Note: AgentProcess is instantiated per cycle to keep state clean
        from gsdbot.agent.agent_process import AgentProcess

        if agent_id not in self._agent_processes:
            self._agent_processes[agent_id] = AgentProcess(agent=agent)

        agent_process = self._agent_processes[agent_id]
        state = self.get_state()
        current_task = state.get_task(agent.current_task_id) if agent.current_task_id else None

        try:
            syscalls = agent_process.reasoning_loop(
                current_task=current_task,
                available_tools=list(self.devices.keys()),
                state_snapshot=state.to_dict(),
            )
            logger.info(f"Agent {agent_id} generated {len(syscalls)} syscalls")
            return syscalls
        except Exception as e:
            logger.error(f"Error in agent {agent_id} reasoning loop: {e}")
            if agent.current_task_id:
                task = self.get_task(agent.current_task_id)
                if task and task.status == TaskStatus.IN_PROGRESS:
                    self._fail_task(task, f"Agent reasoning loop error: {e}")
            return []

    def process_syscall(self, syscall: Syscall) -> SyscallResult:
        """
        Process a syscall through the kernel.

        This is the main entry point for all agent actions.

        Args:
            syscall: The syscall to process

        Returns:
            Result of the syscall
        """
        try:
            state_hash_before = self.get_state().get_state_hash()

            # Route through syscall router (handles permissions, audit, etc.)
            result = self.syscall_router.route(syscall)
            state_hash_after = self.get_state().get_state_hash()

            # Log to audit trail
            self.audit_log.log_syscall(
                agent_id=syscall.agent_id,
                syscall_id=syscall.id,
                syscall_type=syscall.syscall_type,
                args=syscall.args.data,
                result=result.return_value if result.status == SyscallStatus.SUCCESS else None,
                status=result.status,
                duration=result.duration,
                permission_check=result.status != SyscallStatus.DENIED,
                error=result.error,
                state_hash_before=state_hash_before,
                state_hash_after=state_hash_after,
            )

            return result

        except Exception as e:
            logger.error(f"Error processing syscall {syscall.id}: {e}")
            return SyscallResult(
                syscall_id=syscall.id,
                status=SyscallStatus.FAILED,
                error=str(e),
                duration=0.0
            )

    def register_agent(self, agent: Agent) -> None:
        """
        Register an agent with the kernel.

        Args:
            agent: Agent to register
        """
        self._agents[agent.id] = agent
        self.state_store.append_event("agent_added", {"agent": agent.to_dict()})
        self.scheduler.enqueue_agent(agent.id)
        logger.info(f"Registered agent {agent.id}")

    def unregister_agent(self, agent_id: UUID) -> None:
        """
        Unregister an agent from the kernel.

        Args:
            agent_id: ID of agent to unregister
        """
        if agent_id in self._agents:
            del self._agents[agent_id]
            self._agent_processes.pop(agent_id, None)
            self.state_store.append_event("agent_removed", {"agent_id": str(agent_id)})
            self.scheduler.kill_agent(agent_id, reason="unregistered")
            logger.info(f"Unregistered agent {agent_id}")

    def create_task(
        self,
        title: str,
        description: str,
        agent_id: Optional[UUID] = None,
    ) -> Task:
        """
        Create a task and persist it to state.

        Args:
            title: Task title
            description: Task description
            agent_id: Optional assigned agent ID

        Returns:
            Created task
        """
        task = self.task_tree.propose_task(
            title=title,
            description=description,
            agent_id=str(agent_id) if agent_id else None,
        )
        self.state_store.append_event("task_added", {"task": task.to_dict()})
        return task

    def submit_task(
        self,
        title: str,
        description: Optional[str] = None,
        agent_name: str = "tui-agent",
        role: str = "general",
        model_name: str = "ollama/llama3.1",
    ) -> tuple[Agent, Task]:
        """
        Create/register an agent, create a task, and mark it in-progress.

        Returns:
            Tuple of (agent, task)
        """
        agent = Agent(
            name=agent_name,
            role=role,
            config=AgentConfig(model_name=model_name),
        )
        self.register_agent(agent)

        task = self.create_task(
            title=title,
            description=description or title,
            agent_id=agent.id,
        )

        agent.assign_task(task.id)
        self.state_store.append_event("agent_updated", {"agent": agent.to_dict()})

        task.update_status(TaskStatus.IN_PROGRESS)
        self.state_store.append_event("task_updated", {"task": task.to_dict()})

        return agent, task

    def start(self) -> None:
        """Start the kernel main loop."""
        if self._running:
            logger.warning("Kernel already running")
            return

        self._running = True
        logger.info("Starting GSDBot Kernel")

        # Main event loop
        while self._running:
            try:
                # Run one scheduler cycle
                cycle = asyncio.run(self.scheduler.run_cycle())
                self._finalize_stale_tasks()
                if cycle.get("status") in {"idle", "paused"}:
                    time.sleep(0.05)

            except KeyboardInterrupt:
                logger.info("Received interrupt, shutting down...")
                self.stop()
                break

            except Exception as e:
                logger.error(f"Error in kernel main loop: {e}")
                # Continue running unless critical error
                if self.config.debug_mode:
                    raise

    def stop(self) -> None:
        """Stop the kernel gracefully."""
        if not self._running:
            return

        logger.info("Stopping GSDBot Kernel")
        self._running = False

        # Stop scheduler
        self.scheduler.pause_scheduling()

        # Create final snapshot
        self.state_store.create_snapshot(label="shutdown")

        logger.info("GSDBot Kernel stopped")

    def is_running(self) -> bool:
        """Return whether kernel main loop is currently running."""
        return self._running

    def get_state(self) -> SystemState:
        """
        Get current system state.

        Returns:
            Current SystemState
        """
        return self.state_store.get_current_state()

    def get_task(self, task_id: UUID) -> Optional[Task]:
        """
        Get a task by ID.

        Args:
            task_id: Task ID

        Returns:
            Task if found, None otherwise
        """
        state = self.get_state()
        return state.tasks.get(task_id)

    def get_agent(self, agent_id: UUID) -> Optional[Agent]:
        """
        Get an agent by ID.

        Args:
            agent_id: Agent ID

        Returns:
            Agent if found, None otherwise
        """
        return self._agents.get(agent_id)

    def get_statistics(self) -> Dict[str, Any]:
        """
        Get kernel statistics.

        Returns:
            Dictionary of statistics
        """
        state = self.get_state()
        scheduler_stats = self.scheduler.get_stats()
        audit_stats = self.audit_log.get_statistics()

        return {
            "kernel": {
                "running": self._running,
                "agents_registered": len(self._agents),
                "storage_path": str(self.storage_path),
            },
            "state": {
                "version": state.version,
                "agents": len(state.agents),
                "tasks": len(state.tasks),
                "pending_tasks": len(state.pending_tasks),
                "active_tasks": sum(
                    1 for task in state.tasks.values() if task.status == TaskStatus.IN_PROGRESS
                ),
                "completed_tasks": len(state.completed_tasks),
            },
            "scheduler": scheduler_stats,
            "audit": audit_stats,
        }

    def __repr__(self) -> str:
        return f"<Kernel(agents={len(self._agents)}, running={self._running})>"
