# Model and API Key Guide

This guide explains how to change models and provide provider credentials in GSDBot.

## Current Behavior (Important)

- Model selection is supported in:
  - CLI: `gsdbot agent run ... --model <model>`
  - TUI: top bar `Model` input
  - Config: `agent.model.default_model`
- API keys are read from environment variables (recommended).
- There is currently no built-in secure API key prompt/storage in the TUI.

## Provider Quick Reference

- Ollama (local): no API key required
  - Model format: `ollama/<model_name>`
  - Example: `ollama/llama3`
- Anthropic:
  - Set `ANTHROPIC_API_KEY`
  - Example model: `claude-3-5-sonnet-20241022`
- OpenAI:
  - Set `OPENAI_API_KEY`
  - Example model: `gpt-4`

## CLI: Change Model Per Task

Use `--model` per command:

```bash
gsdbot --path ~/.gsdbot/demo agent run "Review this repo" --model ollama/llama3
```

Cloud provider examples:

```bash
ANTHROPIC_API_KEY="your-key" \
gsdbot --path ~/.gsdbot/demo agent run "Analyze architecture" --model claude-3-5-sonnet-20241022
```

```bash
OPENAI_API_KEY="your-key" \
gsdbot --path ~/.gsdbot/demo agent run "Summarize risks" --model gpt-4
```

## TUI: Change Model and Run Task

1. Launch TUI (local Ollama example):

```bash
gsdbot --path ~/.gsdbot/demo tui
```

2. In the top controls:
- Enter task text
- Set `Model` field (for example `ollama/llama3`, `gpt-4`, `claude-3-5-sonnet-20241022`)
- Click `Run Task` (or press `n`)

3. For cloud models, start TUI with key set in the same shell:

```bash
ANTHROPIC_API_KEY="your-key" gsdbot --path ~/.gsdbot/demo tui
```

```bash
OPENAI_API_KEY="your-key" gsdbot --path ~/.gsdbot/demo tui
```

The submitted task will use whatever model string is in the TUI model input.

## Set Default Model for the Whole System

Create or edit `~/.gsdbot/config.yaml`:

```yaml
agent:
  model:
    available_models:
      - ollama/llama3
      - claude-3-5-sonnet-20241022
      - gpt-4
    default_model: ollama/llama3
    temperature: 0.7
    max_tokens: 4096
```

Then run tasks without passing `--model` unless you want an override.

## Recommended Local-First Setup

```bash
ollama serve
ollama pull llama3
gsdbot --path ~/.gsdbot/demo init
gsdbot --path ~/.gsdbot/demo tui
```

Use `ollama/llama3` in TUI or CLI by default. Switch to cloud models only for tasks where quality or capability justifies external API usage.

## Troubleshooting

- `Model not found` (Ollama): run `ollama pull <model_name>` and use `ollama/<model_name>` in GSDBot.
- Auth error (Anthropic/OpenAI): verify `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` is exported in the shell before launching GSDBot.
- Task appears queued but no useful output: check audit panel/logs and confirm model string and credentials are valid.
