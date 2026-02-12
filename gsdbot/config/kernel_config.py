"""
Kernel Configuration - Settings for the GSDBot kernel.

This module defines the KernelConfig dataclass that holds all kernel-level
configuration including state store, audit, and scheduler parameters.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class StateStoreConfig:
    """Configuration for the kernel state store."""

    path: Path = field(default_factory=lambda: Path.home() / ".gsdbot" / "state")
    snapshot_interval_seconds: int = 300  # 5 minutes
    max_snapshots: int = 10
    enable_compression: bool = True


@dataclass
class AuditConfig:
    """Configuration for the audit system."""

    enabled: bool = True
    path: Path = field(default_factory=lambda: Path.home() / ".gsdbot" / "audit")
    retention_days: int = 90
    log_syscalls: bool = True
    log_state_changes: bool = True
    log_permission_checks: bool = True


@dataclass
class SchedulerConfig:
    """Configuration for the kernel scheduler."""

    max_concurrent_agents: int = 5
    default_timeout_seconds: int = 300  # 5 minutes
    max_timeout_seconds: int = 3600  # 1 hour
    enable_loop_detection: bool = True
    loop_detection_threshold: int = 100  # Max iterations before flagging
    enable_resource_limits: bool = True
    max_memory_mb_per_agent: Optional[int] = 1024  # 1 GB


@dataclass
class KernelConfig:
    """
    Main kernel configuration.

    This dataclass contains all kernel-level settings including:
    - State store configuration
    - Audit system settings
    - Scheduler parameters
    """

    state_store: StateStoreConfig = field(default_factory=StateStoreConfig)
    audit: AuditConfig = field(default_factory=AuditConfig)
    scheduler: SchedulerConfig = field(default_factory=SchedulerConfig)
    debug_mode: bool = False
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        if self.scheduler.max_concurrent_agents < 1:
            raise ValueError("max_concurrent_agents must be at least 1")

        if self.scheduler.default_timeout_seconds < 1:
            raise ValueError("default_timeout_seconds must be positive")

        if self.scheduler.max_timeout_seconds < self.scheduler.default_timeout_seconds:
            raise ValueError(
                "max_timeout_seconds must be >= default_timeout_seconds"
            )

        if self.audit.retention_days < 1:
            raise ValueError("retention_days must be at least 1")

        if self.log_level not in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
            raise ValueError(f"Invalid log_level: {self.log_level}")
