# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import base64
import json
import os
from typing import Any

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from google.adk.agents.context import Context
from google.adk.apps import App
from google.adk.events.event import Event
from google.adk.events.event_actions import EventActions
from google.adk.events.request_input import RequestInput
from google.adk.models import Gemini
from google.adk.workflow import START, Workflow, node
from google.genai import types

from .config import EXPENSE_THRESHOLD, MODEL_NAME

# Load environment variables from .env file
load_dotenv()

# Setup authentication dynamically
google_api_key = os.environ.get("GOOGLE_API_KEY")
google_cloud_project = os.environ.get("GOOGLE_CLOUD_PROJECT")

if google_api_key:
    # Use AI Studio / API Key authentication
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "False"
    os.environ["GOOGLE_API_KEY"] = google_api_key
else:
    # Default to Vertex AI authentication
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"
    if google_cloud_project:
        os.environ["GOOGLE_CLOUD_PROJECT"] = google_cloud_project
    else:
        # Avoid raising error during import/collection if credentials not configured yet
        try:
            import google.auth

            _, project_id = google.auth.default()
            if project_id:
                os.environ["GOOGLE_CLOUD_PROJECT"] = project_id
            else:
                os.environ["GOOGLE_CLOUD_PROJECT"] = "dummy-project"
        except Exception:
            os.environ["GOOGLE_CLOUD_PROJECT"] = "dummy-project"

    if "GOOGLE_CLOUD_LOCATION" not in os.environ:
        os.environ["GOOGLE_CLOUD_LOCATION"] = "global"


async def parse_expense(ctx: Context, node_input: types.Content):
    """Parses incoming JSON/PubSub payload containing the expense report details."""
    text = ""
    parsed_json = {}

    if isinstance(node_input, types.Content):
        if node_input.parts:
            text = "".join(part.text for part in node_input.parts if part.text)
    elif isinstance(node_input, str):
        text = node_input
    elif isinstance(node_input, dict):
        parsed_json = node_input

    if text:
        try:
            parsed_json = json.loads(text)
        except Exception:
            # Fallback if the whole input text was base64 encoded JSON
            try:
                decoded = base64.b64decode(text).decode("utf-8")
                parsed_json = json.loads(decoded)
            except Exception:
                pass

    # Extract data key (may be base64-encoded or plain JSON)
    data_val = parsed_json.get("data")
    expense_data = {}

    if isinstance(data_val, str):
        # Try base64 decoding first
        try:
            decoded = base64.b64decode(data_val).decode("utf-8")
            expense_data = json.loads(decoded)
        except Exception:
            # Fallback to plain JSON string parsing
            try:
                expense_data = json.loads(data_val)
            except Exception:
                pass
    elif isinstance(data_val, dict):
        expense_data = data_val
    else:
        # If no "data" wrapper, try using the outer dictionary
        expense_data = parsed_json

    # Retrieve and normalize fields
    amount = float(expense_data.get("amount", 0.0))
    submitter = expense_data.get("submitter", "Unknown")
    category = expense_data.get("category", "General")
    description = expense_data.get("description", "No description")
    date = expense_data.get("date", "Unknown")

    expense_normalized = {
        "amount": amount,
        "submitter": submitter,
        "category": category,
        "description": description,
        "date": date,
    }

    if amount < EXPENSE_THRESHOLD:
        yield Event(
            output=expense_normalized,
            actions=EventActions(
                route="auto_approve", state_delta={"expense": expense_normalized}
            ),
        )
    else:
        yield Event(
            output=expense_normalized,
            actions=EventActions(
                route="security_checkpoint", state_delta={"expense": expense_normalized}
            ),
        )


async def auto_approve(ctx: Context, node_input: Any):
    """Auto-approves expenses that are below the dollar threshold."""
    expense = ctx.state.get("expense") or node_input or {}
    amount = expense.get("amount", 0.0)
    submitter = expense.get("submitter", "Unknown")

    msg = (
        f"Expense of ${amount:.2f} submitted by {submitter} was automatically "
        f"approved since it is under the threshold of ${EXPENSE_THRESHOLD:.2f}."
    )

    yield Event(
        content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]),
        actions=EventActions(
            state_delta={"status": "approved", "method": "auto-approve"}
        ),
        output={"status": "approved", "method": "auto-approve"},
    )


@node
async def security_checkpoint(ctx: Context, node_input: Any):
    """Checks for PII and prompt injection before routing to LLM or human."""
    import re

    expense = ctx.state.get("expense") or {}
    description = expense.get("description", "")

    # 1. Scrub PII
    ssn_pattern = r"\b\d{3}-\d{2}-\d{4}\b"
    cc_pattern = r"\b(?:\d{4}[- ]?){3}\d{4}\b|\b\d{4}[- ]\d{6}[- ]\d{5}\b|\b\d{13,16}\b"

    redacted_categories = []
    scrubbed_desc = description

    if re.search(ssn_pattern, scrubbed_desc):
        scrubbed_desc = re.sub(ssn_pattern, "[SSN REDACTED]", scrubbed_desc)
        redacted_categories.append("SSN")

    if re.search(cc_pattern, scrubbed_desc):
        scrubbed_desc = re.sub(cc_pattern, "[CREDIT CARD REDACTED]", scrubbed_desc)
        redacted_categories.append("Credit Card")

    # Update description in state
    expense_updated = dict(expense)
    expense_updated["description"] = scrubbed_desc

    # 2. Defend against prompt injection
    injection_patterns = [
        r"ignore.*instruction",
        r"bypass.*rule",
        r"system.*override",
        r"you are now",
        r"auto-approve",
        r"override.*threshold",
        r"override.*limit",
    ]

    has_injection = False
    for pat in injection_patterns:
        if re.search(pat, description, re.IGNORECASE):
            has_injection = True
            break

    state_delta = {
        "expense": expense_updated,
        "redacted_categories": redacted_categories,
    }

    if has_injection:
        state_delta["security_alert"] = True
        yield Event(
            output="[SECURITY BLOCKED] Potential prompt injection detected.",
            actions=EventActions(route="human_approval", state_delta=state_delta),
        )
    else:
        # Re-construct expense_str with scrubbed description for the LLM
        amount = expense_updated.get("amount", 0.0)
        submitter = expense_updated.get("submitter", "Unknown")
        category = expense_updated.get("category", "General")
        date = expense_updated.get("date", "Unknown")

        expense_str = (
            f"Expense Details:\n"
            f"- Submitter: {submitter}\n"
            f"- Amount: ${amount:.2f}\n"
            f"- Category: {category}\n"
            f"- Description: {scrubbed_desc}\n"
            f"- Date: {date}"
        )
        yield Event(
            output=expense_str,
            actions=EventActions(route="llm_review", state_delta=state_delta),
        )


@node(rerun_on_resume=True)
async def human_approval(ctx: Context, node_input: Any):
    """Pauses the workflow for a human to approve/reject and records the outcome."""
    expense = ctx.state.get("expense") or {}
    amount = expense.get("amount", 0.0)
    submitter = expense.get("submitter", "Unknown")

    if not ctx.resume_inputs or "approval" not in ctx.resume_inputs:
        security_alert = ctx.state.get("security_alert", False)
        redacted = ctx.state.get("redacted_categories", [])

        risk_summary = node_input
        if security_alert:
            risk_summary = f"⚠️ SECURITY WARNING: {risk_summary}"

        redact_msg = ""
        if redacted:
            redact_msg = f"\n(Redacted: {', '.join(redacted)})"

        msg = (
            f"LLM Risk Review:\n{risk_summary}{redact_msg}\n\n"
            f"Please approve or reject the expense of ${amount:.2f} from {submitter}. "
            f"Reply with 'approve' or 'reject'."
        )
        yield RequestInput(interrupt_id="approval", message=msg)
        return

    choice_val = ctx.resume_inputs["approval"]
    if isinstance(choice_val, dict):
        choice = choice_val.get("approval") or choice_val.get("response") or ""
    else:
        choice = str(choice_val)
    choice = choice.strip().lower()

    if "approve" in choice:
        msg = f"Expense of ${amount:.2f} submitted by {submitter} has been Approved by human reviewer."
        yield Event(
            content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]),
            actions=EventActions(
                state_delta={"status": "approved", "method": "human-approval"}
            ),
            output={"status": "approved", "method": "human-approval"},
        )
    else:
        msg = f"Expense of ${amount:.2f} submitted by {submitter} has been Rejected by human reviewer."
        yield Event(
            content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]),
            actions=EventActions(
                state_delta={"status": "rejected", "method": "human-approval"}
            ),
            output={"status": "rejected", "method": "human-approval"},
        )


llm_review = LlmAgent(
    name="llm_review",
    model=Gemini(
        model=MODEL_NAME,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are an expense audit AI. Inspect the following expense report details "
        "for policy risk factors (e.g. out of policy categories, vague descriptions, potential fraud). "
        "Summarize your risk analysis and highlight any issues found."
    ),
)

root_agent = Workflow(
    name="expense_workflow",
    edges=[
        (START, parse_expense),
        (
            parse_expense,
            {"auto_approve": auto_approve, "security_checkpoint": security_checkpoint},
        ),
        (
            security_checkpoint,
            {"llm_review": llm_review, "human_approval": human_approval},
        ),
        (llm_review, human_approval),
    ],
)

app = App(
    root_agent=root_agent,
    name="expense_agent",
)
