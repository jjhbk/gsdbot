# Tooling Workflows

This guide shows practical syscall patterns for turning GSDBot into a capable tool-using agent.

## Repository Workflow (fast path)

1. Discover files

```text
SYSCALL: device_execute
ARGS: {"device": "bash", "operation": "execute", "command": "rg --files ."}
```

2. Read targeted files

```text
SYSCALL: device_read
ARGS: {"device": "filesystem", "operation": "read", "path": "./README.md"}
```

3. Optional metadata checks

```text
SYSCALL: device_list
ARGS: {"device": "filesystem", "path": "."}
```

## Web Research Workflow

1. Search

```text
SYSCALL: device_read
ARGS: {"device": "search", "operation": "search", "query": "GSDBot architecture", "max_results": 5}
```

2. Fetch result URLs

```text
SYSCALL: device_read
ARGS: {"device": "web", "operation": "fetch", "url": "https://example.com"}
```

3. Or use curl directly

```text
SYSCALL: device_execute
ARGS: {"device": "bash", "operation": "execute", "command": "curl -sL https://example.com"}
```

## Recommended CLI-style Commands via Bash

```text
SYSCALL: device_execute
ARGS: {"device": "bash", "operation": "execute", "command": "find . -maxdepth 2 -type f"}
```

```text
SYSCALL: device_execute
ARGS: {"device": "bash", "operation": "execute", "command": "rg -n \"TODO|FIXME\" ."}
```

```text
SYSCALL: device_execute
ARGS: {"device": "bash", "operation": "execute", "command": "git status --short"}
```

## Notes on Performance

- Batch multiple syscalls per model turn when possible.
- Keep prompts short by reading only relevant files.
- Prefer `rg` over broad recursive reads.
- CPU Ollama with large context will be slower; reduce context/model size if needed.
