#!/usr/bin/env python3
"""
Session Replay Script

This script enables replaying GSDBot sessions from audit logs with
time-travel debugging capabilities. It can replay sessions step-by-step,
jump to specific points, and display detailed state information.
"""

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from uuid import UUID

# Add parent directory to path if needed
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from gsdbot.kernel.audit import AuditLog, SessionReplayFrame
from gsdbot.models.audit import AuditEntry
from gsdbot.models.syscall import SyscallStatus, SyscallType


class SessionReplayer:
    """
    Replays GSDBot sessions from audit logs.

    Supports:
    - Full replay with configurable speed
    - Interactive step-by-step replay
    - Time-travel to specific points
    - Detailed inspection of each operation
    """

    def __init__(self, session_file: Path):
        """
        Initialize session replayer.

        Args:
            session_file: Path to session audit file (.jsonl)
        """
        self.session_file = session_file
        self.audit_log = AuditLog(log_directory=session_file.parent)
        self.frames: List[SessionReplayFrame] = []
        self.current_frame: int = 0
        self.logger = logging.getLogger(__name__)

    def load_session(self) -> int:
        """
        Load session from audit file.

        Returns:
            Number of entries loaded
        """
        self.logger.info(f"Loading session from {self.session_file}")

        try:
            entry_count = self.audit_log.load_session(self.session_file)
            self.logger.info(f"Loaded {entry_count} audit entries")

            # Build replay frames
            self.frames = self.audit_log.replay_session()
            self.logger.info(f"Built {len(self.frames)} replay frames")

            return entry_count

        except Exception as e:
            self.logger.error(f"Failed to load session: {e}")
            raise

    def get_session_info(self) -> Dict[str, any]:
        """
        Get information about the loaded session.

        Returns:
            Dictionary with session metadata
        """
        if not self.frames:
            return {
                "total_frames": 0,
                "duration": "0s",
                "unique_agents": 0,
                "total_syscalls": 0,
                "success_count": 0,
                "failed_count": 0,
                "denied_count": 0,
            }

        # Calculate statistics
        first_frame = self.frames[0]
        last_frame = self.frames[-1]
        duration = (last_frame.timestamp - first_frame.timestamp).total_seconds()

        unique_agents = len(set(f.audit_entry.agent_id for f in self.frames))

        success_count = sum(
            1 for f in self.frames
            if f.audit_entry.status == SyscallStatus.SUCCESS
        )
        failed_count = sum(
            1 for f in self.frames
            if f.audit_entry.status == SyscallStatus.FAILED
        )
        denied_count = sum(
            1 for f in self.frames
            if f.audit_entry.was_denied()
        )

        return {
            "total_frames": len(self.frames),
            "duration": f"{duration:.2f}s",
            "unique_agents": unique_agents,
            "total_syscalls": len(self.frames),
            "success_count": success_count,
            "failed_count": failed_count,
            "denied_count": denied_count,
            "start_time": first_frame.timestamp.isoformat(),
            "end_time": last_frame.timestamp.isoformat(),
        }

    def replay_all(self, speed: float = 1.0) -> None:
        """
        Replay entire session with timing.

        Args:
            speed: Speed multiplier (1.0 = real-time, 2.0 = 2x speed, etc.)
        """
        if not self.frames:
            print("No frames to replay")
            return

        print(f"Replaying {len(self.frames)} frames at {speed}x speed\n")

        prev_timestamp = self.frames[0].timestamp

        for frame in self.frames:
            # Calculate delay based on timestamp difference
            if speed > 0:
                time_diff = (frame.timestamp - prev_timestamp).total_seconds()
                delay = time_diff / speed
                if delay > 0:
                    time.sleep(min(delay, 5.0))  # Cap at 5 seconds

            # Display frame
            self._display_frame(frame)

            prev_timestamp = frame.timestamp

        print(f"\n✓ Replay complete")

    def interactive_replay(self) -> None:
        """
        Interactive replay with step controls.

        Allows user to step forward/backward, jump to specific frames,
        and inspect details.
        """
        if not self.frames:
            print("No frames to replay")
            return

        self.current_frame = 0

        print("Interactive Replay Mode")
        print("Commands: [n]ext, [p]revious, [j]ump N, [i]nfo, [q]uit\n")

        while True:
            # Display current frame
            frame = self.frames[self.current_frame]
            print(f"\n=== Frame {self.current_frame + 1}/{len(self.frames)} ===")
            self._display_frame(frame, detailed=True)

            # Get user input
            try:
                cmd = input("\n> ").strip().lower()

                if cmd in ["n", "next", ""]:
                    self.current_frame = min(self.current_frame + 1, len(self.frames) - 1)

                elif cmd in ["p", "prev", "previous"]:
                    self.current_frame = max(self.current_frame - 1, 0)

                elif cmd.startswith("j") or cmd.startswith("jump"):
                    # Parse jump target
                    parts = cmd.split()
                    if len(parts) >= 2:
                        try:
                            target = int(parts[1]) - 1  # Convert to 0-indexed
                            if 0 <= target < len(self.frames):
                                self.current_frame = target
                            else:
                                print(f"Invalid frame number (1-{len(self.frames)})")
                        except ValueError:
                            print("Invalid frame number")
                    else:
                        print("Usage: jump N")

                elif cmd in ["i", "info"]:
                    self._display_frame_details(frame)

                elif cmd in ["q", "quit", "exit"]:
                    break

                else:
                    print("Unknown command")

            except (KeyboardInterrupt, EOFError):
                break

        print("\n✓ Interactive replay ended")

    def replay_to_step(self, step: int) -> None:
        """
        Replay up to a specific step.

        Args:
            step: Frame number to replay to (1-indexed)
        """
        if not self.frames:
            print("No frames to replay")
            return

        if step < 1 or step > len(self.frames):
            print(f"Invalid step number (1-{len(self.frames)})")
            return

        print(f"Replaying to step {step}/{len(self.frames)}\n")

        for i in range(step):
            frame = self.frames[i]
            self._display_frame(frame)

        print(f"\n✓ Replayed to step {step}")

    def _display_frame(self, frame: SessionReplayFrame, detailed: bool = False) -> None:
        """
        Display a replay frame.

        Args:
            frame: Frame to display
            detailed: Show detailed information
        """
        entry = frame.audit_entry

        # Format timestamp
        timestamp = frame.timestamp.strftime("%H:%M:%S.%f")[:-3]

        # Format agent ID (short form)
        agent_id = str(entry.agent_id)[:8]

        # Format syscall type
        syscall = entry.syscall_type.value

        # Format status with color codes (for terminal)
        if entry.status == SyscallStatus.SUCCESS:
            status = "✓ SUCCESS"
        elif entry.status == SyscallStatus.FAILED:
            status = "✗ FAILED"
        elif entry.status == SyscallStatus.DENIED:
            status = "⊘ DENIED"
        else:
            status = f"  {entry.status.value.upper()}"

        # Basic frame display
        print(f"[{timestamp}] {agent_id} | {syscall:<20} | {status}")

        if detailed:
            # Show arguments
            if entry.args:
                print(f"  Args: {json.dumps(entry.args, indent=2)}")

            # Show result or error
            if entry.result:
                print(f"  Result: {entry.result}")
            elif entry.error:
                print(f"  Error: {entry.error}")

            # Show duration
            print(f"  Duration: {entry.duration:.3f}s")

            # Show state change
            if entry.had_state_change():
                print(f"  State changed: {entry.state_hash_before[:8]} → {entry.state_hash_after[:8]}")

    def _display_frame_details(self, frame: SessionReplayFrame) -> None:
        """
        Display detailed information about a frame.

        Args:
            frame: Frame to inspect
        """
        entry = frame.audit_entry

        print("\n--- Frame Details ---")
        print(f"Sequence: {frame.sequence}")
        print(f"Timestamp: {frame.timestamp.isoformat()}")
        print(f"Description: {frame.description}")
        print(f"\nSyscall ID: {entry.syscall_id}")
        print(f"Agent ID: {entry.agent_id}")
        print(f"Type: {entry.syscall_type.value}")
        print(f"Status: {entry.status.value}")

        print(f"\nArguments:")
        print(json.dumps(entry.args, indent=2))

        if entry.result:
            print(f"\nResult:")
            print(json.dumps(entry.result, indent=2) if isinstance(entry.result, dict) else entry.result)

        if entry.error:
            print(f"\nError: {entry.error}")

        print(f"\nDuration: {entry.duration:.3f}s")
        print(f"Permission Check: {'PASSED' if entry.permission_check else 'FAILED'}")

        if entry.state_hash_before:
            print(f"\nState Hash Before: {entry.state_hash_before}")
        if entry.state_hash_after:
            print(f"State Hash After: {entry.state_hash_after}")

        if entry.metadata:
            print(f"\nMetadata:")
            print(json.dumps(entry.metadata, indent=2))

    def export_summary(self, output_path: Path) -> None:
        """
        Export replay summary to JSON file.

        Args:
            output_path: Path for output file
        """
        summary = {
            "session_info": self.get_session_info(),
            "frames": [
                {
                    "sequence": f.sequence,
                    "timestamp": f.timestamp.isoformat(),
                    "description": f.description,
                    "agent_id": str(f.audit_entry.agent_id),
                    "syscall_type": f.audit_entry.syscall_type.value,
                    "status": f.audit_entry.status.value,
                    "duration": f.audit_entry.duration,
                }
                for f in self.frames
            ]
        }

        with open(output_path, "w") as f:
            json.dump(summary, f, indent=2)

        print(f"✓ Exported summary to {output_path}")


def main():
    """
    Main entry point for session replay script.
    """
    parser = argparse.ArgumentParser(
        description="Replay GSDBot sessions from audit logs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "session_file",
        type=Path,
        help="Path to session audit file (.jsonl)"
    )

    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Interactive replay with step controls"
    )

    parser.add_argument(
        "--step",
        type=int,
        help="Replay up to specific step number"
    )

    parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="Replay speed multiplier (default: 1.0, 0 = no delay)"
    )

    parser.add_argument(
        "--export",
        type=Path,
        help="Export replay summary to JSON file"
    )

    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)"
    )

    args = parser.parse_args()

    # Setup logging
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Check if session file exists
    if not args.session_file.exists():
        print(f"✗ Session file not found: {args.session_file}", file=sys.stderr)
        return 1

    try:
        # Create replayer
        replayer = SessionReplayer(args.session_file)

        # Load session
        entry_count = replayer.load_session()
        print(f"✓ Loaded {entry_count} audit entries\n")

        # Display session info
        info = replayer.get_session_info()
        print("Session Information:")
        print(f"  Total frames: {info['total_frames']}")
        print(f"  Duration: {info['duration']}")
        print(f"  Unique agents: {info['unique_agents']}")
        print(f"  Success: {info['success_count']}")
        print(f"  Failed: {info['failed_count']}")
        print(f"  Denied: {info['denied_count']}")
        print(f"  Start: {info['start_time']}")
        print(f"  End: {info['end_time']}")

        # Execute replay mode
        if args.interactive:
            replayer.interactive_replay()
        elif args.step is not None:
            replayer.replay_to_step(args.step)
        else:
            print("\nStarting replay...\n")
            replayer.replay_all(speed=args.speed)

        # Export if requested
        if args.export:
            replayer.export_summary(args.export)

        return 0

    except KeyboardInterrupt:
        print("\n\n✓ Replay interrupted")
        return 0

    except Exception as e:
        logging.error(f"Replay failed: {e}")
        print(f"✗ Replay error: {e}", file=sys.stderr)
        if args.log_level == "DEBUG":
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
