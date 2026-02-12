# GSDBot TUI (Terminal User Interface)

A real-time terminal user interface for monitoring and controlling the GSDBot kernel using the Textual framework.

## Features

- **Task Tree View**: Hierarchical visualization of tasks with status indicators
- **Agent View**: Real-time monitoring of agent status and activity
- **Audit Log**: Streaming view of syscalls with color-coded status
- **Inspector**: Detailed JSON view of selected tasks, agents, or system state
- **Real-time Updates**: Automatic refresh every 100ms by default
- **Keyboard Controls**: Efficient keyboard-driven navigation

## Components

### Main Application (`app.py`)

The `GSDBotTUI` class is the main application that orchestrates all views:

- Header with title and subtitle
- Footer with keyboard shortcuts
- Grid layout with 4 main sections
- Automatic refresh timer
- Keyboard bindings for common actions

### Views

#### TaskTreeView (`views/task_tree.py`)

Displays tasks in a hierarchical tree structure with:
- Status indicators (○ pending, ● in progress, ✓ completed, etc.)
- Color-coded status
- Agent assignments
- Expandable/collapsible nodes

#### AgentView (`views/agent_view.py`)

Shows agent information in a table:
- Agent ID and name
- Current role
- Status (idle, active, blocked, terminated)
- Current task assignment
- Completed task count

#### AuditLogView (`views/audit_log.py`)

Streams audit log entries with:
- Timestamp
- Agent ID
- Syscall type
- Color-coded status
- Duration
- Error details

#### Inspector (`views/inspector.py`)

Provides detailed inspection of objects:
- Syntax-highlighted JSON view
- Task details
- Agent details
- System state
- Line numbers for easy reference

## Usage

### Basic Usage

```python
from gsdbot.tui import run_tui

# Run with default configuration
run_tui()
```

### With Existing Kernel

```python
from gsdbot.kernel.core import Kernel
from gsdbot.tui import run_tui

# Create and configure kernel
kernel = Kernel(config=my_config)

# Run TUI with existing kernel
run_tui(kernel=kernel)
```

### Custom Configuration

```python
from pathlib import Path
from gsdbot.config.kernel_config import KernelConfig
from gsdbot.tui import run_tui

config = KernelConfig()
storage_path = Path.home() / ".gsdbot"

run_tui(
    config=config,
    storage_path=storage_path,
    refresh_interval=0.1,  # 100ms
)
```

### Running the Example

```bash
python -m gsdbot.tui.example
```

## Keyboard Shortcuts

- `q` - Quit the application
- `r` - Manually refresh all views
- `c` - Clear the audit log view
- `i` - Inspect the currently selected task
- `d` - Toggle dark/light mode

## Architecture

The TUI uses a reactive architecture with:

1. **Periodic Updates**: Timer-based refresh of all views
2. **Event-Driven**: Keyboard events trigger actions
3. **Separation of Concerns**: Each view is independent
4. **Reactive Properties**: Textual's reactive system for automatic updates

## Layout

```
┌─────────────────────────────────────────────┐
│              Header                         │
├───────────────────┬─────────────────────────┤
│                   │                         │
│   Task Tree       │    Agent View           │
│   (hierarchical)  │    (table)              │
│                   ├─────────────────────────┤
│                   │                         │
│                   │    Audit Log            │
│                   │    (streaming)          │
├───────────────────┴─────────────────────────┤
│              Inspector                      │
│              (detailed view)                │
├─────────────────────────────────────────────┤
│              Footer (shortcuts)             │
└─────────────────────────────────────────────┘
```

## Dependencies

- `textual` - Terminal UI framework
- `rich` - Rich text and formatting
- All GSDBot kernel components

## Performance

- Default refresh rate: 100ms (10 Hz)
- Configurable refresh interval
- Efficient updates using Textual's reactive system
- Bounded audit log (max 50 entries by default)

## Future Enhancements

Potential additions:
- Command input for direct syscall execution
- Graph visualization of task dependencies
- Performance metrics dashboard
- Log filtering and search
- Export capabilities
- Multi-kernel support
- Agent spawn/terminate controls
