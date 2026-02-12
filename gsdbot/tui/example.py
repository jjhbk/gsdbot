"""Example script demonstrating the GSDBot TUI."""

from pathlib import Path

from gsdbot.tui import run_tui
from gsdbot.config.kernel_config import KernelConfig


def main():
    """Run the TUI with default configuration."""
    # Create a test configuration
    config = KernelConfig()

    # Set storage path
    storage_path = Path.home() / ".gsdbot" / "tui_test"

    print("Starting GSDBot TUI...")
    print(f"Storage path: {storage_path}")
    print("\nKeyboard shortcuts:")
    print("  q - Quit")
    print("  r - Refresh")
    print("  c - Clear audit log")
    print("  i - Inspect selected task")
    print("  d - Toggle dark mode")
    print("\n")

    # Run the TUI
    run_tui(
        config=config,
        storage_path=storage_path,
        refresh_interval=0.1,  # 100ms refresh
    )


if __name__ == "__main__":
    main()
