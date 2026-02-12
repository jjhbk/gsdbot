"""Tests for TaskTreeManager component."""

import pytest
from uuid import uuid4

from gsdbot.kernel.task_tree import (
    TaskTreeManager,
    TaskTreeError,
    CyclicDependencyError,
    InvalidHierarchyError,
    TaskNotFoundError,
)
from gsdbot.models.task import Task, TaskStatus


def test_task_tree_initialization():
    """Test task tree manager initialization."""
    manager = TaskTreeManager()
    assert manager.tasks == {}
    assert manager.get_all_tasks() == []


def test_propose_simple_task():
    """Test proposing a simple task with no parent or dependencies."""
    manager = TaskTreeManager()

    task = manager.propose_task(
        title="Test Task",
        description="Test Description",
        agent_id="agent-1",
    )

    assert task.title == "Test Task"
    assert task.description == "Test Description"
    assert task.agent_id == "agent-1"
    assert task.parent_id is None
    assert task.dependencies == []
    assert task.status == TaskStatus.PENDING
    assert task.id in manager.tasks


def test_propose_task_with_parent():
    """Test proposing a task with a parent."""
    manager = TaskTreeManager()

    parent = manager.propose_task(
        title="Parent Task",
        description="Parent Description",
    )

    child = manager.propose_task(
        title="Child Task",
        description="Child Description",
        parent_id=parent.id,
    )

    assert child.parent_id == parent.id
    assert child.id in parent.children
    assert child in manager.get_children(parent.id)


def test_propose_task_with_nonexistent_parent():
    """Test proposing task with non-existent parent raises error."""
    manager = TaskTreeManager()
    fake_parent_id = uuid4()

    with pytest.raises(TaskNotFoundError, match="Parent task .* not found"):
        manager.propose_task(
            title="Child Task",
            description="Child Description",
            parent_id=fake_parent_id,
        )


def test_propose_task_with_dependencies():
    """Test proposing a task with dependencies."""
    manager = TaskTreeManager()

    task1 = manager.propose_task(title="Task 1", description="Desc 1")
    task2 = manager.propose_task(title="Task 2", description="Desc 2")
    task3 = manager.propose_task(
        title="Task 3",
        description="Desc 3",
        dependencies=[task1.id, task2.id],
    )

    assert task1.id in task3.dependencies
    assert task2.id in task3.dependencies
    assert len(task3.dependencies) == 2


def test_propose_task_with_nonexistent_dependency():
    """Test proposing task with non-existent dependency raises error."""
    manager = TaskTreeManager()
    fake_dep_id = uuid4()

    with pytest.raises(TaskNotFoundError, match="Dependency task .* not found"):
        manager.propose_task(
            title="Task",
            description="Desc",
            dependencies=[fake_dep_id],
        )


def test_propose_task_detects_simple_cycle():
    """Test cycle detection prevents simple A->B->A cycle."""
    manager = TaskTreeManager()

    task_a = manager.propose_task(title="A", description="Task A")
    task_b = manager.propose_task(
        title="B",
        description="Task B",
        dependencies=[task_a.id],
    )

    # Try to create cycle: A depends on B (but B already depends on A)
    with pytest.raises(CyclicDependencyError, match="would create a dependency cycle"):
        manager.propose_task(
            title="A2",
            description="Task A2",
            dependencies=[task_b.id],
        )
        # Update A to depend on B
        manager.update_task(task_a.id, add_dependencies=[task_b.id])


def test_update_task_status():
    """Test updating task status."""
    manager = TaskTreeManager()

    task = manager.propose_task(title="Task", description="Desc")
    assert task.status == TaskStatus.PENDING

    updated = manager.update_task(task.id, status=TaskStatus.IN_PROGRESS)

    assert updated.status == TaskStatus.IN_PROGRESS
    assert manager.get_task(task.id).status == TaskStatus.IN_PROGRESS


def test_update_task_agent():
    """Test updating task agent assignment."""
    manager = TaskTreeManager()

    task = manager.propose_task(title="Task", description="Desc")
    assert task.agent_id is None

    updated = manager.update_task(task.id, agent_id="agent-123")

    assert updated.agent_id == "agent-123"
    assert manager.get_task(task.id).agent_id == "agent-123"


def test_update_nonexistent_task():
    """Test updating non-existent task raises error."""
    manager = TaskTreeManager()
    fake_id = uuid4()

    with pytest.raises(TaskNotFoundError, match="Task .* not found"):
        manager.update_task(fake_id, status=TaskStatus.COMPLETED)


def test_update_task_add_dependencies():
    """Test adding dependencies to existing task."""
    manager = TaskTreeManager()

    task1 = manager.propose_task(title="Task 1", description="Desc 1")
    task2 = manager.propose_task(title="Task 2", description="Desc 2")
    task3 = manager.propose_task(title="Task 3", description="Desc 3")

    assert len(task3.dependencies) == 0

    manager.update_task(task3.id, add_dependencies=[task1.id, task2.id])

    assert task1.id in task3.dependencies
    assert task2.id in task3.dependencies
    assert len(task3.dependencies) == 2


def test_update_task_add_dependency_creates_cycle():
    """Test adding dependency that creates cycle is prevented."""
    manager = TaskTreeManager()

    task_a = manager.propose_task(title="A", description="Task A")
    task_b = manager.propose_task(
        title="B",
        description="Task B",
        dependencies=[task_a.id],
    )

    # Try to make A depend on B (creates cycle)
    with pytest.raises(CyclicDependencyError, match="would create a cycle"):
        manager.update_task(task_a.id, add_dependencies=[task_b.id])


def test_update_task_add_nonexistent_dependency():
    """Test adding non-existent dependency raises error."""
    manager = TaskTreeManager()

    task = manager.propose_task(title="Task", description="Desc")
    fake_dep_id = uuid4()

    with pytest.raises(TaskNotFoundError, match="Dependency task .* not found"):
        manager.update_task(task.id, add_dependencies=[fake_dep_id])


def test_get_task():
    """Test retrieving a task by ID."""
    manager = TaskTreeManager()

    task = manager.propose_task(title="Task", description="Desc")
    retrieved = manager.get_task(task.id)

    assert retrieved.id == task.id
    assert retrieved.title == task.title


def test_get_nonexistent_task():
    """Test getting non-existent task raises error."""
    manager = TaskTreeManager()
    fake_id = uuid4()

    with pytest.raises(TaskNotFoundError, match="Task .* not found"):
        manager.get_task(fake_id)


def test_get_children():
    """Test getting child tasks."""
    manager = TaskTreeManager()

    parent = manager.propose_task(title="Parent", description="Parent Desc")
    child1 = manager.propose_task(
        title="Child 1",
        description="Child 1 Desc",
        parent_id=parent.id,
    )
    child2 = manager.propose_task(
        title="Child 2",
        description="Child 2 Desc",
        parent_id=parent.id,
    )

    children = manager.get_children(parent.id)

    assert len(children) == 2
    assert child1 in children
    assert child2 in children


def test_get_dependencies():
    """Test getting task dependencies."""
    manager = TaskTreeManager()

    dep1 = manager.propose_task(title="Dep 1", description="Dep 1 Desc")
    dep2 = manager.propose_task(title="Dep 2", description="Dep 2 Desc")
    task = manager.propose_task(
        title="Task",
        description="Task Desc",
        dependencies=[dep1.id, dep2.id],
    )

    dependencies = manager.get_dependencies(task.id)

    assert len(dependencies) == 2
    assert dep1 in dependencies
    assert dep2 in dependencies


def test_get_blocked_tasks():
    """Test getting tasks blocked by a task."""
    manager = TaskTreeManager()

    blocker = manager.propose_task(title="Blocker", description="Blocker Desc")
    blocked1 = manager.propose_task(
        title="Blocked 1",
        description="Blocked 1 Desc",
        dependencies=[blocker.id],
    )
    blocked2 = manager.propose_task(
        title="Blocked 2",
        description="Blocked 2 Desc",
        dependencies=[blocker.id],
    )

    blocked_tasks = manager.get_blocked_tasks(blocker.id)

    assert len(blocked_tasks) == 2
    assert blocked1 in blocked_tasks
    assert blocked2 in blocked_tasks


def test_get_root_tasks():
    """Test getting root tasks (no parent)."""
    manager = TaskTreeManager()

    root1 = manager.propose_task(title="Root 1", description="Root 1 Desc")
    root2 = manager.propose_task(title="Root 2", description="Root 2 Desc")
    child = manager.propose_task(
        title="Child",
        description="Child Desc",
        parent_id=root1.id,
    )

    roots = manager.get_root_tasks()

    assert len(roots) == 2
    assert root1 in roots
    assert root2 in roots
    assert child not in roots


def test_validate_tree_valid():
    """Test validating a valid tree."""
    manager = TaskTreeManager()

    parent = manager.propose_task(title="Parent", description="Parent Desc")
    child = manager.propose_task(
        title="Child",
        description="Child Desc",
        parent_id=parent.id,
    )

    valid, errors = manager.validate_tree()

    assert valid is True
    assert len(errors) == 0


def test_validate_tree_detects_orphaned_parent():
    """Test validation detects orphaned parent references."""
    manager = TaskTreeManager()

    task = manager.propose_task(title="Task", description="Task Desc")
    # Manually corrupt the tree
    fake_parent_id = uuid4()
    task.parent_id = fake_parent_id

    valid, errors = manager.validate_tree()

    assert valid is False
    assert len(errors) > 0
    assert any("non-existent parent" in err for err in errors)


def test_validate_tree_detects_inconsistent_parent_child():
    """Test validation detects inconsistent parent-child relationships."""
    manager = TaskTreeManager()

    parent = manager.propose_task(title="Parent", description="Parent Desc")
    child = manager.propose_task(
        title="Child",
        description="Child Desc",
        parent_id=parent.id,
    )

    # Manually corrupt: remove child from parent's children list
    parent.children.remove(child.id)

    valid, errors = manager.validate_tree()

    assert valid is False
    assert any("doesn't list it as child" in err for err in errors)


def test_validate_tree_detects_cycles():
    """Test validation detects circular dependencies."""
    manager = TaskTreeManager()

    task_a = manager.propose_task(title="A", description="Task A")
    task_b = manager.propose_task(title="B", description="Task B")

    # Manually create cycle (bypassing normal checks)
    task_a.dependencies.append(task_b.id)
    task_b.dependencies.append(task_a.id)

    valid, errors = manager.validate_tree()

    assert valid is False
    assert any("Circular dependency" in err for err in errors)


def test_detect_cycles_no_cycles():
    """Test cycle detection on tree with no cycles."""
    manager = TaskTreeManager()

    task1 = manager.propose_task(title="Task 1", description="Desc 1")
    task2 = manager.propose_task(
        title="Task 2",
        description="Desc 2",
        dependencies=[task1.id],
    )
    task3 = manager.propose_task(
        title="Task 3",
        description="Desc 3",
        dependencies=[task2.id],
    )

    cycles = manager.detect_cycles()

    assert len(cycles) == 0


def test_detect_cycles_simple_cycle():
    """Test detection of simple two-task cycle."""
    manager = TaskTreeManager()

    task_a = manager.propose_task(title="A", description="Task A")
    task_b = manager.propose_task(title="B", description="Task B")

    # Manually create cycle
    task_a.dependencies.append(task_b.id)
    task_b.dependencies.append(task_a.id)

    cycles = manager.detect_cycles()

    assert len(cycles) > 0
    # Should detect A->B->A cycle
    cycle = cycles[0]
    assert task_a.id in cycle or task_b.id in cycle


def test_detect_cycles_complex_cycle():
    """Test detection of complex multi-task cycle."""
    manager = TaskTreeManager()

    task_a = manager.propose_task(title="A", description="Task A")
    task_b = manager.propose_task(title="B", description="Task B")
    task_c = manager.propose_task(title="C", description="Task C")

    # Create cycle: A->B->C->A
    task_a.dependencies.append(task_b.id)
    task_b.dependencies.append(task_c.id)
    task_c.dependencies.append(task_a.id)

    cycles = manager.detect_cycles()

    assert len(cycles) > 0


def test_delete_task():
    """Test deleting a task."""
    manager = TaskTreeManager()

    task = manager.propose_task(title="Task", description="Desc")
    task_id = task.id

    assert task_id in manager.tasks

    manager.delete_task(task_id)

    assert task_id not in manager.tasks


def test_delete_nonexistent_task():
    """Test deleting non-existent task raises error."""
    manager = TaskTreeManager()
    fake_id = uuid4()

    with pytest.raises(TaskNotFoundError, match="Task .* not found"):
        manager.delete_task(fake_id)


def test_delete_task_with_children_not_recursive():
    """Test deleting task with children without recursive flag fails."""
    manager = TaskTreeManager()

    parent = manager.propose_task(title="Parent", description="Parent Desc")
    child = manager.propose_task(
        title="Child",
        description="Child Desc",
        parent_id=parent.id,
    )

    with pytest.raises(InvalidHierarchyError, match="has children"):
        manager.delete_task(parent.id, recursive=False)


def test_delete_task_recursive():
    """Test recursive deletion of task and children."""
    manager = TaskTreeManager()

    parent = manager.propose_task(title="Parent", description="Parent Desc")
    child1 = manager.propose_task(
        title="Child 1",
        description="Child 1 Desc",
        parent_id=parent.id,
    )
    child2 = manager.propose_task(
        title="Child 2",
        description="Child 2 Desc",
        parent_id=parent.id,
    )

    manager.delete_task(parent.id, recursive=True)

    assert parent.id not in manager.tasks
    assert child1.id not in manager.tasks
    assert child2.id not in manager.tasks


def test_delete_task_updates_parent():
    """Test deleting task removes it from parent's children."""
    manager = TaskTreeManager()

    parent = manager.propose_task(title="Parent", description="Parent Desc")
    child = manager.propose_task(
        title="Child",
        description="Child Desc",
        parent_id=parent.id,
    )

    assert child.id in parent.children

    manager.delete_task(child.id)

    assert child.id not in parent.children


def test_delete_task_removes_from_dependencies():
    """Test deleting task removes it from other tasks' dependencies."""
    manager = TaskTreeManager()

    task1 = manager.propose_task(title="Task 1", description="Desc 1")
    task2 = manager.propose_task(
        title="Task 2",
        description="Desc 2",
        dependencies=[task1.id],
    )

    assert task1.id in task2.dependencies

    manager.delete_task(task1.id)

    assert task1.id not in task2.dependencies


def test_clear():
    """Test clearing all tasks."""
    manager = TaskTreeManager()

    manager.propose_task(title="Task 1", description="Desc 1")
    manager.propose_task(title="Task 2", description="Desc 2")
    manager.propose_task(title="Task 3", description="Desc 3")

    assert len(manager.tasks) == 3

    manager.clear()

    assert len(manager.tasks) == 0
    assert manager.get_all_tasks() == []


def test_complex_hierarchy():
    """Test managing complex task hierarchy."""
    manager = TaskTreeManager()

    # Create a complex hierarchy:
    # root
    #   ├── child1
    #   │   ├── grandchild1
    #   │   └── grandchild2
    #   └── child2

    root = manager.propose_task(title="Root", description="Root Task")
    child1 = manager.propose_task(
        title="Child 1",
        description="Child 1 Task",
        parent_id=root.id,
    )
    child2 = manager.propose_task(
        title="Child 2",
        description="Child 2 Task",
        parent_id=root.id,
    )
    grandchild1 = manager.propose_task(
        title="Grandchild 1",
        description="Grandchild 1 Task",
        parent_id=child1.id,
    )
    grandchild2 = manager.propose_task(
        title="Grandchild 2",
        description="Grandchild 2 Task",
        parent_id=child1.id,
    )

    # Verify hierarchy
    assert len(manager.get_children(root.id)) == 2
    assert len(manager.get_children(child1.id)) == 2
    assert len(manager.get_children(child2.id)) == 0

    # Verify tree is valid
    valid, errors = manager.validate_tree()
    assert valid is True

    # Verify root tasks
    roots = manager.get_root_tasks()
    assert len(roots) == 1
    assert root in roots


def test_complex_dependencies():
    """Test managing complex task dependencies."""
    manager = TaskTreeManager()

    # Create dependency chain: D depends on C, C depends on B, B depends on A
    task_a = manager.propose_task(title="A", description="Task A")
    task_b = manager.propose_task(
        title="B",
        description="Task B",
        dependencies=[task_a.id],
    )
    task_c = manager.propose_task(
        title="C",
        description="Task C",
        dependencies=[task_b.id],
    )
    task_d = manager.propose_task(
        title="D",
        description="Task D",
        dependencies=[task_c.id],
    )

    # Verify dependencies
    assert len(manager.get_dependencies(task_d.id)) == 1
    assert len(manager.get_blocked_tasks(task_a.id)) == 1
    assert len(manager.get_blocked_tasks(task_b.id)) == 1

    # Verify no cycles
    cycles = manager.detect_cycles()
    assert len(cycles) == 0

    # Verify tree is valid
    valid, errors = manager.validate_tree()
    assert valid is True
