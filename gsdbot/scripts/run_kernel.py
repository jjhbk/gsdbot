#!/usr/bin/env python3
"""
Kernel Runner Script

This script provides a standalone way to run the GSDBot kernel with
various configuration options and agent setup.
"""

import argparse
import json
import logging
import signal
import sys
from pathlib import Path
from typing import Optional
from uuid import UUID

# Add parent directory to path if needed
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from gsdbot.config.kernel_config import KernelConfig, StateStoreConfig, AuditConfig, SchedulerConfig
from gsdbot.kernel.core import Kernel
from gsdbot.models.agent import Agent, AgentConfig
from gsdbot.models.task import Task, TaskStatus


class KernelRunner:
    """
    Manages kernel lifecycle and agent execution.
    """

    def __init__(
        self,
        storage_path: Path,
        kernel_config: Optional[KernelConfig] = None,
        debug: bool = False
    ):
        """
        Initialize kernel runner.

        Args:
            storage_path: Path for kernel storage
            kernel_config: Kernel configuration (uses defaults if None)
            debug: Enable debug mode
        """
        self.storage_path = storage_path
        self.kernel_config = kernel_config or KernelConfig()
        self.debug = debug
        self.kernel: Optional[Kernel] = None
        self.logger = logging.getLogger(__name__)

        # Setup signal handlers
        signal.signal(signal.SIGINT, self._handle_interrupt)
        signal.signal(signal.SIGTERM, self._handle_terminate)

    def _handle_interrupt(self, signum, frame):
        """Handle interrupt signal (Ctrl+C)."""
        self.logger.info("Received interrupt signal")
        self.stop()
        sys.exit(0)

    def _handle_terminate(self, signum, frame):
        """Handle terminate signal."""
        self.logger.info("Received terminate signal")
        self.stop()
        sys.exit(0)

    def start(self) -> None:
        """
        Start the kernel.

        Initializes all subsystems and begins the main event loop.
        """
        self.logger.info("Starting GSDBot Kernel Runner")

        try:
            # Initialize kernel
            self.kernel = Kernel(
                config=self.kernel_config,
                storage_path=self.storage_path
            )

            # Display startup information
            stats = self.kernel.get_statistics()
            self.logger.info(f"Kernel initialized with {stats['kernel']['agents_registered']} agents")
            self.logger.info(f"Storage path: {stats['kernel']['storage_path']}")

            # Start kernel main loop
            self.kernel.start()

        except Exception as e:
            self.logger.error(f"Failed to start kernel: {e}")
            if self.debug:
                raise
            sys.exit(1)

    def stop(self) -> None:
        """
        Stop the kernel gracefully.
        """
        if self.kernel:
            self.logger.info("Stopping kernel...")
            self.kernel.stop()

            # Display final statistics
            stats = self.kernel.get_statistics()
            self.logger.info("Final Statistics:")
            self.logger.info(f"  Total tasks: {stats['state']['tasks']}")
            self.logger.info(f"  Completed: {stats['state']['completed_tasks']}")
            self.logger.info(f"  Audit entries: {stats['audit']['total_entries']}")

    def add_agent(
        self,
        name: str,
        role: str,
        agent_config: Optional[AgentConfig] = None
    ) -> Agent:
        """
        Add an agent to the kernel.

        Args:
            name: Agent name
            role: Agent role
            agent_config: Agent configuration (uses defaults if None)

        Returns:
            Created Agent instance
        """
        if not self.kernel:
            raise RuntimeError("Kernel not initialized")

        config = agent_config or AgentConfig()

        agent = Agent(
            name=name,
            role=role,
            config=config
        )

        self.kernel.register_agent(agent)
        self.logger.info(f"Registered agent: {name} (ID: {agent.id})")

        return agent

    def add_task(
        self,
        title: str,
        description: str,
        agent_id: UUID,
        priority: int = 5
    ) -> Task:
        """
        Add a task for an agent.

        Args:
            title: Task title
            description: Task description
            agent_id: ID of agent to assign task to
            priority: Task priority (0-10)

        Returns:
            Created Task instance
        """
        if not self.kernel:
            raise RuntimeError("Kernel not initialized")

        task = Task(
            title=title,
            description=description,
            agent_id=agent_id,
            priority=priority,
            status=TaskStatus.PENDING
        )

        # Get agent and assign task
        agent = self.kernel.get_agent(agent_id)
        if agent:
            agent.assign_task(task.id)
            self.logger.info(f"Assigned task '{title}' to agent {agent.name}")
        else:
            self.logger.warning(f"Agent {agent_id} not found")

        return task

    def load_config_from_file(self, config_path: Path) -> KernelConfig:
        """
        Load kernel configuration from JSON file.

        Args:
            config_path: Path to config file

        Returns:
            KernelConfig instance
        """
        self.logger.info(f"Loading config from {config_path}")

        with open(config_path, "r") as f:
            config_data = json.load(f)

        # Build config from data
        state_store_config = StateStoreConfig(
            path=Path(config_data.get("state_store", {}).get("path", "~/.gsdbot/state")),
            snapshot_interval_seconds=config_data.get("state_store", {}).get("snapshot_interval_seconds", 300),
            max_snapshots=config_data.get("state_store", {}).get("max_snapshots", 10),
            enable_compression=config_data.get("state_store", {}).get("enable_compression", True),
        )

        audit_config = AuditConfig(
            enabled=config_data.get("audit", {}).get("enabled", True),
            path=Path(config_data.get("audit", {}).get("path", "~/.gsdbot/audit")),
            retention_days=config_data.get("audit", {}).get("retention_days", 90),
            log_syscalls=config_data.get("audit", {}).get("log_syscalls", True),
            log_state_changes=config_data.get("audit", {}).get("log_state_changes", True),
            log_permission_checks=config_data.get("audit", {}).get("log_permission_checks", True),
        )

        scheduler_config = SchedulerConfig(
            max_concurrent_agents=config_data.get("scheduler", {}).get("max_concurrent_agents", 5),
            default_timeout_seconds=config_data.get("scheduler", {}).get("default_timeout_seconds", 300),
            max_timeout_seconds=config_data.get("scheduler", {}).get("max_timeout_seconds", 3600),
            enable_loop_detection=config_data.get("scheduler", {}).get("enable_loop_detection", True),
            loop_detection_threshold=config_data.get("scheduler", {}).get("loop_detection_threshold", 100),
            enable_resource_limits=config_data.get("scheduler", {}).get("enable_resource_limits", True),
        )

        kernel_config = KernelConfig(
            state_store=state_store_config,
            audit=audit_config,
            scheduler=scheduler_config,
            debug_mode=config_data.get("debug_mode", False),
            log_level=config_data.get("log_level", "INFO"),
        )

        return kernel_config


def main():
    """
    Main entry point for kernel runner.
    """
    parser = argparse.ArgumentParser(
        description="Run GSDBot Kernel",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--storage-path",
        type=Path,
        default=Path.home() / ".gsdbot",
        help="Path for kernel storage (default: ~/.gsdbot)"
    )

    parser.add_argument(
        "--config",
        type=Path,
        help="Path to kernel configuration file (JSON)"
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug mode"
    )

    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)"
    )

    parser.add_argument(
        "--max-agents",
        type=int,
        help="Maximum concurrent agents"
    )

    parser.add_argument(
        "--snapshot-interval",
        type=int,
        help="State snapshot interval in seconds"
    )

    parser.add_argument(
        "--agent-config",
        type=Path,
        help="Path to agent configuration file (JSON)"
    )

    args = parser.parse_args()

    # Setup logging
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    logger = logging.getLogger(__name__)

    # Load kernel config
    if args.config:
        runner = KernelRunner(
            storage_path=args.storage_path,
            debug=args.debug
        )
        kernel_config = runner.load_config_from_file(args.config)
    else:
        # Use default config with CLI overrides
        kernel_config = KernelConfig()

        if args.max_agents:
            kernel_config.scheduler.max_concurrent_agents = args.max_agents

        if args.snapshot_interval:
            kernel_config.state_store.snapshot_interval_seconds = args.snapshot_interval

        if args.debug:
            kernel_config.debug_mode = True
            kernel_config.log_level = "DEBUG"

    # Create runner
    runner = KernelRunner(
        storage_path=args.storage_path,
        kernel_config=kernel_config,
        debug=args.debug
    )

    # Load agents if config provided
    if args.agent_config:
        logger.info(f"Loading agents from {args.agent_config}")
        with open(args.agent_config, "r") as f:
            agent_configs = json.load(f)

        for agent_cfg in agent_configs.get("agents", []):
            agent_config = AgentConfig(
                model_name=agent_cfg.get("model_name", "ollama/llama3.1"),
                temperature=agent_cfg.get("temperature", 0.7),
                max_tokens=agent_cfg.get("max_tokens", 4096),
                max_iterations=agent_cfg.get("max_iterations", 10),
            )

            agent = runner.add_agent(
                name=agent_cfg["name"],
                role=agent_cfg.get("role", "general"),
                agent_config=agent_config
            )

            # Add tasks for this agent
            for task_cfg in agent_cfg.get("tasks", []):
                runner.add_task(
                    title=task_cfg["title"],
                    description=task_cfg.get("description", task_cfg["title"]),
                    agent_id=agent.id,
                    priority=task_cfg.get("priority", 5)
                )

    # Start kernel
    try:
        runner.start()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        runner.stop()
    except Exception as e:
        logger.error(f"Kernel error: {e}")
        if args.debug:
            raise
        sys.exit(1)


if __name__ == "__main__":
    main()
