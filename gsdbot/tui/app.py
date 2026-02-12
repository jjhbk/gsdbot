"""Main GSDBot TUI application using Textual framework."""

import asyncio
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, Footer, Header, Input, Static

from gsdbot.kernel.core import Kernel
from gsdbot.config.kernel_config import KernelConfig
from gsdbot.tui.views.task_tree import TaskTreeView
from gsdbot.tui.views.agent_view import AgentView
from gsdbot.tui.views.audit_log import AuditLogView
from gsdbot.tui.views.inspector import Inspector


class GSDBotTUI(App):
    """
    Main TUI application for GSDBot.

    Provides a real-time interface for monitoring and interacting with the kernel.
    """

    CSS = """
    Screen {
        layout: grid;
        grid-size: 2 4;
        grid-rows: auto 1fr 1fr 1fr;
    }

    Header {
        column-span: 2;
        dock: top;
    }

    Footer {
        column-span: 2;
        dock: bottom;
    }

    #controls {
        column-span: 2;
        height: auto;
        padding: 0 1;
    }

    #system_status {
        column-span: 2;
        height: auto;
        padding: 0 1;
        border: solid gray;
    }

    #task_input {
        width: 1fr;
        margin-right: 1;
    }

    #agent_input {
        width: 20;
        margin-right: 1;
    }

    #model_input {
        width: 30;
        margin-right: 1;
    }

    #run_task_btn {
        width: 14;
    }

    #task_tree {
        row-span: 2;
        border: solid blue;
        height: 100%;
    }

    #agent_view {
        border: solid green;
        height: 100%;
    }

    #audit_log {
        border: solid yellow;
        height: 100%;
        overflow-y: scroll;
    }

    #inspector {
        column-span: 2;
        border: solid cyan;
        height: 100%;
        overflow-y: scroll;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("n", "run_task", "Run Task"),
        ("r", "refresh", "Refresh"),
        ("c", "clear_audit", "Clear Audit"),
        ("i", "inspect", "Inspect Selected"),
        ("d", "toggle_dark", "Toggle Dark Mode"),
    ]

    TITLE = "GSDBot - Agent Operating System"
    SUB_TITLE = "Kernel Monitor & Control Interface"

    def __init__(
        self,
        kernel: Optional[Kernel] = None,
        config: Optional[KernelConfig] = None,
        storage_path: Optional[Path] = None,
        default_model: str = "ollama/llama3.1",
        refresh_interval: float = 0.1,  # 100ms refresh
    ):
        """
        Initialize the TUI application.

        Args:
            kernel: Existing kernel instance (if None, creates new one)
            config: Kernel configuration
            storage_path: Storage path for kernel data
            default_model: Default model to prefill in the TUI model input
            refresh_interval: How often to refresh (in seconds)
        """
        super().__init__()

        self.kernel = kernel
        self.config = config or KernelConfig()
        self.storage_path = storage_path
        self.default_model = default_model
        self.refresh_interval = refresh_interval

        # Track if we own the kernel
        self._kernel_owner = kernel is None

        # Views
        self.task_tree: Optional[TaskTreeView] = None
        self.agent_view: Optional[AgentView] = None
        self.audit_log: Optional[AuditLogView] = None
        self.inspector: Optional[Inspector] = None

        # Update timer
        self._update_timer = None
        self._kernel_runner: Optional[asyncio.Task[None]] = None
        self._last_feedback: str = "Idle"

    def compose(self) -> ComposeResult:
        """
        Create the UI layout.

        Returns:
            Iterator of widgets
        """
        yield Header()
        yield Footer()
        yield Horizontal(
            Input(placeholder="Describe the task to run...", id="task_input"),
            Input(value="tui-agent", placeholder="Agent name", id="agent_input"),
            Input(value=self.default_model, placeholder="Model", id="model_input"),
            Button("Run Task", id="run_task_btn", variant="success"),
            id="controls",
        )
        yield Static("Status: Idle", id="system_status")

        # Create task tree view
        self.task_tree = TaskTreeView(id="task_tree")
        yield self.task_tree

        # Create agent view
        self.agent_view = AgentView(id="agent_view")
        yield self.agent_view

        # Create audit log view
        self.audit_log = AuditLogView(id="audit_log")
        yield self.audit_log

        # Create inspector
        self.inspector = Inspector(id="inspector")
        yield self.inspector

    async def on_mount(self) -> None:
        """Called when the app is mounted."""
        # Initialize kernel if needed
        if self.kernel is None:
            self.kernel = Kernel(
                config=self.config,
                storage_path=self.storage_path
            )

        # Start periodic updates
        self.set_interval(self.refresh_interval, self._update_views)

        # Initial update
        await self._update_views()

    async def _update_views(self) -> None:
        """Update all views with current kernel state."""
        if not self.kernel:
            return

        try:
            # Get current state
            state = self.kernel.get_state()

            # Update task tree
            if self.task_tree:
                self.task_tree.update_tasks(state)

            # Update agent view
            if self.agent_view:
                self.agent_view.update_agents(state)

            # Update audit log
            if self.audit_log and self.kernel.audit_log:
                # Get recent entries
                recent_entries = self.kernel.audit_log._entries[-50:]
                self.audit_log.set_entries(recent_entries)

            self._update_status_line()

        except Exception as e:
            self.log(f"Error updating views: {e}")
            self._last_feedback = f"Refresh error: {e}"
            self._update_status_line()

    def _update_status_line(self) -> None:
        """Render one-line runtime status for behind-the-scenes visibility."""
        if not self.kernel:
            return

        state = self.kernel.get_state()
        stats = self.kernel.get_statistics()
        scheduler = stats.get("scheduler", {})

        last_entry = self.kernel.audit_log._entries[-1] if self.kernel.audit_log._entries else None
        last_syscall = "none"
        if last_entry:
            status = last_entry.status.value
            last_syscall = f"{last_entry.syscall_type.value}:{status}"

        status_text = (
            f"Kernel={'running' if self.kernel.is_running() else 'idle'} | "
            f"Queue={scheduler.get('ready_queue_size', 0)} | "
            f"Tasks={len(state.tasks)} pending={len(state.pending_tasks)} completed={len(state.completed_tasks)} | "
            f"Last={last_syscall} | "
            f"Message={self._last_feedback}"
        )

        self.sub_title = status_text
        self.query_one("#system_status", Static).update(status_text)

    async def _ensure_kernel_running(self) -> None:
        """Start kernel scheduler loop in a background thread if needed."""
        if not self.kernel:
            return

        if self.kernel.is_running():
            self._last_feedback = "Kernel loop already running"
            return

        if self._kernel_runner and not self._kernel_runner.done():
            self._last_feedback = "Kernel loop startup in progress"
            return

        self._kernel_runner = asyncio.create_task(asyncio.to_thread(self.kernel.start))
        self._last_feedback = "Kernel loop started"
        self._update_status_line()

    async def _submit_task(self) -> None:
        """Create and run a task from controls input."""
        if not self.kernel:
            return

        task_input = self.query_one("#task_input", Input)
        agent_input = self.query_one("#agent_input", Input)
        model_input = self.query_one("#model_input", Input)

        title = task_input.value.strip()
        if not title:
            self._last_feedback = "Task cannot be empty"
            self._update_status_line()
            return

        agent_name = agent_input.value.strip() or "tui-agent"
        model_name = model_input.value.strip() or self.default_model

        try:
            agent, task = self.kernel.submit_task(
                title=title,
                description=title,
                agent_name=agent_name,
                model_name=model_name,
            )
            await self._ensure_kernel_running()
            task_input.value = ""
            self._last_feedback = f"Queued {str(task.id)[:8]} on {agent.name} ({agent.config.model_name})"
            self._update_status_line()
            await self._update_views()
        except Exception as e:
            self._last_feedback = f"Task submit failed: {e}"
            self._update_status_line()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle controls button actions."""
        if event.button.id == "run_task_btn":
            await self._submit_task()

    def action_refresh(self) -> None:
        """Manually refresh all views."""
        asyncio.create_task(self._update_views())

    def action_run_task(self) -> None:
        """Submit task from the controls panel."""
        asyncio.create_task(self._submit_task())

    def action_clear_audit(self) -> None:
        """Clear the audit log view."""
        if self.audit_log:
            self.audit_log.clear_entries()

    def action_inspect(self) -> None:
        """Inspect the currently selected item."""
        if self.task_tree and self.inspector:
            selected_task = self.task_tree.get_selected_task()
            if selected_task:
                self.inspector.inspect_task(selected_task)

    def action_toggle_dark(self) -> None:
        """Toggle dark mode."""
        self.dark = not self.dark

    async def action_quit(self) -> None:
        """Quit the application."""
        # Stop the kernel if we own it
        if self._kernel_owner and self.kernel:
            self.kernel.stop()

        await self.exit()


def run_tui(
    kernel: Optional[Kernel] = None,
    config: Optional[KernelConfig] = None,
    storage_path: Optional[Path] = None,
    refresh_interval: float = 0.1,
) -> None:
    """
    Run the GSDBot TUI application.

    Args:
        kernel: Existing kernel instance (if None, creates new one)
        config: Kernel configuration
        storage_path: Storage path for kernel data
        refresh_interval: How often to refresh (in seconds)
    """
    app = GSDBotTUI(
        kernel=kernel,
        config=config,
        storage_path=storage_path,
        refresh_interval=refresh_interval,
    )
    app.run()


if __name__ == "__main__":
    run_tui()
