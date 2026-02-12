# GSDBot Architecture

This document describes the architecture and design decisions of GSDBot, a microkernel-based operating system for AI agents.

## Table of Contents

- [Overview](#overview)
- [Data Models](#data-models)
- [Kernel Architecture](#kernel-architecture)
- [Agent System](#agent-system)
- [Permission System](#permission-system)
- [Event Sourcing](#event-sourcing)

## Overview

GSDBot follows a microkernel architecture where a minimal kernel provides core services (syscalls, state management, permissions) while agents interact through well-defined interfaces. This design prioritizes:

- **Safety**: All agent actions go through permission checks and audit logging
- **Transparency**: Complete audit trail of all operations
- **Modularity**: Clean separation between kernel, agents, and devices
- **Extensibility**: Easy to add new syscalls, tools, and agent types

## Data Models

The data models form the foundation of GSDBot, providing type-safe, serializable representations of all system entities.

### Design Philosophy

The model layer uses a hybrid approach:
- **Dataclasses** for core entity models (Task, Agent, Syscall, etc.) - provides simplicity and flexibility
- **Pydantic** for configuration and validation models - ensures runtime validation and type safety

This combination gives us:
1. Clean, Pythonic data structures without excessive boilerplate
2. Runtime validation where it matters (configs, permissions, syscall args)
3. Full serialization/deserialization support for persistence
4. Type hints for IDE support and static analysis

### Core Models

#### Task Model (`gsdbot/models/task.py`)

The Task model represents units of work in the system with hierarchical organization.

```python
@dataclass
class Task:
    title: str
    description: str
    id: UUID
    parent_id: Optional[UUID]
    agent_id: Optional[str]
    status: TaskStatus  # Enum: PENDING, IN_PROGRESS, COMPLETED, FAILED, CANCELLED, BLOCKED
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]
    children: list[UUID]
    dependencies: list[UUID]
    metadata: dict[str, Any]
```

**Key Features:**
- Status validation with state machine transitions
- Hierarchical task trees via parent_id and children
- Task dependencies for ordering
- Automatic timestamp management
- Extensible metadata for custom attributes

**Status Transitions:**
```
PENDING → IN_PROGRESS → COMPLETED
        ↘ BLOCKED     ↗
        ↘ CANCELLED
IN_PROGRESS → FAILED → PENDING (retry)
```

**Serialization:**
```python
# Convert to dict for storage/transmission
task_dict = task.to_dict()  # Handles UUID/datetime conversion

# Restore from dict
task = Task.from_dict(task_dict)
```

#### Agent Model (`gsdbot/models/agent.py`)

Represents an AI agent with configuration and state tracking.

```python
class AgentConfig(BaseModel):  # Pydantic for validation
    model_name: str = "claude-sonnet-4-5-20250929"
    temperature: float = Field(default=0.7, ge=0.0, le=1.0)
    max_tokens: int = Field(default=4096, gt=0)
    timeout: int = Field(default=300, gt=0)
    system_prompt: Optional[str] = None
    tools_enabled: list[str]
    permissions_ref: Optional[UUID]
    max_iterations: int = Field(default=10, gt=0)

@dataclass
class Agent:
    name: str
    role: str
    config: AgentConfig
    id: UUID
    parent_id: Optional[UUID]  # For spawned agents
    created_at: datetime
    last_active: datetime
    status: str  # idle, active, blocked, terminated
    current_task_id: Optional[UUID]
    completed_tasks: int
```

**Design Decisions:**
- AgentConfig uses Pydantic for strict validation (temperature bounds, positive integers, etc.)
- Agent uses dataclass for flexibility and easy serialization
- Activity tracking (last_active) for monitoring
- Parent-child relationships for agent spawning

#### Syscall Models (`gsdbot/models/syscall.py`)

System calls are the interface between agents and the kernel.

```python
class SyscallType(str, Enum):
    # Task management
    TASK_CREATE = "task_create"
    TASK_UPDATE = "task_update"
    TASK_GET = "task_get"
    # Agent management
    AGENT_SPAWN = "agent_spawn"
    AGENT_TERMINATE = "agent_terminate"
    # Device operations
    DEVICE_READ = "device_read"
    DEVICE_WRITE = "device_write"
    DEVICE_EXECUTE = "device_execute"
    # State/permission operations
    STATE_GET = "state_get"
    PERMISSION_CHECK = "permission_check"

class SyscallArgs(BaseModel):
    data: dict[str, Any]
    # Flexible container with type safety

@dataclass
class Syscall:
    syscall_type: SyscallType
    agent_id: UUID
    args: SyscallArgs
    id: UUID
    timestamp: datetime
    status: SyscallStatus  # PENDING, EXECUTING, SUCCESS, FAILED, DENIED, TIMEOUT
    priority: int  # 0-10 for scheduling
    timeout: int

@dataclass
class SyscallResult:
    syscall_id: UUID
    status: SyscallStatus
    return_value: Optional[Any]
    error: Optional[str]
    duration: float
    timestamp: datetime
```

**Key Features:**
- Type-safe syscall enumeration
- Flexible argument passing via SyscallArgs wrapper
- Priority-based scheduling support
- Timeout enforcement
- Detailed result tracking with duration metrics

#### Permission Models (`gsdbot/models/permission.py`)

Comprehensive access control system with fine-grained permissions.

```python
class PermissionLevel(str, Enum):
    NONE = "none"
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    ADMIN = "admin"

class PathPattern(BaseModel):
    pattern: str  # Glob-style: "/home/*", "*.txt"
    permission: PermissionLevel
    allow: bool  # True for allowlist, False for denylist

class RateLimit(BaseModel):
    max_calls: int
    window_seconds: int
    burst_size: int  # Validated: must be <= max_calls

class ResourceLimits(BaseModel):
    max_memory_mb: int = 1024
    max_cpu_percent: float = Field(default=50.0, le=100.0)
    max_disk_mb: int = 1024
    max_network_kb_per_sec: int = 1024
    max_file_handles: int = 100
    max_processes: int = 5

class ToolPermission(BaseModel):
    tool_name: str
    allowed: bool
    rate_limit: Optional[RateLimit]
    allowed_args: dict[str, list[str]]
    denied_args: dict[str, list[str]]

@dataclass
class PermissionSet:
    name: str
    description: str
    id: UUID
    level: PermissionLevel
    allowed_syscalls: list[str]
    denied_syscalls: list[str]  # Denylist takes precedence
    tool_permissions: dict[str, ToolPermission]
    path_patterns: list[PathPattern]
    resource_limits: ResourceLimits
    rate_limits: dict[str, RateLimit]  # By operation type
    require_approval: list[str]  # Operations requiring human approval
```

**Design Decisions:**
- Pydantic models for all permission components ensure validation at assignment time
- Denylist takes precedence over allowlist for security
- Path patterns support glob-style matching for filesystem access
- Rate limiting with burst support prevents abuse
- Resource limits protect system resources
- Human-in-the-loop approval for sensitive operations

#### Audit Model (`gsdbot/models/audit.py`)

Complete audit trail for compliance and debugging.

```python
@dataclass
class AuditEntry:
    agent_id: UUID
    syscall_type: SyscallType
    status: SyscallStatus
    id: UUID
    timestamp: datetime
    syscall_id: Optional[UUID]
    args: dict[str, Any]
    result: Optional[Any]
    duration: float
    permission_check: bool  # Was permission granted?
    state_hash_before: Optional[str]  # State before operation
    state_hash_after: Optional[str]   # State after operation
    error: Optional[str]
    metadata: dict[str, Any]
```

**Key Features:**
- Captures full context of every operation
- State hashes enable integrity verification and change detection
- Permission check results for security auditing
- Performance tracking via duration
- Immutable audit trail (append-only)

**Usage:**
```python
# Check if operation changed state
if audit_entry.had_state_change():
    print(f"State changed: {entry.state_hash_before} → {entry.state_hash_after}")

# Security audit
if audit_entry.was_denied():
    alert_security_team(entry)
```

#### System State Model (`gsdbot/models/state.py`)

Represents the complete, authoritative system state for event sourcing.

```python
@dataclass
class SystemState:
    version: int  # Incremented on each change
    timestamp: datetime
    agents: dict[UUID, Agent]
    tasks: dict[UUID, Task]
    task_tree: dict[UUID, list[UUID]]  # parent_id → [child_ids]
    active_agents: set[UUID]
    pending_tasks: set[UUID]
    completed_tasks: set[UUID]
    resource_usage: dict[str, Any]
    metadata: dict[str, Any]
```

**Key Features:**
- Single source of truth for system state
- Version tracking for optimistic concurrency control
- Denormalized indexes (active_agents, pending_tasks) for fast queries
- Task tree for hierarchical task management
- State hashing for integrity verification
- Helper methods for state mutations

**State Management:**
```python
state = SystemState()

# Add entities
state.add_agent(agent)  # Auto-updates active_agents
state.add_task(task)    # Auto-updates task_tree, pending_tasks

# Query state
agent = state.get_agent(agent_id)
children = state.get_task_children(task_id)

# Integrity checking
current_hash = state.get_state_hash()

# Statistics
stats = state.get_statistics()
# → {total_agents: 5, active_agents: 3, task_completion_rate: 0.75, ...}
```

### Serialization Strategy

All models implement a consistent serialization pattern:

```python
# Serialization (model → dict)
def to_dict(self) -> dict[str, Any]:
    # Convert UUIDs to strings
    # Convert datetimes to ISO format
    # Recursively serialize nested models
    # Return JSON-serializable dict

# Deserialization (dict → model)
@classmethod
def from_dict(cls, data: dict[str, Any]) -> Self:
    # Parse UUID strings back to UUID objects
    # Parse ISO datetime strings back to datetime objects
    # Recursively deserialize nested models
    # Return fully hydrated model instance
```

**Benefits:**
- JSON-compatible for REST APIs and file storage
- Preserves type information through enums
- Handles nested models correctly
- UUID/datetime handling is centralized and consistent

### Validation Patterns

#### Dataclass Validation (Runtime)
```python
@dataclass
class Task:
    def update_status(self, new_status: TaskStatus) -> None:
        # Custom validation logic
        if new_status not in VALID_TRANSITIONS[self.status]:
            raise ValueError(f"Invalid transition: {self.status} → {new_status}")
        self.status = new_status
```

#### Pydantic Validation (Assignment Time)
```python
class AgentConfig(BaseModel):
    temperature: float = Field(ge=0.0, le=1.0)  # Enforced on assignment
    max_tokens: int = Field(gt=0)

    @field_validator("pattern")
    @classmethod
    def validate_pattern(cls, v: str) -> str:
        if not v or v.isspace():
            raise ValueError("Pattern cannot be empty")
        return v
```

**When to use each:**
- **Pydantic**: Configuration, external input, complex validation rules
- **Dataclasses**: Internal entities, custom business logic, performance-critical paths

### Model Dependencies

```
SystemState
├── Agent
│   └── AgentConfig (Pydantic)
├── Task
└── task_tree

AuditEntry
├── SyscallType (enum)
└── SyscallStatus (enum)

Syscall
├── SyscallType
├── SyscallStatus
└── SyscallArgs (Pydantic)

PermissionSet
├── PermissionLevel (enum)
├── ToolPermission (Pydantic)
├── PathPattern (Pydantic)
├── RateLimit (Pydantic)
└── ResourceLimits (Pydantic)
```

### Usage Examples

#### Creating and Managing Tasks
```python
from gsdbot.models import Task, TaskStatus

# Create task
task = Task(
    title="Implement feature X",
    description="Add new functionality",
    metadata={"priority": "high"}
)

# Update with validation
task.update_status(TaskStatus.IN_PROGRESS)  # Validates transition

# Add dependencies
task.add_dependency(prerequisite_task.id)

# Serialize for storage
task_data = task.to_dict()
save_to_database(task_data)

# Restore from storage
restored_task = Task.from_dict(load_from_database(task_id))
```

#### Agent Configuration
```python
from gsdbot.models import Agent, AgentConfig

# Create config with validation
config = AgentConfig(
    model_name="claude-sonnet-4-5",
    temperature=0.8,  # Must be 0.0-1.0
    max_tokens=8000,
    tools_enabled=["bash", "grep", "edit"],
    permissions_ref=permission_set_id
)

# Create agent
agent = Agent(
    name="code-reviewer",
    role="Code review and analysis",
    config=config
)

# Track activity
agent.assign_task(task.id)
# ... agent works ...
agent.complete_task()
```

#### Permission Checking
```python
from gsdbot.models import PermissionSet, ToolPermission, RateLimit

# Create permission set
perms = PermissionSet(
    name="code-agent",
    description="Permissions for code agents",
    allowed_syscalls=["task_*", "device_read"],
    denied_syscalls=["agent_terminate"],
)

# Add tool permission with rate limit
perms.tool_permissions["bash"] = ToolPermission(
    tool_name="bash",
    allowed=True,
    rate_limit=RateLimit(max_calls=100, window_seconds=60, burst_size=10)
)

# Check permissions
if perms.is_syscall_allowed("task_create"):
    execute_syscall(...)
```

#### Audit Trail
```python
from gsdbot.models import AuditEntry, SyscallType, SyscallStatus

# Create audit entry
entry = AuditEntry(
    agent_id=agent.id,
    syscall_type=SyscallType.DEVICE_WRITE,
    syscall_id=syscall.id,
    args={"path": "/tmp/output.txt", "data": "..."},
    status=SyscallStatus.SUCCESS,
    duration=0.05,
    permission_check=True,
    state_hash_before=state.get_state_hash(),
    state_hash_after=new_state.get_state_hash()
)

# Query audit log
if entry.had_state_change():
    notify_watchers(entry)
```

### Testing Models

All models have been tested for:
- Serialization/deserialization round-trip
- Validation enforcement
- Type safety
- Edge cases (None values, empty collections, etc.)

Example test:
```python
def test_task_serialization():
    task = Task(title="Test", description="Test task")
    task_dict = task.to_dict()
    restored = Task.from_dict(task_dict)

    assert restored.id == task.id
    assert restored.title == task.title
    assert restored.status == task.status
```

## Kernel Architecture

The GSDBot kernel follows a microkernel design where a minimal core provides essential services while agents and devices operate as external components communicating through well-defined interfaces.

### Design Principles

1. **Separation of Concerns**: Kernel handles orchestration, agents handle reasoning, devices handle I/O
2. **Safety First**: All operations go through permission checks and audit logging
3. **Event-Driven**: Asynchronous event processing with priority scheduling
4. **Stateless Kernel**: All state managed through event sourcing (see Event Sourcing section)
5. **Protocol-Based**: Components use protocols (interfaces) for loose coupling

### Kernel Components

```
┌─────────────────────────────────────────────────────────────┐
│                        Kernel Core                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │   Scheduler  │  │  Task Tree   │  │ State Store  │      │
│  │   (Queue)    │  │  (Manager)   │  │  (Events)    │      │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘      │
│         │                  │                  │              │
│         └──────────────────┼──────────────────┘              │
│                            │                                 │
│         ┌──────────────────▼──────────────────┐              │
│         │      Syscall Router                 │              │
│         │  (Validation, Permissions, Audit)   │              │
│         └──────────────┬──────────────────────┘              │
└────────────────────────┼─────────────────────────────────────┘
                         │
         ┌───────────────┼───────────────┐
         │               │               │
    ┌────▼────┐    ┌────▼────┐    ┌────▼────┐
    │  Agent  │    │  Agent  │    │  Agent  │
    │ Process │    │ Process │    │ Process │
    └────┬────┘    └────┬────┘    └────┬────┘
         │               │               │
         └───────────────┼───────────────┘
                         │
         ┌───────────────▼───────────────┐
         │    Device Abstraction Layer   │
         │  ┌──────┐  ┌──────┐  ┌──────┐│
         │  │  FS  │  │ Bash │  │ Web  ││
         │  └──────┘  └──────┘  └──────┘│
         └───────────────────────────────┘
```

### Syscall Router

The syscall router is the central hub for all agent-kernel communication.

**Responsibilities:**
1. **Validation**: Ensure syscalls are well-formed with required arguments
2. **Permission Checking**: Verify agent has permission for the operation
3. **Routing**: Dispatch syscalls to appropriate handlers
4. **Audit Logging**: Record all operations with full context
5. **Error Handling**: Convert exceptions to structured errors

**Syscall Flow:**
```
Agent → Syscall Creation
         ↓
      Validation (args, types)
         ↓
      Permission Check ──→ DENIED → Audit → Return Error
         ↓ ALLOWED
      State Hash (before)
         ↓
      Execute Handler
         ↓
      State Hash (after)
         ↓
      Audit Log
         ↓
      Return Result
```

**Example Handler:**
```python
class SyscallRouter:
    def route(self, syscall: Syscall) -> SyscallResult:
        # Validate
        if not self.validate(syscall):
            return SyscallResult(status=SyscallStatus.FAILED, error="Invalid args")

        # Check permission
        allowed, reason = self.permission_checker.check_permission(
            syscall.agent_id, syscall.syscall_type, syscall.args.data
        )
        if not allowed:
            self.audit_logger.log_denied(syscall, reason)
            return SyscallResult(status=SyscallStatus.DENIED, error=reason)

        # Capture state before
        state_hash_before = self.state_store.get_current_hash()

        # Execute
        start = time.time()
        result = self.handlers[syscall.syscall_type](syscall)
        duration = time.time() - start

        # Capture state after
        state_hash_after = self.state_store.get_current_hash()

        # Audit log
        self.audit_logger.log_syscall(
            syscall, result, True, duration,
            state_hash_before, state_hash_after
        )

        return result
```

### Task Tree Manager

Manages hierarchical task relationships and dependencies.

**Features:**
- Parent-child task relationships
- Task dependency tracking
- Deadlock detection
- Automatic status propagation (parent blocks when child fails)

**Operations:**
```python
class TaskTreeManager:
    def create_task(self, task: Task, parent_id: Optional[UUID]) -> None:
        """Create task and link to parent."""

    def get_children(self, task_id: UUID) -> list[Task]:
        """Get all child tasks."""

    def get_dependencies(self, task_id: UUID) -> list[Task]:
        """Get tasks that must complete first."""

    def can_start(self, task_id: UUID) -> bool:
        """Check if all dependencies are met."""

    def detect_cycles(self, task_id: UUID) -> bool:
        """Detect circular dependencies."""
```

### Scheduler

Priority-based scheduler with safety features.

**Features:**
- Priority queue for syscall ordering
- Concurrent agent execution with limits
- Loop detection (agent making same syscall repeatedly)
- Timeout enforcement
- Resource limit tracking

**Scheduling Algorithm:**
1. Pull highest priority syscall from queue
2. Check if agent slot available (max_concurrent_agents)
3. Check if agent is in infinite loop
4. Dispatch to syscall router
5. Track execution time and resources

**Loop Detection:**
```python
class Scheduler:
    def detect_loop(self, agent_id: UUID, syscall_type: SyscallType) -> bool:
        """
        Detect if agent is stuck in a loop.

        Returns True if agent has made the same syscall type
        more than loop_detection_threshold times recently.
        """
        recent_calls = self.get_recent_calls(agent_id, window=60)
        same_type_count = sum(1 for c in recent_calls if c.syscall_type == syscall_type)
        return same_type_count > self.loop_detection_threshold
```

## Device Abstraction Layer

The Device Abstraction Layer (DAL) provides a uniform interface for agents to interact with external systems, regardless of the underlying implementation.

### Design Philosophy

- **Uniform Interface**: All devices implement the same `Device` protocol
- **Capability Discovery**: Devices advertise their capabilities
- **Argument Validation**: Each device validates its own arguments
- **Error Handling**: Consistent error handling across all devices
- **Extensibility**: Easy to add new device types

### Device Protocol

```python
class Device(ABC):
    """Base class for all devices."""

    @abstractmethod
    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        """Execute a device operation."""

    @abstractmethod
    def validate_args(self, operation: str, args: SyscallArgs) -> tuple[bool, Optional[str]]:
        """Validate arguments before execution."""

    @abstractmethod
    def get_capabilities(self) -> list[DeviceCapability]:
        """Return list of supported operations."""
```

### Built-in Devices

#### Filesystem Device
```python
Capabilities:
- read(path: str) → str
- write(path: str, data: str) → None
- list(path: str) → list[str]
- exists(path: str) → bool
- delete(path: str) → None

Permissions:
- Path patterns for read/write access
- Max file size limits
- Blocked directories
```

#### Bash Device
```python
Capabilities:
- execute(command: str, cwd: str) → {stdout, stderr, exit_code}

Safety Features:
- Command blocklist (rm -rf /, dd, mkfs, etc.)
- Timeout enforcement
- Output size limits
- Working directory restrictions
```

#### Web Device
```python
Capabilities:
- fetch(url: str) → {status, headers, body}
- post(url: str, data: dict) → {status, headers, body}

Safety Features:
- Domain blocklist/allowlist
- Rate limiting
- SSL verification
- Response size limits
```

#### Search Device
```python
Capabilities:
- search(query: str, max_results: int) → list[SearchResult]

Providers:
- DuckDuckGo
- Google (with API key)
- Bing (with API key)
```

### Creating Custom Devices

To add a new device:

1. **Inherit from Device base class**:
```python
from gsdbot.kernel.devices import Device, DeviceCapability

class MyDevice(Device):
    def __init__(self):
        super().__init__(
            device_id="my_device",
            name="My Custom Device",
            description="Does something useful"
        )
```

2. **Implement required methods**:
```python
    def execute(self, operation: str, args: SyscallArgs) -> SyscallResult:
        if operation == "my_operation":
            result = self._do_operation(args.get("param1"))
            return SyscallResult(
                syscall_id=uuid4(),
                status=SyscallStatus.SUCCESS,
                return_value=result
            )
        return SyscallResult(
            syscall_id=uuid4(),
            status=SyscallStatus.FAILED,
            error=f"Unknown operation: {operation}"
        )

    def validate_args(self, operation: str, args: SyscallArgs) -> tuple[bool, Optional[str]]:
        if operation == "my_operation":
            if "param1" not in args.data:
                return False, "Missing required argument: param1"
            return True, None
        return False, f"Unknown operation: {operation}"

    def get_capabilities(self) -> list[DeviceCapability]:
        return [
            DeviceCapability(
                name="my_operation",
                description="Does my operation",
                requires_args=["param1"],
                optional_args=["param2"]
            )
        ]
```

3. **Register with kernel**:
```python
from gsdbot.kernel import Kernel

kernel = Kernel(config)
kernel.register_device(MyDevice())
```

## Agent System

Agents are the reasoning components of GSDBot, responsible for planning, decision-making, and task execution.

### Agent Architecture

```
┌─────────────────────────────────────────┐
│          Agent Process                  │
│  ┌─────────────────────────────────┐    │
│  │    Context Compiler             │    │
│  │  (System prompt, task, state)   │    │
│  └────────────┬────────────────────┘    │
│               ↓                          │
│  ┌─────────────────────────────────┐    │
│  │      LLM Client                 │    │
│  │  (Anthropic, OpenAI, Ollama)    │    │
│  └────────────┬────────────────────┘    │
│               ↓                          │
│  ┌─────────────────────────────────┐    │
│  │    Syscall Parser               │    │
│  │  (Extract syscalls from text)   │    │
│  └────────────┬────────────────────┘    │
└───────────────┼──────────────────────────┘
                ↓
        Syscall to Kernel
```

### Agent Reasoning Loop

1. **Context Compilation**: Build prompt with task, current state, available tools
2. **LLM Inference**: Get response from language model
3. **Syscall Parsing**: Extract syscall requests from LLM output
4. **Syscall Execution**: Send syscalls to kernel
5. **Result Integration**: Add results to context
6. **Iteration**: Repeat until task complete or max iterations reached

### Context Compilation

The context compiler builds the agent's view of the world:

```python
class ContextCompiler:
    def compile(self, agent: Agent, task: Task) -> str:
        """
        Build context for LLM.

        Includes:
        - System prompt with agent role
        - Current task description
        - Task dependencies status
        - Available tools/syscalls
        - Recent conversation history
        - Current state summary
        """
        context = f"""You are {agent.name}, a {agent.role}.

Current task: {task.title}
Description: {task.description}

Available syscalls: {self.format_syscalls(agent.config.tools_enabled)}

Task context:
{self.format_task_context(task)}

Previous actions:
{self.format_history(agent.id)}
"""
        return context
```

### Multi-Provider Support

GSDBot supports multiple LLM providers through a unified interface:

```python
class LLMClient:
    def __init__(self, config: AgentConfig):
        self.provider = self.detect_provider(config.model_name)
        self.client = self.create_client(self.provider)

    def detect_provider(self, model_name: str) -> str:
        """Detect provider from model name."""
        if model_name.startswith("claude-"):
            return "anthropic"
        elif model_name.startswith("gpt-"):
            return "openai"
        elif model_name.startswith("ollama/"):
            return "ollama"
        else:
            raise ValueError(f"Unknown model: {model_name}")

    async def generate(self, prompt: str) -> str:
        """Generate response using configured provider."""
        if self.provider == "anthropic":
            return await self.anthropic_generate(prompt)
        elif self.provider == "openai":
            return await self.openai_generate(prompt)
        elif self.provider == "ollama":
            return await self.ollama_generate(prompt)
```

### Agent Spawning

Agents can spawn child agents for parallel task execution:

```python
# Parent agent creates subtask
subtask = Task(
    title="Research competitor features",
    description="Analyze competitor products",
    parent_id=current_task.id
)

# Spawn child agent
child_agent_syscall = Syscall(
    syscall_type=SyscallType.AGENT_SPAWN,
    agent_id=parent_agent.id,
    args=SyscallArgs(data={
        "name": "researcher",
        "role": "Research specialist",
        "task_id": subtask.id,
        "config": {
            "model_name": "claude-3-haiku",  # Use faster model for research
            "permissions_ref": research_permissions_id
        }
    })
)

# Kernel creates child agent with parent_id set
child_agent = Agent(
    name="researcher",
    role="Research specialist",
    parent_id=parent_agent.id,
    ...
)
```

## Permission System

The permission system provides fine-grained access control for agent operations.

### Permission Enforcement Points

```
Agent → Syscall → Syscall Router
                     ↓
                Permission Check ←─────┐
                     ↓                  │
                ┌────┴─────┐            │
                ↓          ↓            │
         Syscall Check  Tool Check      │
                ↓          ↓            │
         Path Check   Rate Limit ───────┘
                ↓
           Resource Check
                ↓
         Allow/Deny Decision
```

### Permission Layers

1. **Syscall Level**: Which syscall types are allowed
2. **Tool Level**: Which tools can be invoked
3. **Path Level**: Which file paths can be accessed
4. **Rate Limiting**: How frequently operations can be performed
5. **Resource Limits**: Memory, CPU, network constraints

### Permission Checking Algorithm

```python
class PermissionChecker:
    def check_permission(
        self,
        agent_id: UUID,
        syscall_type: SyscallType,
        args: dict[str, Any]
    ) -> tuple[bool, Optional[str]]:
        """
        Multi-layer permission check.

        Returns (allowed, reason_if_denied)
        """
        # Get agent's permission set
        perms = self.get_permissions(agent_id)

        # 1. Check syscall allowlist/denylist
        if not perms.is_syscall_allowed(syscall_type.value):
            return False, f"Syscall {syscall_type.value} not permitted"

        # 2. Check tool permissions (if device operation)
        if syscall_type in [SyscallType.DEVICE_READ, SyscallType.DEVICE_WRITE, ...]:
            tool = args.get("tool_name")
            tool_perm = perms.get_tool_permission(tool)
            if not tool_perm or not tool_perm.allowed:
                return False, f"Tool {tool} not permitted"

        # 3. Check path access (if filesystem operation)
        if "path" in args:
            path = args["path"]
            if not self.check_path_access(perms, path, syscall_type):
                return False, f"Access denied to path: {path}"

        # 4. Check rate limits
        if not self.check_rate_limit(agent_id, syscall_type):
            return False, "Rate limit exceeded"

        # 5. Check resource limits
        if not self.check_resource_limits(agent_id):
            return False, "Resource limits exceeded"

        # 6. Check if requires human approval
        if perms.requires_approval(syscall_type.value):
            if not self.get_human_approval(agent_id, syscall_type, args):
                return False, "Human approval denied"

        return True, None
```

### Human-in-the-Loop Approval

For sensitive operations, the system can require human approval:

```python
# In configuration
perms = PermissionSet(
    name="cautious-agent",
    require_approval=[
        "device_write",  # Requires approval for file writes
        "bash_execute",  # Requires approval for shell commands
        "agent_spawn"    # Requires approval for spawning agents
    ]
)

# At runtime
if perms.requires_approval("device_write"):
    # Pause execution and prompt user
    approved = await ui.prompt_user(
        f"Agent {agent.name} wants to write to {path}. Allow?",
        options=["Allow Once", "Allow Always", "Deny"]
    )
    if not approved:
        return SyscallResult(status=SyscallStatus.DENIED)
```

## Event Sourcing

GSDBot uses event sourcing for state management, providing complete auditability and time-travel capabilities.

### Event Sourcing Principles

1. **Events are Immutable**: Once written, events never change
2. **Events are Append-Only**: New events are always added to the end
3. **State is Derived**: Current state is computed by replaying events
4. **Complete History**: Every state change is captured

### Event Structure

```python
@dataclass
class Event:
    id: UUID
    timestamp: datetime
    event_type: str  # e.g., "agent_added", "task_updated", "syscall_executed"
    payload: dict[str, Any]  # Event-specific data
    version: int  # State version after this event
    metadata: dict[str, Any]
```

### Event Types

```python
# Agent events
"agent_created"
"agent_status_changed"
"agent_terminated"

# Task events
"task_created"
"task_status_changed"
"task_assigned"
"task_completed"

# Syscall events
"syscall_submitted"
"syscall_executed"
"syscall_failed"

# State events
"state_snapshot_created"
```

### State Store Architecture

```
Events Log (Append-Only)
┌─────────────────────────────┐
│ Event 1: agent_created      │
│ Event 2: task_created       │
│ Event 3: task_assigned      │
│ Event 4: syscall_executed   │
│ ...                         │
│ Event 99: task_completed    │
│ Event 100: [SNAPSHOT]       │  ← Periodic snapshots
│ Event 101: agent_created    │
│ ...                         │
└─────────────────────────────┘

State Reconstruction:
1. Load latest snapshot (Event 100)
2. Replay events 101+ to get current state
```

### Snapshot Mechanism

To avoid replaying thousands of events, snapshots are taken periodically:

```python
class StateStore:
    def __init__(self, snapshot_interval: int = 100):
        self.snapshot_interval = snapshot_interval
        self.events: list[Event] = []
        self.snapshots: dict[int, SystemState] = {}

    def add_event(self, event: Event) -> None:
        """Add event and create snapshot if needed."""
        self.events.append(event)

        # Create snapshot every N events
        if len(self.events) % self.snapshot_interval == 0:
            current_state = self.get_current_state()
            self.snapshots[event.version] = current_state
            self.persist_snapshot(event.version, current_state)

    def get_current_state(self) -> SystemState:
        """Reconstruct current state from events."""
        # Find latest snapshot
        latest_snapshot_version = max(self.snapshots.keys(), default=0)

        if latest_snapshot_version > 0:
            # Start from snapshot
            state = self.snapshots[latest_snapshot_version]
            events_to_replay = [
                e for e in self.events if e.version > latest_snapshot_version
            ]
        else:
            # Start from empty state
            state = SystemState()
            events_to_replay = self.events

        # Replay events
        for event in events_to_replay:
            state = self.apply_event(state, event)

        return state

    def apply_event(self, state: SystemState, event: Event) -> SystemState:
        """Apply single event to state."""
        if event.event_type == "agent_created":
            agent = Agent.from_dict(event.payload)
            state.add_agent(agent)
        elif event.event_type == "task_created":
            task = Task.from_dict(event.payload)
            state.add_task(task)
        # ... handle other event types

        return state
```

### Time-Travel Queries

Event sourcing enables querying past states:

```python
def get_state_at(self, timestamp: datetime) -> SystemState:
    """Reconstruct state as it was at a specific time."""
    # Find events up to that time
    events_until = [e for e in self.events if e.timestamp <= timestamp]

    # Find closest snapshot before that time
    snapshot_version = max(
        (v for v, snap in self.snapshots.items()
         if self.get_event(v).timestamp <= timestamp),
        default=0
    )

    # Reconstruct state
    if snapshot_version > 0:
        state = self.snapshots[snapshot_version]
        events_to_replay = [
            e for e in events_until if e.version > snapshot_version
        ]
    else:
        state = SystemState()
        events_to_replay = events_until

    for event in events_to_replay:
        state = self.apply_event(state, event)

    return state

# Usage
state_yesterday = store.get_state_at(datetime.now() - timedelta(days=1))
print(f"Yesterday we had {len(state_yesterday.agents)} agents")
```

### Event Persistence

Events are persisted to disk for durability:

```
~/.gsdbot/state/
├── events/
│   ├── events_000000.jsonl  # First batch of events
│   ├── events_000001.jsonl  # Second batch
│   └── events_000002.jsonl
├── snapshots/
│   ├── snapshot_000100.json
│   ├── snapshot_000200.json
│   └── snapshot_000300.json
└── index.json               # Metadata and version info
```

### Audit Trail Integration

Event sourcing provides a complete audit trail:

```python
# Query all events for a specific agent
agent_events = [e for e in store.events if e.payload.get("agent_id") == agent_id]

# Find what changed between two times
state_before = store.get_state_at(start_time)
state_after = store.get_state_at(end_time)
diff = compute_diff(state_before, state_after)

# Replay events to understand how a failure occurred
failed_task_events = [
    e for e in store.events
    if e.payload.get("task_id") == failed_task_id
]
for event in failed_task_events:
    print(f"{event.timestamp}: {event.event_type} - {event.payload}")
```

## Security Model

### Defense in Depth

GSDBot employs multiple layers of security:

1. **Permission Checks**: Before every operation
2. **Argument Validation**: Prevent injection attacks
3. **Resource Limits**: Prevent DoS
4. **Audit Logging**: Detect anomalies
5. **Sandboxing**: Isolate agent processes (future)

### Security Best Practices

1. **Principle of Least Privilege**: Agents start with minimal permissions
2. **Fail Secure**: Default deny when permission unclear
3. **Audit Everything**: Complete audit trail for forensics
4. **Validate All Input**: Never trust agent-provided arguments
5. **Rate Limiting**: Prevent abuse and runaway agents
6. **Human Oversight**: Require approval for sensitive operations

### Example Secure Configuration

```yaml
agent:
  permissions:
    # Minimal permissions
    allowed_syscalls: [task_get, task_list, device_read]
    denied_syscalls: [agent_terminate, state_snapshot]

    # Filesystem restrictions
    allow_filesystem_write: false
    filesystem_read_paths:
      - ~/projects/approved/*

    # Strict bash limits
    allow_bash: true
    bash_blocked_commands: [rm, dd, mkfs, shutdown, reboot, chmod, chown]
    bash_timeout_seconds: 30

    # Rate limits
    rate_limits:
      device_read: {max_calls: 100, window_seconds: 60}
      bash_execute: {max_calls: 10, window_seconds: 60}

    # Resource limits
    resources:
      max_memory_mb: 512
      max_execution_time_seconds: 300

    # Human approval for sensitive ops
    require_approval_for_destructive_ops: true
    require_approval: [device_write, agent_spawn]
```

## Extension Points

GSDBot is designed for extensibility:

### Adding Custom Devices

See "Device Abstraction Layer" → "Creating Custom Devices"

### Adding Custom Syscalls

1. Define syscall type in `SyscallType` enum
2. Implement handler in syscall router
3. Add permission checks
4. Document in ARCHITECTURE.md

### Adding Custom Permission Checks

```python
class CustomPermissionChecker(PermissionChecker):
    def check_permission(self, agent_id, syscall_type, args):
        # Call base implementation
        allowed, reason = super().check_permission(agent_id, syscall_type, args)
        if not allowed:
            return allowed, reason

        # Add custom logic
        if syscall_type == SyscallType.CUSTOM_OPERATION:
            if not self.custom_check(args):
                return False, "Custom check failed"

        return True, None
```

### Custom Event Types

```python
# Define custom event
custom_event = Event(
    event_type="custom_workflow_started",
    payload={"workflow_id": workflow.id, "params": {...}},
    metadata={"source": "workflow_engine"}
)

# Store will persist and replay
state_store.add_event(custom_event)

# Handle in state application
def apply_event(state, event):
    if event.event_type == "custom_workflow_started":
        # Update state accordingly
        state.metadata["active_workflows"].append(event.payload["workflow_id"])
    return state
```
