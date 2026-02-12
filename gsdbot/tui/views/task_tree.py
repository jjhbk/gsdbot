"""Task tree view for GSDBot TUI."""

from typing import Optional
from uuid import UUID

from rich.text import Text
from textual.app import ComposeResult
from textual.widgets import Tree
from textual.widgets.tree import TreeNode

from gsdbot.models.task import Task, TaskStatus
from gsdbot.models.state import SystemState


class TaskTreeView(Tree):
    """
    A tree view widget displaying the task hierarchy.

    Shows tasks with status indicators and allows navigation.
    """

    def __init__(self, *args, **kwargs):
        """Initialize the task tree view."""
        super().__init__("Tasks", *args, **kwargs)
        self.show_root = True
        self.guide_depth = 4

    def update_tasks(self, state: SystemState) -> None:
        """
        Update the tree with current tasks.

        Args:
            state: Current system state
        """
        # Clear existing nodes
        self.clear()

        # Find root tasks (tasks with no parent)
        root_tasks = [
            task for task in state.tasks.values()
            if task.parent_id is None
        ]

        # Add each root task and its children
        for task in sorted(root_tasks, key=lambda t: t.created_at):
            self._add_task_node(self.root, task, state)

    def _add_task_node(
        self,
        parent_node: TreeNode,
        task: Task,
        state: SystemState
    ) -> TreeNode:
        """
        Add a task node to the tree.

        Args:
            parent_node: Parent tree node
            task: Task to add
            state: System state for looking up children

        Returns:
            Created tree node
        """
        # Create label with status indicator
        label = self._create_task_label(task)

        # Add node
        node = parent_node.add(label, data=task, expand=True)

        # Add children recursively
        child_ids = state.get_task_children(task.id)
        for child_id in child_ids:
            child_task = state.get_task(child_id)
            if child_task:
                self._add_task_node(node, child_task, state)

        return node

    def _create_task_label(self, task: Task) -> Text:
        """
        Create a rich text label for a task.

        Args:
            task: Task to create label for

        Returns:
            Styled Text object
        """
        # Status indicator
        status_icon, status_color = self._get_status_style(task.status)

        # Build label
        label = Text()
        label.append(f"{status_icon} ", style=status_color)
        label.append(task.title, style="bold")

        # Add agent if assigned
        if task.agent_id:
            label.append(f" [{task.agent_id[:8]}]", style="dim")

        return label

    def _get_status_style(self, status: TaskStatus) -> tuple[str, str]:
        """
        Get icon and color for a task status.

        Args:
            status: Task status

        Returns:
            Tuple of (icon, color)
        """
        status_map = {
            TaskStatus.PENDING: ("○", "yellow"),
            TaskStatus.IN_PROGRESS: ("●", "blue"),
            TaskStatus.COMPLETED: ("✓", "green"),
            TaskStatus.FAILED: ("✗", "red"),
            TaskStatus.CANCELLED: ("⊘", "dim"),
            TaskStatus.BLOCKED: ("⊗", "orange"),
        }
        return status_map.get(status, ("?", "white"))

    def get_selected_task(self) -> Optional[Task]:
        """
        Get the currently selected task.

        Returns:
            Selected task or None
        """
        if self.cursor_node and self.cursor_node.data:
            return self.cursor_node.data
        return None
