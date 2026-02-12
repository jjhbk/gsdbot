"""State inspector view for GSDBot TUI."""

import json
from typing import Any, Dict, Optional

from rich.json import JSON
from rich.panel import Panel
from rich.syntax import Syntax
from textual.widgets import Static

from gsdbot.models.state import SystemState
from gsdbot.models.task import Task
from gsdbot.models.agent import Agent


class Inspector(Static):
    """
    State inspector widget for examining objects in detail.

    Shows detailed JSON view of tasks, agents, or system state.
    """

    def __init__(self, *args, **kwargs):
        """Initialize the inspector."""
        super().__init__(*args, **kwargs)
        self._current_object: Optional[Any] = None
        self._object_type: str = "none"

    def inspect_task(self, task: Task) -> None:
        """
        Inspect a task in detail.

        Args:
            task: Task to inspect
        """
        self._current_object = task
        self._object_type = "task"
        self._update_display()

    def inspect_agent(self, agent: Agent) -> None:
        """
        Inspect an agent in detail.

        Args:
            agent: Agent to inspect
        """
        self._current_object = agent
        self._object_type = "agent"
        self._update_display()

    def inspect_state(self, state: SystemState) -> None:
        """
        Inspect system state.

        Args:
            state: System state to inspect
        """
        self._current_object = state
        self._object_type = "state"
        self._update_display()

    def clear(self) -> None:
        """Clear the inspector."""
        self._current_object = None
        self._object_type = "none"
        self._update_display()

    def _update_display(self) -> None:
        """Update the display with current object."""
        if self._current_object is None:
            self.update(Panel(
                "[dim]No object selected[/dim]",
                title="Inspector",
                border_style="dim"
            ))
            return

        # Convert object to dict
        if hasattr(self._current_object, 'to_dict'):
            obj_dict = self._current_object.to_dict()
        else:
            obj_dict = {"error": "Object cannot be serialized"}

        # Format as JSON
        json_str = json.dumps(obj_dict, indent=2, default=str)

        # Create syntax highlighted view
        syntax = Syntax(
            json_str,
            "json",
            theme="monokai",
            line_numbers=True,
            word_wrap=False
        )

        # Create panel
        title = f"Inspector: {self._object_type.title()}"
        if self._object_type == "task" and hasattr(self._current_object, 'title'):
            title += f" - {self._current_object.title}"
        elif self._object_type == "agent" and hasattr(self._current_object, 'name'):
            title += f" - {self._current_object.name}"

        panel = Panel(
            syntax,
            title=title,
            border_style="blue"
        )

        self.update(panel)
