"""
Configuration Management - Main configuration loader and parser.

This module provides the Config class that loads and parses YAML configuration
files and creates KernelConfig and AgentConfig instances.
"""

import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from gsdbot.config.agent_config import (
    AgentConfig,
    ModelConfig,
    PermissionConfig,
    ResourceLimits,
)
from gsdbot.config.kernel_config import (
    AuditConfig,
    KernelConfig,
    SchedulerConfig,
    StateStoreConfig,
)


class ConfigError(Exception):
    """Exception raised for configuration errors."""

    pass


class Config:
    """
    Main configuration manager for GSDBot.

    Loads configuration from YAML files and environment variables,
    providing validated KernelConfig and AgentConfig instances.
    """

    def __init__(
        self,
        config_path: Optional[Path] = None,
        override_dict: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        Initialize configuration.

        Args:
            config_path: Path to YAML config file. If None, uses default config.
            override_dict: Dictionary of config overrides (for testing/programmatic use).
        """
        self.config_path = config_path
        self._raw_config: Dict[str, Any] = {}
        self._load_config(override_dict)

        # Parse and validate configurations
        self.kernel_config = self._parse_kernel_config()
        self.agent_config = self._parse_agent_config()

    def _load_config(self, override_dict: Optional[Dict[str, Any]] = None) -> None:
        """Load configuration from file and apply overrides."""
        # Load default config
        default_config_path = Path(__file__).parent / "default_config.yaml"
        if default_config_path.exists():
            with open(default_config_path, "r") as f:
                self._raw_config = yaml.safe_load(f) or {}
        else:
            raise ConfigError(f"Default config not found: {default_config_path}")

        # Load user config if provided
        if self.config_path and self.config_path.exists():
            with open(self.config_path, "r") as f:
                user_config = yaml.safe_load(f) or {}
                self._deep_merge(self._raw_config, user_config)

        # Apply overrides
        if override_dict:
            self._deep_merge(self._raw_config, override_dict)

        # Expand environment variables and ~ in paths
        self._expand_paths(self._raw_config)

    def _deep_merge(self, base: Dict[str, Any], update: Dict[str, Any]) -> None:
        """Recursively merge update dict into base dict."""
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value

    def _expand_paths(self, config: Dict[str, Any]) -> None:
        """Recursively expand ~ and environment variables in path strings."""
        for key, value in config.items():
            if isinstance(value, str):
                if "~" in value or "$" in value:
                    expanded = os.path.expanduser(os.path.expandvars(value))
                    config[key] = expanded
            elif isinstance(value, dict):
                self._expand_paths(value)
            elif isinstance(value, list):
                config[key] = [
                    (
                        os.path.expanduser(os.path.expandvars(item))
                        if isinstance(item, str) and ("~" in item or "$" in item)
                        else item
                    )
                    for item in value
                ]

    def _parse_kernel_config(self) -> KernelConfig:
        """Parse kernel configuration from raw config."""
        kernel_dict = self._raw_config.get("kernel", {})

        # Parse state store config
        state_store_dict = kernel_dict.get("state_store", {})
        state_store = StateStoreConfig(
            path=Path(state_store_dict.get("path", Path.home() / ".gsdbot" / "state")),
            snapshot_interval_seconds=state_store_dict.get("snapshot_interval_seconds", 300),
            max_snapshots=state_store_dict.get("max_snapshots", 10),
            enable_compression=state_store_dict.get("enable_compression", True),
        )

        # Parse audit config
        audit_dict = kernel_dict.get("audit", {})
        audit = AuditConfig(
            enabled=audit_dict.get("enabled", True),
            path=Path(audit_dict.get("path", Path.home() / ".gsdbot" / "audit")),
            retention_days=audit_dict.get("retention_days", 90),
            log_syscalls=audit_dict.get("log_syscalls", True),
            log_state_changes=audit_dict.get("log_state_changes", True),
            log_permission_checks=audit_dict.get("log_permission_checks", True),
        )

        # Parse scheduler config
        scheduler_dict = kernel_dict.get("scheduler", {})
        scheduler = SchedulerConfig(
            max_concurrent_agents=scheduler_dict.get("max_concurrent_agents", 5),
            default_timeout_seconds=scheduler_dict.get("default_timeout_seconds", 300),
            max_timeout_seconds=scheduler_dict.get("max_timeout_seconds", 3600),
            enable_loop_detection=scheduler_dict.get("enable_loop_detection", True),
            loop_detection_threshold=scheduler_dict.get("loop_detection_threshold", 100),
            enable_resource_limits=scheduler_dict.get("enable_resource_limits", True),
            max_memory_mb_per_agent=scheduler_dict.get("max_memory_mb_per_agent", 1024),
        )

        # Create kernel config
        return KernelConfig(
            state_store=state_store,
            audit=audit,
            scheduler=scheduler,
            debug_mode=kernel_dict.get("debug_mode", False),
            log_level=kernel_dict.get("log_level", "INFO"),
        )

    def _parse_agent_config(self) -> AgentConfig:
        """Parse agent configuration from raw config."""
        agent_dict = self._raw_config.get("agent", {})

        # Parse model config
        model_dict = agent_dict.get("model", {})
        model = ModelConfig(
            available_models=model_dict.get(
                "available_models",
                [
                    "ollama/llama3.1",
                    "ollama/mistral",
                    "ollama/codellama",
                    "claude-3-5-sonnet-20241022",
                    "claude-3-opus-20240229",
                    "claude-3-haiku-20240307",
                    "gpt-4-turbo-preview",
                    "gpt-4",
                    "gpt-3.5-turbo",
                ],
            ),
            default_model=model_dict.get("default_model", "ollama/llama3.1"),
            temperature=model_dict.get("temperature", 0.7),
            max_tokens=model_dict.get("max_tokens", 4096),
            timeout_seconds=model_dict.get("timeout_seconds", 60),
        )

        # Parse permissions config
        perms_dict = agent_dict.get("permissions", {})
        permissions = PermissionConfig(
            allow_filesystem_read=perms_dict.get("allow_filesystem_read", True),
            allow_filesystem_write=perms_dict.get("allow_filesystem_write", False),
            filesystem_read_paths=perms_dict.get("filesystem_read_paths", []),
            filesystem_write_paths=perms_dict.get("filesystem_write_paths", []),
            allow_bash=perms_dict.get("allow_bash", True),
            bash_blocked_commands=perms_dict.get(
                "bash_blocked_commands",
                [
                    "rm -rf /",
                    "dd",
                    "mkfs",
                    "fdisk",
                    "shutdown",
                    "reboot",
                    "init",
                ],
            ),
            bash_allowed_commands=perms_dict.get("bash_allowed_commands", None),
            allow_web_fetch=perms_dict.get("allow_web_fetch", True),
            allow_web_search=perms_dict.get("allow_web_search", True),
            web_allowed_domains=perms_dict.get("web_allowed_domains", None),
            web_blocked_domains=perms_dict.get("web_blocked_domains", []),
            web_max_requests_per_minute=perms_dict.get("web_max_requests_per_minute", 10),
            allow_code_execution=perms_dict.get("allow_code_execution", False),
            allow_subagent_creation=perms_dict.get("allow_subagent_creation", False),
            max_subagents=perms_dict.get("max_subagents", 3),
            require_approval_for_destructive_ops=perms_dict.get(
                "require_approval_for_destructive_ops", True
            ),
        )

        # Parse resource limits
        resources_dict = agent_dict.get("resources", {})
        resources = ResourceLimits(
            max_execution_time_seconds=resources_dict.get("max_execution_time_seconds", 300),
            max_memory_mb=resources_dict.get("max_memory_mb", 1024),
            max_file_operations=resources_dict.get("max_file_operations", 1000),
            max_network_requests=resources_dict.get("max_network_requests", 100),
        )

        # Create agent config
        return AgentConfig(
            name=agent_dict.get("name", "default-agent"),
            description=agent_dict.get("description", "A general-purpose AI agent"),
            model=model,
            permissions=permissions,
            resources=resources,
            enabled=agent_dict.get("enabled", True),
            auto_approve_safe_operations=agent_dict.get("auto_approve_safe_operations", False),
        )

    def get_device_config(self, device_name: str) -> Dict[str, Any]:
        """
        Get configuration for a specific device.

        Args:
            device_name: Name of the device (e.g., 'filesystem', 'bash', 'web').

        Returns:
            Dictionary containing device-specific configuration.
        """
        devices = self._raw_config.get("devices", {})
        return devices.get(device_name, {})

    def get_tui_config(self) -> Dict[str, Any]:
        """Get TUI configuration."""
        return self._raw_config.get("tui", {})

    def get_cli_config(self) -> Dict[str, Any]:
        """Get CLI configuration."""
        return self._raw_config.get("cli", {})

    def get_security_config(self) -> Dict[str, Any]:
        """Get security configuration."""
        return self._raw_config.get("security", {})

    @classmethod
    def from_file(cls, config_path: Path) -> "Config":
        """
        Load configuration from a file.

        Args:
            config_path: Path to the YAML configuration file.

        Returns:
            Config instance with loaded configuration.
        """
        return cls(config_path=config_path)

    @classmethod
    def from_dict(cls, config_dict: Dict[str, Any]) -> "Config":
        """
        Create configuration from a dictionary.

        Args:
            config_dict: Dictionary containing configuration.

        Returns:
            Config instance with provided configuration.
        """
        return cls(override_dict=config_dict)

    @classmethod
    def default(cls) -> "Config":
        """
        Create configuration with default settings.

        Returns:
            Config instance with default configuration.
        """
        return cls()
