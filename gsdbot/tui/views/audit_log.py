"""Audit log view for GSDBot TUI."""

from datetime import datetime
from typing import List

from rich.table import Table
from rich.text import Text
from textual.widgets import Static
from textual.reactive import reactive

from gsdbot.models.audit import AuditEntry
from gsdbot.models.syscall import SyscallStatus


class AuditLogView(Static):
    """
    Widget displaying the audit log with streaming updates.

    Shows recent syscalls with color coding by status.
    """

    max_entries = reactive(50)  # Maximum entries to display

    def __init__(self, *args, **kwargs):
        """Initialize the audit log view."""
        super().__init__(*args, **kwargs)
        self._entries: List[AuditEntry] = []

    def add_entry(self, entry: AuditEntry) -> None:
        """
        Add a new audit entry.

        Args:
            entry: Audit entry to add
        """
        self._entries.append(entry)

        # Keep only the most recent entries
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]

        self._update_display()

    def set_entries(self, entries: List[AuditEntry]) -> None:
        """
        Set the audit entries (replacing existing).

        Args:
            entries: List of audit entries
        """
        # Keep only the most recent entries
        self._entries = entries[-self.max_entries:] if len(entries) > self.max_entries else entries
        self._update_display()

    def clear_entries(self) -> None:
        """Clear all audit entries."""
        self._entries.clear()
        self._update_display()

    def _update_display(self) -> None:
        """Update the display with current entries."""
        table = self._create_audit_table()
        self.update(table)

    def _create_audit_table(self) -> Table:
        """
        Create a Rich table of audit entries.

        Returns:
            Rich Table
        """
        table = Table(
            title="Audit Log",
            expand=True,
            show_header=True,
            header_style="bold"
        )

        table.add_column("Time", style="dim", width=12, no_wrap=True)
        table.add_column("Agent", style="cyan", width=10, no_wrap=True)
        table.add_column("Syscall", style="magenta", width=20)
        table.add_column("Status", width=10, no_wrap=True)
        table.add_column("Duration", justify="right", width=10, no_wrap=True)
        table.add_column("Details", style="dim")

        # Show entries in reverse chronological order (newest first)
        for entry in reversed(self._entries):
            time_str = entry.timestamp.strftime("%H:%M:%S.%f")[:-3]
            agent_str = str(entry.agent_id)[:8]
            syscall_str = entry.syscall_type.value

            # Color code status
            status_text = self._format_status(entry.status)

            # Format duration
            duration_str = f"{entry.duration:.2f}s" if entry.duration else "-"

            # Create details string
            details = self._format_details(entry)

            table.add_row(
                time_str,
                agent_str,
                syscall_str,
                status_text,
                duration_str,
                details
            )

        return table

    def _format_status(self, status: SyscallStatus) -> str:
        """
        Format status with color coding.

        Args:
            status: Syscall status

        Returns:
            Formatted string with color tags
        """
        status_styles = {
            SyscallStatus.SUCCESS: "[green]SUCCESS[/]",
            SyscallStatus.FAILED: "[red]FAILED[/]",
            SyscallStatus.DENIED: "[yellow]DENIED[/]",
            SyscallStatus.PENDING: "[dim]PENDING[/]",
            SyscallStatus.EXECUTING: "[blue]RUNNING[/]",
            SyscallStatus.TIMEOUT: "[orange]TIMEOUT[/]",
        }
        return status_styles.get(status, str(status.value))

    def _format_details(self, entry: AuditEntry) -> str:
        """
        Format details string for an audit entry.

        Args:
            entry: Audit entry

        Returns:
            Details string
        """
        if entry.error:
            return f"Error: {entry.error[:50]}"

        if entry.was_denied():
            return "Permission denied"

        if entry.had_state_change():
            return "State changed"

        # Show first argument if available
        if entry.args:
            first_key = next(iter(entry.args.keys()), None)
            if first_key:
                value = str(entry.args[first_key])
                if len(value) > 30:
                    value = value[:27] + "..."
                return f"{first_key}={value}"

        return "-"
