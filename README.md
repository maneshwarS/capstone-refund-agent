# Multi-Agent Refund System — Capstone

A single-file, teaching-focused demo of a **multi-agent AI system** built on the Anthropic Claude API. Two specialist agents cooperate to handle a customer refund end-to-end:

1. **RefundInitiator** identifies the customer, looks up the order, and checks refund eligibility.
2. **RefundProcessor** executes the refund and notifies the customer.

Everything lives in one file — `capstone_project.py` — so you can read the whole system top-to-bottom in a sitting.

## Setup

```bash
# 1. Install the dependency
pip install anthropic

# 2. Get an API key from https://console.anthropic.com
# 3. Export it in your shell (or copy .env.example to .env)
export ANTHROPIC_API_KEY=sk-ant-...
```

## Run

```bash
python capstone_project.py
```

This runs three scripted scenarios back-to-back:

| # | Scenario | Expected outcome |
|---|---|---|
| 1 | Jane wants a refund for a recently-delivered order | Approved → refund processed |
| 2 | Raj wants a refund for a 45-day-old order | Declined (outside 30-day window) |
| 3 | Unknown customer and unknown order | Rejected at intake |

Tool calls and agent turns are printed to the terminal so you can see the loop in action.

## How it works (brief)

The architecture has **three** actors, not two:

- **Python coordinator** (`handle_refund_request`) — plain Python, no LLM. Drives the flow and carries data between agents.
- **RefundInitiator** — a Claude instance with `identify_customer`, `lookup_order`, `check_refund_eligibility`, `handoff_to_processor` tools.
- **RefundProcessor** — a separate Claude instance with `process_refund`, `notify_customer` tools.

Each "agent" is really a **loop** (`run_agent_loop`) that repeatedly calls `client.messages.create(...)`, dispatches any `tool_use` blocks the model emits, appends the tool results to the running message list, and calls again — until the model stops requesting tools.

Context passes **between** agents via a structured handoff: when the initiator calls `handoff_to_processor`, Python captures the arguments as a dict and injects that dict (as JSON embedded in an English seed message) as the first user turn of the processor's fresh conversation. The two Claude instances never share a message history.

## File layout

```
capstone_project.py
├─ Section 1: In-memory demo DB (customers, orders, refunds ledger)
├─ Section 2: Tool implementations
├─ Section 3: Tool JSON schemas (one set per agent)
├─ Section 4: Generic agentic loop `run_agent_loop(...)`
├─ Section 5/6: Agent system prompts
├─ Section 7: Handoff coordinator `handle_refund_request(...)`
└─ Section 8: Scripted scenarios
```

## Requirements

- Python 3.10+
- `anthropic` Python SDK
- An Anthropic API key with a small amount of credit (three scenarios cost pennies)

## Notes

- The "database" is in-memory Python dicts — state resets every run.
- `process_refund` appends to a list; no real payment provider integration.
- Model: `claude-sonnet-4-6`. Prompt caching is applied to system prompts and tool schemas.
