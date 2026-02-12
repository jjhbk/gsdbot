"""
Agent Configuration - Settings for individual agents.

This module defines the AgentConfig dataclass that holds agent-specific
settings including model selection, temperature, and permission policies.
"""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ModelConfig:
    """Configuration for LLM model selection and parameters."""

    available_models: List[str] = field(
        default_factory=lambda: [
            "ollama/llama3.1",
            "ollama/mistral",
            "ollama/codellama",
            "claude-3-5-sonnet-20241022",
            "claude-3-opus-20240229",
            "claude-3-haiku-20240307",
            "gpt-4-turbo-preview",
            "gpt-4",
            "gpt-3.5-turbo",
        ]
    )
    default_model: str = "ollama/llama3.1"
    temperature: float = 0.7
    max_tokens: int = 4096
    timeout_seconds: int = 60


@dataclass
class PermissionConfig:
    """Configuration for agent permissions."""

    # Filesystem permissions
    allow_filesystem_read: bool = True
    allow_filesystem_write: bool = False
    filesystem_read_paths: List[str] = field(default_factory=lambda: [])
    filesystem_write_paths: List[str] = field(default_factory=lambda: [])

    # Bash permissions
    allow_bash: bool = True
    bash_blocked_commands: List[str] = field(
        default_factory=lambda: [
            "rm -rf /",
            "dd",
            "mkfs",
            "fdisk",
            "shutdown",
            "reboot",
            "init",
        ]
    )
    bash_allowed_commands: Optional[List[str]] = None  # None = all allowed except blocked

    # Web permissions
    allow_web_fetch: bool = True
    allow_web_search: bool = True
    web_allowed_domains: Optional[List[str]] = None  # None = all domains allowed
    web_blocked_domains: List[str] = field(default_factory=list)
    web_max_requests_per_minute: int = 10

    # Tool permissions
    allow_code_execution: bool = False
    allow_subagent_creation: bool = False
    max_subagents: int = 3

    # General
    require_approval_for_destructive_ops: bool = True


@dataclass
class ResourceLimits:
    """Resource limits for agent execution."""

    max_execution_time_seconds: int = 300  # 5 minutes
    max_memory_mb: int = 1024  # 1 GB
    max_file_operations: int = 1000
    max_network_requests: int = 100


@dataclass
class AgentConfig:
    """
    Main agent configuration.

    This dataclass contains all agent-level settings including:
    - Model selection and parameters
    - Permission policies
    - Resource limits
    """

    name: str = "default-agent"
    description: str = "A general-purpose AI agent"
    model: ModelConfig = field(default_factory=ModelConfig)
    permissions: PermissionConfig = field(default_factory=PermissionConfig)
    resources: ResourceLimits = field(default_factory=ResourceLimits)
    enabled: bool = True
    auto_approve_safe_operations: bool = False

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        if not self.name:
            raise ValueError("Agent name cannot be empty")

        if self.model.temperature < 0 or self.model.temperature > 2:
            raise ValueError("temperature must be between 0 and 2")

        if self.model.max_tokens < 1:
            raise ValueError("max_tokens must be positive")

        if self.model.default_model not in self.model.available_models:
            raise ValueError(
                f"default_model '{self.model.default_model}' not in available_models"
            )

        if self.resources.max_execution_time_seconds < 1:
            raise ValueError("max_execution_time_seconds must be positive")

        if self.permissions.max_subagents < 0:
            raise ValueError("max_subagents cannot be negative")
