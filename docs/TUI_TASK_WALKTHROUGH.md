# TUI Task Walkthrough

This walkthrough shows how to run a task from the GSDBot TUI and how to interpret what happens internally.

## Prerequisites

- Install dependencies and project:

```bash
pip install -r requirements.txt
pip install -e .
```

- Install and start Ollama, then pull a local model:

```bash
ollama serve
ollama pull llama3
```

## Run It

1. Initialize a workspace:

```bash
gsdbot --path ~/.gsdbot/demo init
```

2. Start the TUI:

```bash
gsdbot --path ~/.gsdbot/demo tui
```

3. In the top control bar:
- Enter task text in `Describe the task to run...`
- Optionally edit agent name and model
- Keep model as `ollama/llama3` unless you pulled a different one
- Click `Run Task` (or press `n`)

## Example Task

Use this task:

`Inspect this repository, list 5 high-risk bugs, and suggest fixes with file references.`

## What You Should Expect

- Task appears in the task tree as `in_progress`.
- Agent row appears with current task id.
- Audit panel starts filling with syscall records.
- If the agent emits no syscalls in a cycle, GSDBot marks the task `completed`.
- If the agent loop raises an error, task may become `failed`.

## What Is Happening Internally

When you click `Run Task`, GSDBot does this:

1. `Kernel.submit_task(...)` creates a new `Agent` and `Task`.
2. State events are appended to the event store:
- `agent_added`
- `task_added`
- `agent_updated`
- `task_updated` (to `in_progress`)
3. Scheduler queue receives the agent id.
4. Kernel main loop runs scheduler cycles.
5. Per cycle:
- `AgentProcess.reasoning_loop(...)` builds context and asks the model.
- Parsed syscalls are sent through `Kernel.process_syscall(...)`.
- `SyscallRouter` validates/perm-checks/routes and `AuditLog` records outcomes.
6. View refresh pulls state from `StateStore` and updates TUI widgets.

## Useful Files to Read

- `gsdbot/tui/app.py`: submit action + control bar
- `gsdbot/kernel/core.py`: submit flow, scheduler callbacks, cycle execution
- `gsdbot/kernel/state_store.py`: event application and snapshot persistence
- `gsdbot/kernel/scheduler.py`: cycle orchestration and queue behavior
- `gsdbot/kernel/audit.py`: syscall audit entries and session logs

## Notes

- This codebase is still evolving; some syscall handlers may not be registered yet depending on your branch/config.
- If model credentials are missing, the task can remain in progress or fail quickly during agent execution.
- For model switching and API key setup, see `docs/MODEL_AND_API_KEY_GUIDE.md`.
