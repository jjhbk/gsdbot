"""
GSDBot CLI - Main entry point for the GSDBot system.

This module provides a command-line interface for:
- Initializing the kernel and workspace
- Running agents with tasks
- Injecting syscalls for testing
- Launching the TUI
- Replaying sessions from audit logs
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import UUID, uuid4

from gsdbot.config.kernel_config import KernelConfig
from gsdbot.kernel.core import Kernel
from gsdbot.models.syscall import Syscall, SyscallType, SyscallArgs


def setup_logging(level: str = "INFO") -> None:
    """
    Setup logging configuration.

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    """
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )


def cmd_init(args: argparse.Namespace) -> int:
    """
    Initialize GSDBot kernel and workspace.

    Creates the necessary directories and configuration files
    for running GSDBot.

    Args:
        args: Command arguments

    Returns:
        Exit code (0 = success)
    """
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    storage_path = Path(args.path).expanduser().resolve()

    logger.info(f"Initializing GSDBot at {storage_path}")

    # Create directory structure
    storage_path.mkdir(parents=True, exist_ok=True)
    (storage_path / "state").mkdir(exist_ok=True)
    (storage_path / "audit").mkdir(exist_ok=True)
    (storage_path / "config").mkdir(exist_ok=True)

    # Create default kernel config
    config_file = storage_path / "config" / "kernel_config.json"
    if not config_file.exists() or args.force:
        kernel_config = KernelConfig()
        with open(config_file, "w") as f:
            json.dump({
                "state_store": {
                    "snapshot_interval_seconds": kernel_config.state_store.snapshot_interval_seconds,
                    "max_snapshots": kernel_config.state_store.max_snapshots,
                    "enable_compression": kernel_config.state_store.enable_compression,
                },
                "audit": {
                    "enabled": kernel_config.audit.enabled,
                    "retention_days": kernel_config.audit.retention_days,
                    "log_syscalls": kernel_config.audit.log_syscalls,
                    "log_state_changes": kernel_config.audit.log_state_changes,
                },
                "scheduler": {
                    "max_concurrent_agents": kernel_config.scheduler.max_concurrent_agents,
                    "default_timeout_seconds": kernel_config.scheduler.default_timeout_seconds,
                    "loop_detection_threshold": kernel_config.scheduler.loop_detection_threshold,
                },
                "debug_mode": False,
                "log_level": "INFO",
            }, f, indent=2)
        logger.info(f"Created kernel config at {config_file}")
    else:
        logger.info(f"Kernel config already exists at {config_file}")

    # Initialize kernel to create initial state
    try:
        kernel = Kernel(
            config=KernelConfig(),
            storage_path=storage_path
        )
        logger.info("Kernel initialized successfully")

        # Create initial snapshot
        kernel.state_store.create_snapshot(label="initial")
        logger.info("Created initial state snapshot")

        print(f"✓ GSDBot initialized at {storage_path}")
        print(f"  - State directory: {storage_path / 'state'}")
        print(f"  - Audit directory: {storage_path / 'audit'}")
        print(f"  - Config directory: {storage_path / 'config'}")

        return 0

    except Exception as e:
        logger.error(f"Failed to initialize kernel: {e}")
        print(f"✗ Initialization failed: {e}", file=sys.stderr)
        return 1


def cmd_syscall(args: argparse.Namespace) -> int:
    """
    Inject a syscall for testing.

    Allows manual syscall injection to test kernel behavior.

    Args:
        args: Command arguments

    Returns:
        Exit code (0 = success)
    """
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    storage_path = Path(args.path).expanduser().resolve()

    if not storage_path.exists():
        print(f"✗ GSDBot not initialized at {storage_path}", file=sys.stderr)
        print("  Run 'gsdbot init' first", file=sys.stderr)
        return 1

    try:
        # Parse syscall arguments
        syscall_args = {}
        if args.args:
            try:
                syscall_args = json.loads(args.args)
            except json.JSONDecodeError:
                # Try to parse as key=value pairs
                for arg in args.args.split():
                    if "=" in arg:
                        key, value = arg.split("=", 1)
                        syscall_args[key] = value

        # Parse agent ID
        agent_id = UUID(args.agent_id) if args.agent_id else uuid4()

        # Create syscall
        syscall = Syscall(
            syscall_type=SyscallType(args.type),
            agent_id=agent_id,
            args=SyscallArgs(data=syscall_args),
        )

        logger.info(f"Injecting syscall: {syscall.syscall_type.value}")

        # Initialize kernel
        kernel = Kernel(
            config=KernelConfig(),
            storage_path=storage_path
        )

        # Process syscall
        result = kernel.process_syscall(syscall)

        # Display result
        print(f"Syscall ID: {syscall.id}")
        print(f"Status: {result.status.value}")

        if result.is_success():
            print(f"Result: {result.return_value}")
        else:
            print(f"Error: {result.error}", file=sys.stderr)

        print(f"Duration: {result.duration:.3f}s")

        return 0 if result.is_success() else 1

    except Exception as e:
        logger.error(f"Failed to process syscall: {e}")
        print(f"✗ Syscall failed: {e}", file=sys.stderr)
        return 1


def cmd_agent_run(args: argparse.Namespace) -> int:
    """
    Run an agent with a task.

    Creates and runs an agent to execute a specified task.

    Args:
        args: Command arguments

    Returns:
        Exit code (0 = success)
    """
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    storage_path = Path(args.path).expanduser().resolve()

    if not storage_path.exists():
        print(f"✗ GSDBot not initialized at {storage_path}", file=sys.stderr)
        print("  Run 'gsdbot init' first", file=sys.stderr)
        return 1

    try:
        # Initialize kernel
        logger.info("Initializing kernel...")
        kernel = Kernel(
            config=KernelConfig(),
            storage_path=storage_path
        )

        # Create task through kernel so state/audit stay consistent.
        agent, task = kernel.submit_task(
            title=args.task,
            description=args.description or args.task,
            agent_name=args.name or "agent",
            role=args.role or "general",
            model_name=args.model,
        )

        # Apply runtime overrides not covered by submit_task defaults.
        agent.config.temperature = args.temperature
        agent.config.max_tokens = args.max_tokens
        agent.config.max_iterations = args.max_iterations

        print(f"✓ Running agent '{agent.name}' with task: {task.title}")
        print(f"  Agent ID: {agent.id}")
        print(f"  Task ID: {task.id}")
        print(f"  Model: {agent.config.model_name}")

        if args.detach:
            print(f"\nAgent running in background.")
            print(f"View logs: tail -f {storage_path / 'audit' / 'session_*.jsonl'}")
            return 0

        # Run kernel in foreground
        print("\nStarting kernel (press Ctrl+C to stop)...\n")
        kernel.start()

        return 0

    except KeyboardInterrupt:
        print("\n\nStopping...")
        return 0

    except Exception as e:
        logger.error(f"Failed to run agent: {e}")
        print(f"✗ Agent execution failed: {e}", file=sys.stderr)
        return 1


def cmd_tui(args: argparse.Namespace) -> int:
    """
    Launch the interactive TUI.

    Starts the Textual-based terminal user interface for GSDBot.

    Args:
        args: Command arguments

    Returns:
        Exit code (0 = success)
    """
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    storage_path = Path(args.path).expanduser().resolve()

    if not storage_path.exists():
        print(f"✗ GSDBot not initialized at {storage_path}", file=sys.stderr)
        print("  Run 'gsdbot init' first", file=sys.stderr)
        return 1

    try:
        # Import TUI app (lazy import to avoid loading textual if not needed)
        from gsdbot.tui.app import GSDBotTUI

        logger.info("Launching TUI...")

        # Create and run TUI app
        app = GSDBotTUI(storage_path=storage_path, default_model=args.model)
        app.run()

        return 0

    except ImportError as e:
        logger.error(f"TUI dependencies not available: {e}")
        print(f"✗ TUI not available: {e}", file=sys.stderr)
        print("  Install TUI dependencies: pip install textual", file=sys.stderr)
        return 1

    except Exception as e:
        logger.error(f"TUI failed: {e}")
        print(f"✗ TUI error: {e}", file=sys.stderr)
        return 1


def cmd_replay(args: argparse.Namespace) -> int:
    """
    Replay a session from audit logs.

    Reconstructs and replays a session for debugging and analysis.

    Args:
        args: Command arguments

    Returns:
        Exit code (0 = success)
    """
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    session_file = Path(args.session_file).expanduser().resolve()

    if not session_file.exists():
        print(f"✗ Session file not found: {session_file}", file=sys.stderr)
        return 1

    try:
        # Import replay module
        from gsdbot.scripts.replay_session import SessionReplayer

        logger.info(f"Loading session from {session_file}")

        # Create replayer
        replayer = SessionReplayer(session_file)

        # Load session
        entry_count = replayer.load_session()
        print(f"✓ Loaded {entry_count} audit entries")

        # Display session info
        info = replayer.get_session_info()
        print(f"\nSession Information:")
        print(f"  Duration: {info['duration']}")
        print(f"  Unique agents: {info['unique_agents']}")
        print(f"  Total syscalls: {info['total_syscalls']}")
        print(f"  Success: {info['success_count']}")
        print(f"  Failed: {info['failed_count']}")
        print(f"  Denied: {info['denied_count']}")

        if args.interactive:
            # Interactive replay
            print("\nStarting interactive replay...")
            replayer.interactive_replay()
        elif args.step is not None:
            # Jump to specific step
            replayer.replay_to_step(args.step)
        else:
            # Full replay
            print("\nReplaying session...")
            replayer.replay_all(speed=args.speed)

        return 0

    except Exception as e:
        logger.error(f"Replay failed: {e}")
        print(f"✗ Replay error: {e}", file=sys.stderr)
        return 1


def main() -> int:
    """
    Main CLI entry point.

    Returns:
        Exit code
    """
    parser = argparse.ArgumentParser(
        prog="gsdbot",
        description="GSDBot - A kernel-based operating system for AI agents",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Global options
    parser.add_argument(
        "--path",
        default="~/.gsdbot",
        help="Path to GSDBot storage (default: ~/.gsdbot)"
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)"
    )
    parser.add_argument(
        "--version",
        action="version",
        version="GSDBot 0.1.0"
    )

    # Subcommands
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Init command
    init_parser = subparsers.add_parser(
        "init",
        help="Initialize GSDBot kernel and workspace"
    )
    init_parser.add_argument(
        "--force",
        action="store_true",
        help="Force overwrite existing configuration"
    )

    # Syscall command
    syscall_parser = subparsers.add_parser(
        "syscall",
        help="Inject a syscall for testing"
    )
    syscall_parser.add_argument(
        "type",
        help="Syscall type (e.g., task_create, device_read)"
    )
    syscall_parser.add_argument(
        "--args",
        help="Syscall arguments as JSON or key=value pairs"
    )
    syscall_parser.add_argument(
        "--agent-id",
        help="Agent ID (generates random if not specified)"
    )

    # Agent run command
    agent_parser = subparsers.add_parser(
        "agent",
        help="Agent management commands"
    )
    agent_subparsers = agent_parser.add_subparsers(dest="agent_command")

    run_parser = agent_subparsers.add_parser(
        "run",
        help="Run an agent with a task"
    )
    run_parser.add_argument(
        "task",
        help="Task description for the agent"
    )
    run_parser.add_argument(
        "--name",
        help="Agent name (default: agent)"
    )
    run_parser.add_argument(
        "--role",
        help="Agent role (default: general)"
    )
    run_parser.add_argument(
        "--description",
        help="Detailed task description"
    )
    run_parser.add_argument(
        "--model",
        default="ollama/llama3.1",
        help="LLM model to use (default: ollama/llama3.1)"
    )
    run_parser.add_argument(
        "--temperature",
        type=float,
        default=0.7,
        help="Temperature for LLM (default: 0.7)"
    )
    run_parser.add_argument(
        "--max-tokens",
        type=int,
        default=4096,
        help="Max tokens for LLM response (default: 4096)"
    )
    run_parser.add_argument(
        "--max-iterations",
        type=int,
        default=10,
        help="Max reasoning iterations (default: 10)"
    )
    run_parser.add_argument(
        "--detach",
        action="store_true",
        help="Run agent in background"
    )

    # TUI command
    tui_parser = subparsers.add_parser(
        "tui",
        help="Launch interactive TUI"
    )
    tui_parser.add_argument(
        "--model",
        default="ollama/llama3.1",
        help="Default model prefilled in TUI task input (default: ollama/llama3.1)",
    )

    # Replay command
    replay_parser = subparsers.add_parser(
        "replay",
        help="Replay session from audit logs"
    )
    replay_parser.add_argument(
        "session_file",
        help="Path to session audit file (.jsonl)"
    )
    replay_parser.add_argument(
        "--interactive",
        action="store_true",
        help="Interactive replay with step controls"
    )
    replay_parser.add_argument(
        "--step",
        type=int,
        help="Jump to specific step number"
    )
    replay_parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="Replay speed multiplier (default: 1.0)"
    )

    # Parse arguments
    args = parser.parse_args()

    # Execute command
    if not args.command:
        parser.print_help()
        return 0

    if args.command == "init":
        return cmd_init(args)
    elif args.command == "syscall":
        return cmd_syscall(args)
    elif args.command == "agent":
        if args.agent_command == "run":
            return cmd_agent_run(args)
        else:
            agent_parser.print_help()
            return 0
    elif args.command == "tui":
        return cmd_tui(args)
    elif args.command == "replay":
        return cmd_replay(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
