# GSDBot Configuration System

This directory contains the configuration management system for GSDBot.

## Overview

The configuration system provides a flexible, type-safe way to configure the GSDBot kernel and agents using YAML files with Python dataclasses.

## Components

### 1. `kernel_config.py` - Kernel Configuration

Contains dataclasses for kernel-level settings:

- **`StateStoreConfig`**: Configuration for the event-sourced state store
  - State persistence path
  - Snapshot intervals and retention
  - Compression settings

- **`AuditConfig`**: Configuration for the audit system
  - Audit log path and retention
  - What events to log (syscalls, state changes, permissions)

- **`SchedulerConfig`**: Configuration for the agent scheduler
  - Concurrent agent limits
  - Timeout settings
  - Loop detection thresholds
  - Resource limits

- **`KernelConfig`**: Main kernel configuration combining all above

### 2. `agent_config.py` - Agent Configuration

Contains dataclasses for agent-level settings:

- **`ModelConfig`**: LLM model configuration
  - Available models list
  - Default model selection
  - Temperature and token limits

- **`PermissionConfig`**: Agent permission policies
  - Filesystem read/write permissions
  - Bash command restrictions
  - Web access controls
  - Tool and subagent permissions

- **`ResourceLimits`**: Agent resource constraints
  - Execution time limits
  - Memory limits
  - File operation limits
  - Network request limits

- **`AgentConfig`**: Main agent configuration combining all above

### 3. `default_config.yaml` - Default Configuration

YAML file containing all default settings for:
- Kernel settings (state store, audit, scheduler)
- Agent defaults (model, permissions, resources)
- Device settings (filesystem, bash, web, search)
- TUI settings (theme, layout, display)
- CLI settings (output, interactivity)
- Security settings (encryption, sandboxing)

### 4. `config.py` - Configuration Loader

Main configuration management class:

- **`Config`**: Loads and parses YAML configuration
  - Reads `default_config.yaml`
  - Merges user-provided config files
  - Expands environment variables and paths
  - Validates all settings
  - Provides typed access to all config sections

## Usage

### Load Default Configuration

```python
from gsdbot.config import Config

# Load with defaults
config = Config.default()

# Access kernel settings
print(config.kernel_config.scheduler.max_concurrent_agents)  # 5
print(config.kernel_config.log_level)  # "INFO"

# Access agent settings
print(config.agent_config.model.default_model)  # "ollama/llama3"
print(config.agent_config.permissions.allow_bash)  # True
```

### Load Custom Configuration

```python
from pathlib import Path
from gsdbot.config import Config

# Load from file
config = Config.from_file(Path("~/.gsdbot/config.yaml"))

# Load from dictionary
config = Config.from_dict({
    "kernel": {
        "log_level": "DEBUG",
        "scheduler": {
            "max_concurrent_agents": 10
        }
    }
})
```

### Access Device Configuration

```python
# Get filesystem device config
fs_config = config.get_device_config("filesystem")
working_dir = fs_config["working_directory"]

# Get web device config
web_config = config.get_device_config("web")
timeout = web_config["timeout_seconds"]
```

### Access TUI/CLI Configuration

```python
# Get TUI settings
tui_config = config.get_tui_config()
theme = tui_config["theme"]["name"]

# Get CLI settings
cli_config = config.get_cli_config()
color = cli_config["color"]
```

## Configuration File Format

User configuration files can override any default settings:

```yaml
# ~/.gsdbot/config.yaml
kernel:
  log_level: DEBUG
  scheduler:
    max_concurrent_agents: 10

agent:
  model:
    default_model: ollama/llama3
    temperature: 0.5
  permissions:
    allow_filesystem_write: true
    filesystem_write_paths:
      - /home/user/projects
```

## Environment Variables

Paths in configuration files support environment variable expansion:

```yaml
kernel:
  state_store:
    path: $HOME/.gsdbot/state  # Expands $HOME

agent:
  permissions:
    filesystem_write_paths:
      - $PROJECT_DIR/output  # Expands $PROJECT_DIR
```

## Validation

All configuration dataclasses include validation in `__post_init__`:
- Log levels must be valid (DEBUG, INFO, WARNING, ERROR, CRITICAL)
- Temperature must be between 0 and 2
- Timeouts and limits must be positive
- Default model must be in available models list

Invalid configurations raise `ValueError` with descriptive messages.

## Type Safety

All configuration classes use Python dataclasses with type hints, providing:
- IDE autocomplete
- Static type checking with mypy
- Runtime type validation via Pydantic (if needed)

## Testing

Run the configuration tests:

```bash
python test_config.py
```

This validates:
- Default configuration loads correctly
- All config sections are accessible
- Validation catches invalid settings
