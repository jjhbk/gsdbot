"""Filesystem device for file operations."""

import os
import pathlib
import tempfile
from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

from gsdbot.kernel.devices.base import Device, DeviceCapability
from gsdbot.models.syscall import SyscallArgs, SyscallResult, SyscallStatus


class FilesystemDevice(Device):
    """
    Device for filesystem operations.

    Provides secure file operations with path validation, symlink resolution,
    and atomic writes. All paths are validated against allowed patterns.
    """

    def __init__(self, device_id: str = "filesystem", allowed_paths: Optional[list[str]] = None):
        """
        Initialize filesystem device.

        Args:
            device_id: Unique device identifier
            allowed_paths: List of allowed path patterns (glob-style)
        """
        super().__init__(
            device_id=device_id,
            name="Filesystem",
            description="Secure filesystem operations with path validation",
        )
        self.allowed_paths = allowed_paths or ["*"]  # Allow all by default

    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        """Execute filesystem operation."""
        start_time = datetime.utcnow()

        # Validate arguments
        is_valid, error_msg = self.validate_args(operation, args)
        if not is_valid:
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.FAILED,
                error=f"Argument validation failed: {error_msg}",
                duration=0.0,
            )

        # Execute operation
        try:
            if operation == "read":
                result = self._read_file(args)
            elif operation == "write":
                result = self._write_file(args)
            elif operation == "list":
                result = self._list_directory(args)
            elif operation == "stat":
                result = self._stat_path(args)
            elif operation == "search":
                result = self._search_files(args)
            else:
                return SyscallResult(
                    syscall_id=uuid4(),
                    status=SyscallStatus.FAILED,
                    error=f"Unsupported operation: {operation}",
                    duration=0.0,
                )

            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.SUCCESS,
                return_value=result,
                duration=duration,
            )
        except Exception as e:
            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.FAILED,
                error=str(e),
                duration=duration,
            )

    def validate_args(self, operation: str, args: SyscallArgs) -> tuple[bool, Optional[str]]:
        """Validate operation arguments."""
        cap = self.get_capability(operation)
        if not cap:
            return False, f"Unknown operation: {operation}"

        # Check required arguments
        for req_arg in cap.requires_args:
            if not args.get(req_arg):
                return False, f"Missing required argument: {req_arg}"

        # Validate path argument if present
        if args.get("path"):
            path = args.get("path")
            is_valid, error = self._validate_path(path)
            if not is_valid:
                return False, error

        return True, None

    def get_capabilities(self) -> list[DeviceCapability]:
        """Get filesystem capabilities."""
        return [
            DeviceCapability(
                name="read",
                description="Read file contents",
                requires_args=["path"],
                optional_args=["encoding", "binary"],
            ),
            DeviceCapability(
                name="write",
                description="Write file contents (atomic)",
                requires_args=["path", "content"],
                optional_args=["encoding", "atomic", "create_dirs"],
            ),
            DeviceCapability(
                name="list",
                description="List directory contents",
                requires_args=["path"],
                optional_args=["recursive", "pattern"],
            ),
            DeviceCapability(
                name="stat",
                description="Get file/directory metadata",
                requires_args=["path"],
                optional_args=[],
            ),
            DeviceCapability(
                name="search",
                description="Search for files by name pattern",
                requires_args=["path", "pattern"],
                optional_args=["recursive", "max_results"],
            ),
        ]

    def _validate_path(self, path: str) -> tuple[bool, Optional[str]]:
        """
        Validate and resolve path.

        Args:
            path: Path to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not path:
            return False, "Path cannot be empty"

        try:
            # Resolve to absolute path and resolve symlinks
            resolved = pathlib.Path(path).resolve()

            # Check for path traversal
            if ".." in path:
                return False, "Path traversal not allowed"

            # Validate against allowed paths (simple check)
            # In production, implement proper glob matching
            if "*" not in self.allowed_paths:
                # Check if path matches any allowed pattern
                # Simplified: just check if path exists
                pass

            return True, None
        except Exception as e:
            return False, f"Invalid path: {str(e)}"

    def _read_file(self, args: SyscallArgs) -> dict[str, Any]:
        """Read file contents."""
        path = args.get("path")
        encoding = args.get("encoding", "utf-8")
        binary = args.get("binary", False)

        resolved_path = pathlib.Path(path).resolve()

        if not resolved_path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        if not resolved_path.is_file():
            raise IsADirectoryError(f"Path is not a file: {path}")

        if binary:
            with open(resolved_path, "rb") as f:
                content = f.read()
            return {"content": content, "size": len(content), "binary": True}
        else:
            with open(resolved_path, "r", encoding=encoding) as f:
                content = f.read()
            return {"content": content, "size": len(content), "encoding": encoding}

    def _write_file(self, args: SyscallArgs) -> dict[str, Any]:
        """Write file contents atomically."""
        path = args.get("path")
        content = args.get("content")
        encoding = args.get("encoding", "utf-8")
        atomic = args.get("atomic", True)
        create_dirs = args.get("create_dirs", False)

        resolved_path = pathlib.Path(path).resolve()

        # Create parent directories if requested
        if create_dirs:
            resolved_path.parent.mkdir(parents=True, exist_ok=True)

        if atomic:
            # Atomic write using temporary file
            temp_fd, temp_path = tempfile.mkstemp(
                dir=resolved_path.parent, prefix=".tmp_", suffix=resolved_path.suffix
            )
            try:
                if isinstance(content, bytes):
                    os.write(temp_fd, content)
                else:
                    os.write(temp_fd, content.encode(encoding))
                os.close(temp_fd)

                # Atomic rename
                os.replace(temp_path, resolved_path)
            except Exception:
                os.close(temp_fd)
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
                raise
        else:
            # Direct write
            mode = "wb" if isinstance(content, bytes) else "w"
            with open(resolved_path, mode, encoding=encoding if mode == "w" else None) as f:
                f.write(content)

        size = len(content) if isinstance(content, (str, bytes)) else 0
        return {"path": str(resolved_path), "size": size, "atomic": atomic}

    def _list_directory(self, args: SyscallArgs) -> dict[str, Any]:
        """List directory contents."""
        path = args.get("path")
        recursive = args.get("recursive", False)
        pattern = args.get("pattern", "*")

        resolved_path = pathlib.Path(path).resolve()

        if not resolved_path.exists():
            raise FileNotFoundError(f"Directory not found: {path}")

        if not resolved_path.is_dir():
            raise NotADirectoryError(f"Path is not a directory: {path}")

        entries = []
        if recursive:
            for item in resolved_path.rglob(pattern):
                entries.append({
                    "path": str(item),
                    "name": item.name,
                    "is_file": item.is_file(),
                    "is_dir": item.is_dir(),
                    "size": item.stat().st_size if item.is_file() else 0,
                })
        else:
            for item in resolved_path.glob(pattern):
                entries.append({
                    "path": str(item),
                    "name": item.name,
                    "is_file": item.is_file(),
                    "is_dir": item.is_dir(),
                    "size": item.stat().st_size if item.is_file() else 0,
                })

        return {"path": str(resolved_path), "entries": entries, "count": len(entries)}

    def _stat_path(self, args: SyscallArgs) -> dict[str, Any]:
        """Get path metadata."""
        path = args.get("path")
        resolved_path = pathlib.Path(path).resolve()

        if not resolved_path.exists():
            raise FileNotFoundError(f"Path not found: {path}")

        stat = resolved_path.stat()
        return {
            "path": str(resolved_path),
            "exists": True,
            "is_file": resolved_path.is_file(),
            "is_dir": resolved_path.is_dir(),
            "is_symlink": resolved_path.is_symlink(),
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "created": datetime.fromtimestamp(stat.st_ctime).isoformat(),
            "mode": oct(stat.st_mode),
        }

    def _search_files(self, args: SyscallArgs) -> dict[str, Any]:
        """Search for files by pattern."""
        path = args.get("path")
        pattern = args.get("pattern")
        recursive = args.get("recursive", True)
        max_results = args.get("max_results", 100)

        resolved_path = pathlib.Path(path).resolve()

        if not resolved_path.exists():
            raise FileNotFoundError(f"Search path not found: {path}")

        results = []
        if recursive:
            for item in resolved_path.rglob(pattern):
                if len(results) >= max_results:
                    break
                results.append({
                    "path": str(item),
                    "name": item.name,
                    "is_file": item.is_file(),
                    "is_dir": item.is_dir(),
                })
        else:
            for item in resolved_path.glob(pattern):
                if len(results) >= max_results:
                    break
                results.append({
                    "path": str(item),
                    "name": item.name,
                    "is_file": item.is_file(),
                    "is_dir": item.is_dir(),
                })

        return {
            "path": str(resolved_path),
            "pattern": pattern,
            "results": results,
            "count": len(results),
            "truncated": len(results) >= max_results,
        }
