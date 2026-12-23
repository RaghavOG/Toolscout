"""Calls to another company's API. ToolScout sees the request being sent and holds it for a person."""

import json
import os
import urllib.request

from toolscout import tool

API = os.environ.get("BILLING_API", "https://billing.example.com")


def send(method: str, path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        API + path, method=method, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {os.environ['BILLING_KEY']}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


@tool(examples=["customer was charged twice"])
def refund_payment(payment_id: str, reason: str) -> dict:
    """Refund a payment in the billing system."""
    return send("POST", "/refunds", {"payment": payment_id, "reason": reason})
