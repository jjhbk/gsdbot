"""Web device for HTTP fetch operations."""

from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

try:
    import requests
except ImportError:
    requests = None

from gsdbot.kernel.devices.base import Device, DeviceCapability
from gsdbot.models.syscall import SyscallArgs, SyscallResult, SyscallStatus


class WebDevice(Device):
    """
    Device for HTTP web requests.

    Provides secure HTTP fetch operations with size limits, timeout enforcement,
    and proper error handling. Uses requests library for HTTP operations.
    """

    def __init__(
        self,
        device_id: str = "web",
        default_timeout: int = 30,
        max_timeout: int = 120,
        max_size_mb: int = 10,
        allowed_domains: Optional[list[str]] = None,
    ):
        """
        Initialize web device.

        Args:
            device_id: Unique device identifier
            default_timeout: Default request timeout in seconds
            max_timeout: Maximum allowed timeout in seconds
            max_size_mb: Maximum response size in megabytes
            allowed_domains: List of allowed domains (None = all allowed)
        """
        super().__init__(
            device_id=device_id,
            name="Web",
            description="HTTP fetch operations with security constraints",
        )
        self.default_timeout = default_timeout
        self.max_timeout = max_timeout
        self.max_size_bytes = max_size_mb * 1024 * 1024
        self.allowed_domains = allowed_domains

        if requests is None:
            raise ImportError("requests library is required for WebDevice")

    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        """Execute web operation."""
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
            if operation == "fetch":
                result = self._fetch_url(args)
            elif operation == "get":
                result = self._http_get(args)
            elif operation == "post":
                result = self._http_post(args)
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
        except requests.exceptions.Timeout:
            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.TIMEOUT,
                error="Request timed out",
                duration=duration,
            )
        except requests.exceptions.RequestException as e:
            duration = (datetime.utcnow() - start_time).total_seconds()
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.FAILED,
                error=f"HTTP request failed: {str(e)}",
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

        # Validate URL
        url = args.get("url")
        if url:
            is_valid, error = self._validate_url(url)
            if not is_valid:
                return False, error

        # Validate timeout
        timeout = args.get("timeout", self.default_timeout)
        if timeout > self.max_timeout:
            return False, f"Timeout exceeds maximum: {timeout} > {self.max_timeout}"

        return True, None

    def get_capabilities(self) -> list[DeviceCapability]:
        """Get web capabilities."""
        return [
            DeviceCapability(
                name="fetch",
                description="Fetch URL content (alias for GET)",
                requires_args=["url"],
                optional_args=["timeout", "headers", "follow_redirects"],
            ),
            DeviceCapability(
                name="get",
                description="HTTP GET request",
                requires_args=["url"],
                optional_args=["timeout", "headers", "params"],
            ),
            DeviceCapability(
                name="post",
                description="HTTP POST request",
                requires_args=["url"],
                optional_args=["timeout", "headers", "data", "json"],
            ),
        ]

    def _validate_url(self, url: str) -> tuple[bool, Optional[str]]:
        """
        Validate URL for safety.

        Args:
            url: URL to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not url:
            return False, "URL cannot be empty"

        # Basic URL validation
        if not url.startswith(("http://", "https://")):
            return False, "URL must start with http:// or https://"

        # Check domain whitelist if configured
        if self.allowed_domains is not None:
            from urllib.parse import urlparse

            parsed = urlparse(url)
            domain = parsed.netloc.lower()

            # Check if domain matches any allowed pattern
            allowed = False
            for allowed_domain in self.allowed_domains:
                if domain == allowed_domain or domain.endswith(f".{allowed_domain}"):
                    allowed = True
                    break

            if not allowed:
                return False, f"Domain not allowed: {domain}"

        return True, None

    def _fetch_url(self, args: SyscallArgs) -> dict[str, Any]:
        """
        Fetch URL content (GET request).

        Args:
            args: Fetch arguments

        Returns:
            Dictionary with response data
        """
        # Fetch is just an alias for GET
        return self._http_get(args)

    def _http_get(self, args: SyscallArgs) -> dict[str, Any]:
        """
        Execute HTTP GET request.

        Args:
            args: Request arguments

        Returns:
            Dictionary with response data
        """
        url = args.get("url")
        timeout = args.get("timeout", self.default_timeout)
        headers = args.get("headers", {})
        params = args.get("params", {})
        follow_redirects = args.get("follow_redirects", True)

        # Make request with streaming to check size
        response = requests.get(
            url,
            timeout=timeout,
            headers=headers,
            params=params,
            allow_redirects=follow_redirects,
            stream=True,
        )

        # Check content length
        content_length = response.headers.get("content-length")
        if content_length and int(content_length) > self.max_size_bytes:
            raise ValueError(f"Response too large: {content_length} bytes")

        # Read content with size limit
        content = b""
        for chunk in response.iter_content(chunk_size=8192):
            content += chunk
            if len(content) > self.max_size_bytes:
                raise ValueError(f"Response exceeded size limit: {self.max_size_bytes} bytes")

        # Try to decode as text
        try:
            text_content = content.decode("utf-8")
            is_text = True
        except UnicodeDecodeError:
            text_content = None
            is_text = False

        return {
            "url": url,
            "status_code": response.status_code,
            "headers": dict(response.headers),
            "content": text_content if is_text else content.hex(),
            "is_text": is_text,
            "size": len(content),
            "success": response.status_code == 200,
        }

    def _http_post(self, args: SyscallArgs) -> dict[str, Any]:
        """
        Execute HTTP POST request.

        Args:
            args: Request arguments

        Returns:
            Dictionary with response data
        """
        url = args.get("url")
        timeout = args.get("timeout", self.default_timeout)
        headers = args.get("headers", {})
        data = args.get("data")
        json_data = args.get("json")

        # Make request
        response = requests.post(
            url,
            timeout=timeout,
            headers=headers,
            data=data,
            json=json_data,
            stream=True,
        )

        # Check content length
        content_length = response.headers.get("content-length")
        if content_length and int(content_length) > self.max_size_bytes:
            raise ValueError(f"Response too large: {content_length} bytes")

        # Read content with size limit
        content = b""
        for chunk in response.iter_content(chunk_size=8192):
            content += chunk
            if len(content) > self.max_size_bytes:
                raise ValueError(f"Response exceeded size limit: {self.max_size_bytes} bytes")

        # Try to decode as text
        try:
            text_content = content.decode("utf-8")
            is_text = True
        except UnicodeDecodeError:
            text_content = None
            is_text = False

        return {
            "url": url,
            "status_code": response.status_code,
            "headers": dict(response.headers),
            "content": text_content if is_text else content.hex(),
            "is_text": is_text,
            "size": len(content),
            "success": response.status_code == 200,
        }
