"""Agent view for GSDBot TUI."""

from rich.table import Table
from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from gsdbot.models.agent import Agent
from gsdbot.models.state import SystemState


class AgentView(Static):
    """
    Widget displaying agent status and information.

    Shows a table of all agents with their current status.
    """

    def __init__(self, *args, **kwargs):
        """Initialize the agent view."""
        super().__init__(*args, **kwargs)

    def update_agents(self, state: SystemState) -> None:
        """
        Update the agent display.

        Args:
            state: Current system state
        """
        table = self._create_agent_table(state)
        self.update(table)

    def _create_agent_table(self, state: SystemState) -> Table:
        """
        Create a Rich table of agents.

        Args:
            state: System state

        Returns:
            Rich Table
        """
        table = Table(title="Agents", expand=True, show_header=True, header_style="bold")

        table.add_column("ID", style="cyan", no_wrap=True, width=10)
        table.add_column("Name", style="bold")
        table.add_column("Role", style="dim")
        table.add_column("Status", style="green")
        table.add_column("Task", style="yellow", no_wrap=True, width=10)
        table.add_column("Completed", justify="right", style="dim")

        # Sort agents by name
        agents = sorted(state.agents.values(), key=lambda a: a.name)

        for agent in agents:
            # Determine status style
            status_style = self._get_status_style(agent.status)

            # Format task ID
            task_display = ""
            if agent.current_task_id:
                task_display = str(agent.current_task_id)[:8]

            table.add_row(
                str(agent.id)[:8],
                agent.name,
                agent.role,
                f"[{status_style}]{agent.status}[/]",
                task_display,
                str(agent.completed_tasks),
            )

        return table

    def _get_status_style(self, status: str) -> str:
        """
        Get color style for agent status.

        Args:
            status: Agent status string

        Returns:
            Color name
        """
        status_colors = {
            "idle": "dim",
            "active": "green",
            "blocked": "yellow",
            "terminated": "red",
        }
        return status_colors.get(status, "white")
