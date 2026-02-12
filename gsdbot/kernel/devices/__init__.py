"""
Device Abstraction Layer - Interface to external services.

Provides device drivers for:
- File systems (read, write, list, stat, search)
- Shell execution (bash commands)
- Web access (HTTP fetch)
- Search engines (DuckDuckGo)
"""

from gsdbot.kernel.devices.base import Device, DeviceCapability
from gsdbot.kernel.devices.bash import BashDevice
from gsdbot.kernel.devices.filesystem import FilesystemDevice
from gsdbot.kernel.devices.search import SearchDevice
from gsdbot.kernel.devices.web import WebDevice

__all__ = [
    "Device",
    "DeviceCapability",
    "FilesystemDevice",
    "BashDevice",
    "WebDevice",
    "SearchDevice",
]
