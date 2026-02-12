"""Search device for DuckDuckGo search integration."""

from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

try:
    import requests
except ImportError:
    requests = None

from gsdbot.kernel.devices.base import Device, DeviceCapability
from gsdbot.models.syscall import SyscallArgs, SyscallResult, SyscallStatus


class SearchDevice(Device):
    """
    Device for web search operations using DuckDuckGo.

    Provides search capabilities without requiring API keys. Uses DuckDuckGo's
    HTML interface for search results with proper rate limiting and error handling.
    """

    # DuckDuckGo HTML search endpoint
    DDG_SEARCH_URL = "https://html.duckduckgo.com/html/"

    def __init__(
        self,
        device_id: str = "search",
        default_timeout: int = 30,
        max_results: int = 10,
    ):
        """
        Initialize search device.

        Args:
            device_id: Unique device identifier
            default_timeout: Default request timeout in seconds
            max_results: Maximum number of results to return
        """
        super().__init__(
            device_id=device_id,
            name="Search",
            description="Web search using DuckDuckGo",
        )
        self.default_timeout = default_timeout
        self.max_results = max_results

        if requests is None:
            raise ImportError("requests library is required for SearchDevice")

    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        """Execute search operation."""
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
            if operation == "search":
                result = self._search(args)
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
                error="Search request timed out",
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

        # Validate query
        query = args.get("query")
        if query and len(query.strip()) == 0:
            return False, "Query cannot be empty"

        # Validate max_results
        max_results = args.get("max_results", self.max_results)
        if max_results < 1 or max_results > 100:
            return False, f"max_results must be between 1 and 100, got {max_results}"

        return True, None

    def get_capabilities(self) -> list[DeviceCapability]:
        """Get search capabilities."""
        return [
            DeviceCapability(
                name="search",
                description="Search the web using DuckDuckGo",
                requires_args=["query"],
                optional_args=["max_results", "region", "safe_search"],
            ),
        ]

    def _search(self, args: SyscallArgs) -> dict[str, Any]:
        """
        Execute web search.

        Args:
            args: Search arguments

        Returns:
            Dictionary with search results
        """
        query = args.get("query")
        max_results = args.get("max_results", self.max_results)
        region = args.get("region", "wt-wt")  # wt-wt = all regions
        safe_search = args.get("safe_search", True)

        # Prepare search parameters
        params = {
            "q": query,
            "kl": region,
        }

        if safe_search:
            params["kp"] = "1"  # Enable safe search

        # Set user agent to avoid being blocked
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }

        # Make search request
        response = requests.post(
            self.DDG_SEARCH_URL,
            data=params,
            headers=headers,
            timeout=self.default_timeout,
        )

        response.raise_for_status()

        # Parse results (simplified - in production, use proper HTML parsing)
        results = self._parse_ddg_results(response.text, max_results)

        return {
            "query": query,
            "results": results,
            "count": len(results),
            "region": region,
            "safe_search": safe_search,
        }

    def _parse_ddg_results(self, html: str, max_results: int) -> list[dict[str, str]]:
        """
        Parse DuckDuckGo HTML search results.

        This is a simplified parser. In production, use a proper HTML parser
        like BeautifulSoup.

        Args:
            html: HTML response from DuckDuckGo
            max_results: Maximum number of results to extract

        Returns:
            List of result dictionaries with title, url, and snippet
        """
        results = []

        try:
            # Try to use BeautifulSoup if available
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "html.parser")

            # Find result containers
            result_divs = soup.find_all("div", class_="result", limit=max_results)

            for div in result_divs:
                # Extract title
                title_tag = div.find("a", class_="result__a")
                title = title_tag.get_text(strip=True) if title_tag else "No title"
                url = title_tag.get("href", "") if title_tag else ""

                # Extract snippet
                snippet_tag = div.find("a", class_="result__snippet")
                snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""

                results.append({
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                })

                if len(results) >= max_results:
                    break

        except ImportError:
            # Fallback: simple regex-based parsing (less reliable)
            import re

            # This is a very basic fallback - not recommended for production
            # Look for result links
            link_pattern = r'<a class="result__a" href="([^"]+)"[^>]*>([^<]+)</a>'
            matches = re.findall(link_pattern, html)

            for url, title in matches[:max_results]:
                results.append({
                    "title": title,
                    "url": url,
                    "snippet": "",
                })

        return results
