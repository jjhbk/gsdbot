"""Base device abstraction interface for GSDBot."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from gsdbot.models.syscall import SyscallArgs, SyscallResult


@dataclass
class DeviceCapability:
    """
    Describes a capability of a device.

    Attributes:
        name: Capability name (e.g., "read", "write", "execute")
        description: Human-readable description
        requires_args: List of required argument names
        optional_args: List of optional argument names
        metadata: Additional capability metadata
    """

    name: str
    description: str
    requires_args: list[str]
    optional_args: list[str] = None
    metadata: dict[str, Any] = None

    def __post_init__(self):
        """Initialize optional fields."""
        if self.optional_args is None:
            self.optional_args = []
        if self.metadata is None:
            self.metadata = {}


class Device(ABC):
    """
    Abstract base class for all devices.

    A device represents an interface to an external system or capability,
    such as the filesystem, web, shell, or LLM providers.

    All devices must implement:
    - execute(): Perform the device operation
    - validate_args(): Validate arguments before execution
    - get_capabilities(): Return list of supported operations
    """

    def __init__(self, device_id: str, name: str, description: str):
        """
        Initialize device.

        Args:
            device_id: Unique device identifier
            name: Human-readable device name
            description: Device description
        """
        self.device_id = device_id
        self.name = name
        self.description = description

    @abstractmethod
    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        """
        Execute a device operation.

        Args:
            operation: Operation to perform (must match a capability name)
            args: Operation arguments

        Returns:
            SyscallResult with operation result or error
        """
        pass

    @abstractmethod
    def validate_args(self, operation: str, args: SyscallArgs) -> tuple[bool, Optional[str]]:
        """
        Validate arguments for an operation.

        Args:
            operation: Operation name
            args: Arguments to validate

        Returns:
            Tuple of (is_valid, error_message)
            error_message is None if valid
        """
        pass

    @abstractmethod
    def get_capabilities(self) -> list[DeviceCapability]:
        """
        Get list of device capabilities.

        Returns:
            List of DeviceCapability objects describing what this device can do
        """
        pass

    def supports_operation(self, operation: str) -> bool:
        """
        Check if device supports an operation.

        Args:
            operation: Operation name to check

        Returns:
            True if operation is supported
        """
        capabilities = self.get_capabilities()
        return any(cap.name == operation for cap in capabilities)

    def get_capability(self, operation: str) -> Optional[DeviceCapability]:
        """
        Get capability definition for an operation.

        Args:
            operation: Operation name

        Returns:
            DeviceCapability if found, None otherwise
        """
        capabilities = self.get_capabilities()
        for cap in capabilities:
            if cap.name == operation:
                return cap
        return None

    def __repr__(self) -> str:
        """String representation."""
        return f"<{self.__class__.__name__}(id={self.device_id}, name={self.name})>"
