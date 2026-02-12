"""Task tree manager for GSDBot kernel.

Manages task hierarchies, dependencies, and validates task relationships.
"""

import logging
from datetime import datetime
from typing import Optional
from uuid import UUID

from ..models.task import Task, TaskStatus


logger = logging.getLogger(__name__)


class TaskTreeError(Exception):
    """Base exception for task tree operations."""
    pass


class CyclicDependencyError(TaskTreeError):
    """Raised when a cyclic dependency is detected."""
    pass


class InvalidHierarchyError(TaskTreeError):
    """Raised when task hierarchy is invalid."""
    pass


class TaskNotFoundError(TaskTreeError):
    """Raised when a task is not found."""
    pass


class TaskTreeManager:
    """
    Manages task hierarchies and dependencies with validation.

    The task tree manager is responsible for:
    - Maintaining task parent-child relationships
    - Managing task dependencies
    - Detecting circular dependencies
    - Validating task hierarchy integrity
    - Providing task tree queries

    Attributes:
        tasks: Dictionary mapping task IDs to Task objects
    """

    def __init__(self):
        """Initialize the task tree manager."""
        self.tasks: dict[UUID, Task] = {}
        logger.info("TaskTreeManager initialized")

    def propose_task(
        self,
        title: str,
        description: str,
        agent_id: Optional[str] = None,
        parent_id: Optional[UUID] = None,
        dependencies: Optional[list[UUID]] = None,
    ) -> Task:
        """
        Propose a new task and add it to the tree.

        Args:
            title: Brief task description
            description: Detailed task description
            agent_id: ID of agent assigned to this task
            parent_id: ID of parent task (if subtask)
            dependencies: List of task IDs this task depends on

        Returns:
            Created Task object

        Raises:
            TaskNotFoundError: If parent or dependency task doesn't exist
            InvalidHierarchyError: If parent-child relationship is invalid
            CyclicDependencyError: If dependencies create a cycle
        """
        # Validate parent exists if specified
        if parent_id and parent_id not in self.tasks:
            raise TaskNotFoundError(f"Parent task {parent_id} not found")

        # Validate all dependencies exist
        deps = dependencies or []
        for dep_id in deps:
            if dep_id not in self.tasks:
                raise TaskNotFoundError(f"Dependency task {dep_id} not found")

        # Create task
        task = Task(
            title=title,
            description=description,
            agent_id=agent_id,
            parent_id=parent_id,
            dependencies=deps.copy(),
        )

        # Check for cycles before adding
        if self._would_create_cycle(task):
            raise CyclicDependencyError(
                f"Adding task would create a dependency cycle"
            )

        # Add to tree
        self.tasks[task.id] = task

        # Update parent's children list
        if parent_id:
            parent = self.tasks[parent_id]
            parent.add_child(task.id)

        logger.info(
            f"Created task {task.id}: {title} "
            f"(parent: {parent_id}, deps: {len(deps)})"
        )

        return task

    def update_task(
        self,
        task_id: UUID,
        status: Optional[TaskStatus] = None,
        agent_id: Optional[str] = None,
        add_dependencies: Optional[list[UUID]] = None,
    ) -> Task:
        """
        Update an existing task.

        Args:
            task_id: ID of task to update
            status: New status (if changing)
            agent_id: New agent assignment (if changing)
            add_dependencies: New dependencies to add

        Returns:
            Updated Task object

        Raises:
            TaskNotFoundError: If task doesn't exist
            TaskNotFoundError: If dependency task doesn't exist
            CyclicDependencyError: If new dependencies create a cycle
        """
        if task_id not in self.tasks:
            raise TaskNotFoundError(f"Task {task_id} not found")

        task = self.tasks[task_id]

        # Update status if provided
        if status is not None:
            task.update_status(status)
            logger.info(f"Task {task_id} status updated to {status.value}")

        # Update agent assignment if provided
        if agent_id is not None:
            task.agent_id = agent_id
            task.updated_at = datetime.utcnow()
            logger.info(f"Task {task_id} assigned to agent {agent_id}")

        # Add new dependencies if provided
        if add_dependencies:
            for dep_id in add_dependencies:
                if dep_id not in self.tasks:
                    raise TaskNotFoundError(f"Dependency task {dep_id} not found")

                # Check if adding this dependency would create a cycle
                if self._would_create_dependency_cycle(task_id, dep_id):
                    raise CyclicDependencyError(
                        f"Adding dependency {dep_id} to task {task_id} would create a cycle"
                    )

                task.add_dependency(dep_id)
                logger.debug(f"Added dependency {dep_id} to task {task_id}")

        return task

    def get_task(self, task_id: UUID) -> Task:
        """
        Get a task by ID.

        Args:
            task_id: ID of task to retrieve

        Returns:
            Task object

        Raises:
            TaskNotFoundError: If task doesn't exist
        """
        if task_id not in self.tasks:
            raise TaskNotFoundError(f"Task {task_id} not found")
        return self.tasks[task_id]

    def get_children(self, task_id: UUID) -> list[Task]:
        """
        Get all child tasks of a task.

        Args:
            task_id: ID of parent task

        Returns:
            List of child Task objects

        Raises:
            TaskNotFoundError: If task doesn't exist
        """
        task = self.get_task(task_id)
        return [self.tasks[child_id] for child_id in task.children if child_id in self.tasks]

    def get_dependencies(self, task_id: UUID) -> list[Task]:
        """
        Get all tasks that this task depends on.

        Args:
            task_id: ID of task

        Returns:
            List of dependency Task objects

        Raises:
            TaskNotFoundError: If task doesn't exist
        """
        task = self.get_task(task_id)
        return [self.tasks[dep_id] for dep_id in task.dependencies if dep_id in self.tasks]

    def get_blocked_tasks(self, task_id: UUID) -> list[Task]:
        """
        Get all tasks that are blocked by this task.

        Args:
            task_id: ID of task

        Returns:
            List of Task objects that depend on this task
        """
        if task_id not in self.tasks:
            return []

        blocked = []
        for other_task in self.tasks.values():
            if task_id in other_task.dependencies:
                blocked.append(other_task)

        return blocked

    def validate_tree(self) -> tuple[bool, list[str]]:
        """
        Validate the entire task tree for integrity issues.

        Checks for:
        - Orphaned references (tasks referencing non-existent parents/children)
        - Circular dependencies
        - Inconsistent parent-child relationships

        Returns:
            Tuple of (valid: bool, errors: list[str])
        """
        errors = []

        for task in self.tasks.values():
            # Check parent exists
            if task.parent_id and task.parent_id not in self.tasks:
                errors.append(
                    f"Task {task.id} references non-existent parent {task.parent_id}"
                )

            # Check parent has this task as child
            if task.parent_id:
                parent = self.tasks.get(task.parent_id)
                if parent and task.id not in parent.children:
                    errors.append(
                        f"Task {task.id} has parent {task.parent_id}, "
                        f"but parent doesn't list it as child"
                    )

            # Check all children exist
            for child_id in task.children:
                if child_id not in self.tasks:
                    errors.append(
                        f"Task {task.id} references non-existent child {child_id}"
                    )
                else:
                    # Check child has correct parent
                    child = self.tasks[child_id]
                    if child.parent_id != task.id:
                        errors.append(
                            f"Task {task.id} lists {child_id} as child, "
                            f"but child's parent is {child.parent_id}"
                        )

            # Check all dependencies exist
            for dep_id in task.dependencies:
                if dep_id not in self.tasks:
                    errors.append(
                        f"Task {task.id} references non-existent dependency {dep_id}"
                    )

        # Check for cycles
        cycles = self.detect_cycles()
        if cycles:
            for cycle in cycles:
                cycle_str = " -> ".join(str(tid) for tid in cycle)
                errors.append(f"Circular dependency detected: {cycle_str}")

        return len(errors) == 0, errors

    def detect_cycles(self) -> list[list[UUID]]:
        """
        Detect all circular dependencies in the task tree.

        Uses depth-first search to find cycles in the dependency graph.

        Returns:
            List of cycles, where each cycle is a list of task IDs forming the cycle
        """
        cycles = []
        visited = set()
        rec_stack = set()
        path = []

        def dfs(task_id: UUID) -> bool:
            """DFS helper to detect cycles."""
            visited.add(task_id)
            rec_stack.add(task_id)
            path.append(task_id)

            task = self.tasks.get(task_id)
            if task:
                for dep_id in task.dependencies:
                    if dep_id not in self.tasks:
                        continue

                    if dep_id not in visited:
                        if dfs(dep_id):
                            return True
                    elif dep_id in rec_stack:
                        # Found a cycle
                        cycle_start = path.index(dep_id)
                        cycle = path[cycle_start:] + [dep_id]
                        cycles.append(cycle)
                        return True

            path.pop()
            rec_stack.remove(task_id)
            return False

        # Check each unvisited task
        for task_id in self.tasks:
            if task_id not in visited:
                dfs(task_id)

        return cycles

    def _would_create_cycle(self, new_task: Task) -> bool:
        """
        Check if adding a new task would create a cycle.

        Args:
            new_task: Task to check

        Returns:
            True if adding task would create a cycle, False otherwise
        """
        if not new_task.dependencies:
            return False

        # Temporarily add task to check for cycles
        self.tasks[new_task.id] = new_task
        cycles = self.detect_cycles()
        del self.tasks[new_task.id]

        return len(cycles) > 0

    def _would_create_dependency_cycle(
        self, task_id: UUID, new_dep_id: UUID
    ) -> bool:
        """
        Check if adding a dependency would create a cycle.

        Args:
            task_id: Task to add dependency to
            new_dep_id: Dependency to add

        Returns:
            True if adding dependency would create a cycle, False otherwise
        """
        if task_id not in self.tasks:
            return False

        # Check if new_dep_id depends on task_id (direct or indirect)
        # This would create a cycle
        return self._has_dependency_path(new_dep_id, task_id)

    def _has_dependency_path(self, from_id: UUID, to_id: UUID) -> bool:
        """
        Check if there's a dependency path from one task to another.

        Uses BFS to check if to_id is reachable from from_id through dependencies.

        Args:
            from_id: Starting task ID
            to_id: Target task ID

        Returns:
            True if path exists, False otherwise
        """
        if from_id not in self.tasks:
            return False

        visited = set()
        queue = [from_id]

        while queue:
            current_id = queue.pop(0)

            if current_id == to_id:
                return True

            if current_id in visited:
                continue

            visited.add(current_id)

            current_task = self.tasks.get(current_id)
            if current_task:
                for dep_id in current_task.dependencies:
                    if dep_id in self.tasks and dep_id not in visited:
                        queue.append(dep_id)

        return False

    def get_root_tasks(self) -> list[Task]:
        """
        Get all root tasks (tasks with no parent).

        Returns:
            List of root Task objects
        """
        return [task for task in self.tasks.values() if task.parent_id is None]

    def get_all_tasks(self) -> list[Task]:
        """
        Get all tasks in the tree.

        Returns:
            List of all Task objects
        """
        return list(self.tasks.values())

    def delete_task(self, task_id: UUID, recursive: bool = False) -> None:
        """
        Delete a task from the tree.

        Args:
            task_id: ID of task to delete
            recursive: If True, also delete all children

        Raises:
            TaskNotFoundError: If task doesn't exist
            InvalidHierarchyError: If task has children and recursive=False
        """
        if task_id not in self.tasks:
            raise TaskNotFoundError(f"Task {task_id} not found")

        task = self.tasks[task_id]

        # Check for children
        if task.children and not recursive:
            raise InvalidHierarchyError(
                f"Task {task_id} has children. Use recursive=True to delete children."
            )

        # Delete children recursively if requested
        if recursive:
            for child_id in task.children.copy():
                if child_id in self.tasks:
                    self.delete_task(child_id, recursive=True)

        # Remove from parent's children list
        if task.parent_id and task.parent_id in self.tasks:
            parent = self.tasks[task.parent_id]
            if task_id in parent.children:
                parent.children.remove(task_id)
                parent.updated_at = datetime.utcnow()

        # Remove this task from other tasks' dependencies
        for other_task in self.tasks.values():
            if task_id in other_task.dependencies:
                other_task.dependencies.remove(task_id)
                other_task.updated_at = datetime.utcnow()

        # Delete the task
        del self.tasks[task_id]
        logger.info(f"Deleted task {task_id} (recursive={recursive})")

    def clear(self) -> None:
        """Clear all tasks from the tree."""
        self.tasks.clear()
        logger.info("Cleared all tasks from tree")
