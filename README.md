# GSDBot

A kernel-based operating system for AI agents with safety-first design.

## Overview

GSDBot provides a robust, secure, and scalable platform for running AI agents with:

- **Kernel-based Architecture**: Centralized control and safety enforcement
- **System Call Interface**: Controlled operations through a well-defined API
- **Device Abstraction Layer**: Clean interface to LLMs, search engines, and tools
- **Permission System**: Fine-grained access control and security policies
- **Event Sourcing**: Complete audit trail of all agent operations
- **Task Tree Management**: Hierarchical task organization with parent-child relationships
- **Interactive TUI**: Real-time monitoring and control interface

## Installation

```bash
pip install -r requirements.txt
pip install -e .
```

## Quick Start

```bash
# Run GSDBot with the TUI
gsdbot --tui

# Run a specific agent
gsdbot --agent my_agent.yaml

# Run in headless mode
gsdbot --headless
```

## Configuration

GSDBot uses a flexible YAML-based configuration system that allows you to customize kernel settings, agent behavior, permissions, and device configurations.

Tool usage patterns (search, web fetch, curl, bash/rg workflows): `docs/TOOLING_WORKFLOWS.md`

### Configuration Files

GSDBot looks for configuration files in the following order:

1. Default configuration: `gsdbot/config/default_config.yaml` (built-in)
2. User configuration: `~/.gsdbot/config.yaml` (optional)
3. Project configuration: `./gsdbot_config.yaml` (optional)
4. Command-line specified: `--config <path>` (optional)

Settings from later files override earlier ones using deep merge.

### Basic Configuration

Create a `~/.gsdbot/config.yaml` file to customize settings:

```yaml
# Kernel settings
kernel:
  log_level: INFO  # DEBUG, INFO, WARNING, ERROR, CRITICAL
  scheduler:
    max_concurrent_agents: 5
    default_timeout_seconds: 300

# Agent default settings
agent:
  model:
    default_model: claude-3-5-sonnet-20241022
    temperature: 0.7
    max_tokens: 4096
  permissions:
    allow_filesystem_write: false
    allow_bash: true
    require_approval_for_destructive_ops: true
```

### LLM Provider Configuration

#### Anthropic (Claude)

```yaml
agent:
  model:
    available_models:
      - claude-3-5-sonnet-20241022
      - claude-3-opus-20240229
      - claude-3-haiku-20240307
    default_model: claude-3-5-sonnet-20241022
    temperature: 0.7
    max_tokens: 4096
    timeout_seconds: 60
```

Set your API key as an environment variable:
```bash
export ANTHROPIC_API_KEY="your-api-key-here"
```

#### OpenAI (GPT)

```yaml
agent:
  model:
    available_models:
      - gpt-4-turbo-preview
      - gpt-4
      - gpt-3.5-turbo
    default_model: gpt-4-turbo-preview
    temperature: 0.7
    max_tokens: 4096
    timeout_seconds: 60
```

Set your API key as an environment variable:
```bash
export OPENAI_API_KEY="your-api-key-here"
```

#### Ollama (Local Models)

```yaml
agent:
  model:
    available_models:
      - ollama/llama3
      - ollama/mistral
      - ollama/codellama
    default_model: ollama/llama3
    temperature: 0.7
    max_tokens: 4096
    timeout_seconds: 120  # Local models may need more time
```

Ensure Ollama is running:
```bash
ollama serve
```

#### Mixed Provider Setup

You can configure multiple providers simultaneously:

```yaml
agent:
  model:
    available_models:
      # Anthropic
      - claude-3-5-sonnet-20241022
      - claude-3-opus-20240229
      # OpenAI
      - gpt-4-turbo-preview
      - gpt-4
      # Local
      - ollama/llama3
    default_model: claude-3-5-sonnet-20241022
```

### Permission Configuration

Control what agents can and cannot do:

```yaml
agent:
  permissions:
    # Filesystem access
    allow_filesystem_read: true
    allow_filesystem_write: false
    filesystem_write_paths:
      - /home/user/projects/output  # Only allow writes here

    # Bash execution
    allow_bash: true
    bash_blocked_commands:
      - rm -rf /
      - dd
      - mkfs
      - shutdown

    # Web access
    allow_web_fetch: true
    allow_web_search: true
    web_max_requests_per_minute: 10
    web_blocked_domains:
      - malicious-site.com

    # Agent capabilities
    allow_code_execution: false
    allow_subagent_creation: false
    max_subagents: 3

    # Safety
    require_approval_for_destructive_ops: true
```

### Resource Limits

Set limits to prevent runaway agents:

```yaml
agent:
  resources:
    max_execution_time_seconds: 300  # 5 minutes
    max_memory_mb: 1024              # 1 GB
    max_file_operations: 1000
    max_network_requests: 100

kernel:
  scheduler:
    max_concurrent_agents: 5
    enable_loop_detection: true
    loop_detection_threshold: 100
```

### Device Configuration

Configure how agents interact with external systems:

```yaml
devices:
  filesystem:
    working_directory: ~/.gsdbot/workspace
    max_file_size_mb: 100

  bash:
    shell: /bin/bash
    timeout_seconds: 60
    max_output_size_kb: 1024

  web:
    timeout_seconds: 30
    max_response_size_mb: 10
    verify_ssl: true

  search:
    provider: duckduckgo  # duckduckgo, google, bing
    max_results: 10
    safe_search: true
```

### Audit and State Management

Configure audit logging and state persistence:

```yaml
kernel:
  # State store (event sourcing)
  state_store:
    path: ~/.gsdbot/state
    snapshot_interval_seconds: 300  # 5 minutes
    max_snapshots: 10
    enable_compression: true

  # Audit system
  audit:
    enabled: true
    path: ~/.gsdbot/audit
    retention_days: 90
    log_syscalls: true
    log_state_changes: true
    log_permission_checks: true
```

### Environment Variables

GSDBot supports environment variable expansion in configuration files:

```yaml
kernel:
  state_store:
    path: $HOME/.gsdbot/state  # Expands to /home/user/.gsdbot/state

agent:
  permissions:
    filesystem_write_paths:
      - $PROJECT_DIR/output      # Expands $PROJECT_DIR
      - ~/documents               # Expands ~ to home directory
```

### Configuration Profiles

Create different configuration profiles for different use cases:

**Development profile** (`dev_config.yaml`):
```yaml
kernel:
  log_level: DEBUG
  debug_mode: true

agent:
  model:
    default_model: claude-3-haiku-20240307  # Faster, cheaper for dev
  permissions:
    allow_filesystem_write: true
    require_approval_for_destructive_ops: false
```

**Production profile** (`prod_config.yaml`):
```yaml
kernel:
  log_level: WARNING
  debug_mode: false

agent:
  model:
    default_model: claude-3-5-sonnet-20241022
  permissions:
    allow_filesystem_write: false
    require_approval_for_destructive_ops: true
  resources:
    max_execution_time_seconds: 600
```

Use with:
```bash
gsdbot --config dev_config.yaml
gsdbot --config prod_config.yaml
```

### Programmatic Configuration

You can also configure GSDBot programmatically in Python:

```python
from gsdbot.config import Config
from pathlib import Path

# Load from file
config = Config.from_file(Path("~/.gsdbot/config.yaml"))

# Load from dictionary
config = Config.from_dict({
    "kernel": {
        "log_level": "DEBUG",
        "scheduler": {
            "max_concurrent_agents": 10
        }
    },
    "agent": {
        "model": {
            "default_model": "gpt-4"
        }
    }
})

# Access settings
print(config.kernel_config.log_level)  # "DEBUG"
print(config.agent_config.model.default_model)  # "gpt-4"
```

## Development

```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Format code
black gsdbot tests
ruff check gsdbot tests

# Type check
mypy gsdbot
```

## Project Structure

```
gsdbot/
├── kernel/          # Core kernel orchestration
├── syscalls/        # System call implementations
├── devices/         # Device abstraction layer
├── permissions/     # Security and permissions
├── config/          # Configuration management
├── tui/            # Terminal user interface
└── cli/            # Command-line interface

tests/
├── unit/           # Unit tests
└── integration/    # Integration tests
```

## License

MIT
