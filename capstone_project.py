"""Capstone: Multi-Agent Refund System.

Two specialist agents (RefundInitiator, RefundProcessor) cooperate via a
handoff to process a customer refund. Everything — demo DB, tools, schemas,
agentic loop, and driver — lives in this single file on purpose: it's a
teaching artifact for understanding how agentic tool-use loops work.

Run:
    export ANTHROPIC_API_KEY=sk-ant-...
    python "capstone_project.py"
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from typing import Any, Callable

from anthropic import Anthropic

MODEL = "claude-sonnet-4-6"
client = Anthropic()


# ---------------------------------------------------------------------------
# Section 1 — In-memory demo DB
# ---------------------------------------------------------------------------

CUSTOMERS: dict[str, dict] = {
    "C001": {"id": "C001", "name": "Jane Doe", "email": "jane@acme.com"},
    "C002": {"id": "C002", "name": "Raj Patel", "email": "raj@example.io"},
}

ORDERS: dict[str, dict] = {
    "O1001": {
        "id": "O1001",
        "customer_id": "C001",
        "item": "Wireless Headphones",
        "amount": 129.99,
        "status": "delivered",
        "days_since_delivery": 5,
    },
    "O1002": {
        "id": "O1002",
        "customer_id": "C002",
        "item": "Smart Watch",
        "amount": 249.00,
        "status": "delivered",
        "days_since_delivery": 45,  # outside 30-day refund window
    },
    "O1003": {
        "id": "O1003",
        "customer_id": "C001",
        "item": "USB-C Cable",
        "amount": 14.99,
        "status": "shipped",
        "days_since_delivery": None,
    },
}

REFUNDS: list[dict] = []

REFUND_WINDOW_DAYS = 30


# ---------------------------------------------------------------------------
# Section 2 — Tool implementations
# ---------------------------------------------------------------------------

def _trace(name: str, args: dict, result: Any) -> None:
    print(f"  [tool] {name}({json.dumps(args)}) -> {json.dumps(result)}")


def identify_customer(query: str) -> dict:
    q = query.strip().lower()
    for cust in CUSTOMERS.values():
        if cust["id"].lower() == q or cust["email"].lower() == q:
            result = dict(cust)
            _trace("identify_customer", {"query": query}, result)
            return result
    result = {"error": "not_found", "query": query}
    _trace("identify_customer", {"query": query}, result)
    return result


def lookup_order(order_id: str) -> dict:
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        result = {"error": "not_found", "order_id": order_id}
    else:
        result = dict(order)
    _trace("lookup_order", {"order_id": order_id}, result)
    return result


def check_refund_eligibility(order_id: str) -> dict:
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        result = {"eligible": False, "reason": "order not found"}
    elif order["status"] != "delivered":
        result = {"eligible": False, "reason": f"order status is '{order['status']}', must be 'delivered'"}
    elif order["days_since_delivery"] is None or order["days_since_delivery"] > REFUND_WINDOW_DAYS:
        result = {
            "eligible": False,
            "reason": f"delivered {order['days_since_delivery']} days ago, outside {REFUND_WINDOW_DAYS}-day window",
        }
    else:
        result = {"eligible": True, "reason": "within policy"}
    _trace("check_refund_eligibility", {"order_id": order_id}, result)
    return result


def handoff_to_processor(order_id: str, customer_id: str, amount: float, reason: str) -> dict:
    payload = {
        "order_id": order_id,
        "customer_id": customer_id,
        "amount": amount,
        "reason": reason,
    }
    result = {"handoff": "accepted", "payload": payload}
    _trace("handoff_to_processor", payload, result)
    return result


def process_refund(order_id: str, amount: float, reason: str) -> dict:
    refund = {
        "refund_id": f"R{uuid.uuid4().hex[:8].upper()}",
        "order_id": order_id,
        "amount": amount,
        "reason": reason,
        "status": "completed",
    }
    REFUNDS.append(refund)
    _trace("process_refund", {"order_id": order_id, "amount": amount, "reason": reason}, refund)
    return refund


def notify_customer(customer_id: str, message: str) -> dict:
    cust = CUSTOMERS.get(customer_id)
    email = cust["email"] if cust else "<unknown>"
    print(f"  [email -> {email}] {message}")
    result = {"notified": True, "to": email}
    _trace("notify_customer", {"customer_id": customer_id, "message": message}, result)
    return result


INITIATOR_IMPLS: dict[str, Callable[..., Any]] = {
    "identify_customer": identify_customer,
    "lookup_order": lookup_order,
    "check_refund_eligibility": check_refund_eligibility,
    "handoff_to_processor": handoff_to_processor,
}

PROCESSOR_IMPLS: dict[str, Callable[..., Any]] = {
    "process_refund": process_refund,
    "notify_customer": notify_customer,
}


# ---------------------------------------------------------------------------
# Section 3 — Tool JSON schemas (Anthropic tool-use format)
# ---------------------------------------------------------------------------

INITIATOR_TOOLS: list[dict] = [
    {
        "name": "identify_customer",
        "description": "Look up a customer by their customer id (e.g. C001) or email address. Returns the customer record, or an error object if not found.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Customer id or email to search for."}
            },
            "required": ["query"],
        },
    },
    {
        "name": "lookup_order",
        "description": "Fetch an order by its order id (e.g. O1001). Returns order details including item, amount, status, and days since delivery.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The order id to look up."}
            },
            "required": ["order_id"],
        },
    },
    {
        "name": "check_refund_eligibility",
        "description": (
            "Determine whether an order is eligible for a refund under company policy. "
            "Policy: order must be 'delivered' and within the 30-day return window."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The order id to evaluate."}
            },
            "required": ["order_id"],
        },
    },
    {
        "name": "handoff_to_processor",
        "description": (
            "Hand this approved refund case off to the RefundProcessor agent. "
            "Call this ONLY after eligibility has been confirmed. After calling this tool, "
            "briefly summarize the handoff and stop — the processor takes it from here."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "customer_id": {"type": "string"},
                "amount": {"type": "number", "description": "Refund amount in the order's currency."},
                "reason": {"type": "string", "description": "Short reason for the refund."},
            },
            "required": ["order_id", "customer_id", "amount", "reason"],
        },
    },
]

PROCESSOR_TOOLS: list[dict] = [
    {
        "name": "process_refund",
        "description": "Execute the refund against the payments ledger. Returns the newly created refund record.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "amount": {"type": "number"},
                "reason": {"type": "string"},
            },
            "required": ["order_id", "amount", "reason"],
        },
    },
    {
        "name": "notify_customer",
        "description": "Send a short confirmation message to the customer about their refund.",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "message": {"type": "string", "description": "Short, friendly confirmation message."},
            },
            "required": ["customer_id", "message"],
        },
    },
]


# ---------------------------------------------------------------------------
# Section 4 — Generic agentic loop
# ---------------------------------------------------------------------------

def _cache_tools(tools: list[dict]) -> list[dict]:
    """Mark the final tool schema with cache_control so the tools block is cached."""
    if not tools:
        return tools
    cached = [dict(t) for t in tools]
    cached[-1] = {**cached[-1], "cache_control": {"type": "ephemeral"}}
    return cached


def run_agent_loop(
    *,
    agent_name: str,
    system_prompt: str,
    tools: list[dict],
    tool_impls: dict[str, Callable[..., Any]],
    user_message: str,
    max_turns: int = 10,
) -> tuple[list[dict], dict | None]:
    """Drive one agent through a tool_use loop until it stops calling tools.

    Returns (messages, handoff_payload). handoff_payload is non-None only if
    the agent called handoff_to_processor.
    """
    system = [
        {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
    ]
    messages: list[dict] = [{"role": "user", "content": user_message}]
    cached_tools = _cache_tools(tools)
    handoff_payload: dict | None = None

    for turn in range(1, max_turns + 1):
        print(f"\n=== [{agent_name}] turn {turn} ===")
        response = client.messages.create(
            model=MODEL,
            max_tokens=1024,
            system=system,
            tools=cached_tools,
            messages=messages,
        )

        # Print any assistant text so the loop is visible.
        for block in response.content:
            if block.type == "text" and block.text.strip():
                print(f"[{agent_name}] {block.text.strip()}")

        # Record the assistant turn verbatim.
        messages.append(
            {
                "role": "assistant",
                "content": [block.model_dump() for block in response.content],
            }
        )

        if response.stop_reason != "tool_use":
            break

        # Dispatch every tool_use block and collect tool_result blocks.
        tool_results: list[dict] = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            impl = tool_impls.get(block.name)
            if impl is None:
                result_content = json.dumps({"error": f"unknown tool '{block.name}'"})
                is_error = True
            else:
                try:
                    result = impl(**block.input)
                    result_content = json.dumps(result)
                    is_error = False
                    if block.name == "handoff_to_processor":
                        handoff_payload = result["payload"]
                except Exception as exc:  # surface errors back to the model
                    result_content = json.dumps({"error": str(exc)})
                    is_error = True
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_content,
                    "is_error": is_error,
                }
            )

        messages.append({"role": "user", "content": tool_results})
    else:
        print(f"[{agent_name}] hit max_turns={max_turns}, stopping")

    return messages, handoff_payload


# ---------------------------------------------------------------------------
# Section 5 & 6 — Agent system prompts
# ---------------------------------------------------------------------------

INITIATOR_SYSTEM = """You are RefundInitiator, a customer-service agent responsible for intake of refund requests.

Your workflow:
1. Identify the customer using `identify_customer` (they may give an email or a customer id).
2. Look up the order using `lookup_order`.
3. Verify the customer on the order matches the requester. If not, refuse.
4. Call `check_refund_eligibility` to apply the policy (delivered + within 30 days).
5. If eligible, call `handoff_to_processor` with order_id, customer_id, amount, and a short reason. Then stop — do not call any more tools.
6. If not eligible, or if the customer/order is not found, explain briefly and stop. Do NOT call `handoff_to_processor` in that case.

Be concise. Always use tools to get facts — never invent customer or order data."""

PROCESSOR_SYSTEM = """You are RefundProcessor, a back-office agent that executes pre-approved refunds.

The case you receive has already been approved by RefundInitiator, so do NOT re-litigate eligibility.

Your workflow:
1. Call `process_refund` with the provided order_id, amount, and reason.
2. Call `notify_customer` with a short, friendly confirmation message including the refund id.
3. Output a one-sentence summary of what you did. Then stop.

Be concise."""


# ---------------------------------------------------------------------------
# Section 7 — Handoff coordinator
# ---------------------------------------------------------------------------

def handle_refund_request(user_request: str) -> None:
    print(f"\n>>> User request: {user_request}")

    _, handoff = run_agent_loop(
        agent_name="RefundInitiator",
        system_prompt=INITIATOR_SYSTEM,
        tools=INITIATOR_TOOLS,
        tool_impls=INITIATOR_IMPLS,
        user_message=user_request,
    )

    if handoff is None:
        print("\n[coordinator] No handoff — request was declined or unresolved by the initiator.")
        return

    print(f"\n[coordinator] Handoff received: {json.dumps(handoff)}")

    processor_prompt = (
        "Approved refund case from RefundInitiator. "
        f"Execute the refund and notify the customer.\n\nCase details (JSON):\n{json.dumps(handoff)}"
    )
    run_agent_loop(
        agent_name="RefundProcessor",
        system_prompt=PROCESSOR_SYSTEM,
        tools=PROCESSOR_TOOLS,
        tool_impls=PROCESSOR_IMPLS,
        user_message=processor_prompt,
    )


# ---------------------------------------------------------------------------
# Section 8 — Scripted scenarios
# ---------------------------------------------------------------------------

SCENARIOS: list[tuple[str, str]] = [
    (
        "Happy path: Jane requests refund for recently-delivered headphones",
        "Hi, this is jane@acme.com. I'd like a refund for order O1001 — the headphones stopped working after a few days.",
    ),
    (
        "Policy rejection: Raj requests refund on 45-day-old watch",
        "Hello, I'm raj@example.io. Please refund order O1002, I'm not happy with the smart watch.",
    ),
    (
        "Unknown customer and order",
        "Refund order O9999 for unknown@nobody.com please.",
    ),
]


def main() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        sys.exit(1)

    for title, request in SCENARIOS:
        print("\n" + "=" * 72)
        print(f"SCENARIO: {title}")
        print("=" * 72)
        handle_refund_request(request)

    print("\n" + "=" * 72)
    print(f"FINAL REFUND LEDGER ({len(REFUNDS)} entries):")
    for r in REFUNDS:
        print(f"  - {r}")
    print("=" * 72)


if __name__ == "__main__":
    main()
