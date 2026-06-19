import base64
import json
import os
import pytest
from fastapi.testclient import TestClient

# Set environment variables for the test context
os.environ["INTEGRATION_TEST"] = "TRUE"
os.environ["GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY"] = "false"
os.environ["OTEL_SDK_DISABLED"] = "true"

from google.adk.events.event import Event
from expense_agent.agent import root_agent
from expense_agent.web_service import app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Fixture to provide a TestClient and mock external services."""
    monkeypatch.setenv("INTEGRATION_TEST", "TRUE")
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", "false")
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")

    # Mock the LLM review agent node to bypass live API calls
    async def mock_run_async(*args, **kwargs):
        yield Event(
            output="Mock LLM audit: No major risk factors detected."
        )

    llm_review_node = next(n for n in root_agent.graph.nodes if n.name == "llm_review")
    monkeypatch.setattr(type(llm_review_node), "run_async", mock_run_async)

    return TestClient(app)


def test_web_service_auto_approve(client: TestClient) -> None:
    """
    Test that expenses under $100 are automatically approved,
    and subscription name normalization is executed.
    """
    expense_data = {
        "amount": 45.50,
        "submitter": "Alice",
        "category": "Travel",
        "description": "Taxi to airport",
        "date": "2026-06-18",
    }
    encoded_data = base64.b64encode(json.dumps(expense_data).encode("utf-8")).decode("utf-8")

    payload = {
        "message": {
            "data": encoded_data,
            "messageId": "12345"
        },
        "subscription": "projects/my-test-project/subscriptions/expense-auto-sub"
    }

    response = client.post("/pubsub", json=payload)
    assert response.status_code == 200
    
    resp_json = response.json()
    assert resp_json["status"] == "success"
    # Verify subscription normalization down to short name
    assert resp_json["session_id"] == "expense-auto-sub"
    assert resp_json["agent_status"] == "approved"
    assert resp_json["method"] == "auto-approve"


def test_web_service_human_approval_routing(client: TestClient) -> None:
    """
    Test that expenses >= $100 route to human approval.
    """
    expense_data = {
        "amount": 150.00,
        "submitter": "Bob",
        "category": "Equipment",
        "description": "New monitor",
        "date": "2026-06-18",
    }
    encoded_data = base64.b64encode(json.dumps(expense_data).encode("utf-8")).decode("utf-8")

    payload = {
        "message": {
            "data": encoded_data,
            "messageId": "67890"
        },
        "subscription": "projects/my-test-project/subscriptions/expense-human-sub"
    }

    response = client.post("/", json=payload)
    assert response.status_code == 200
    
    resp_json = response.json()
    assert resp_json["status"] == "success"
    assert resp_json["session_id"] == "expense-human-sub"
    # Should be unknown status initially since human approval is requested (workflow paused)
    assert resp_json["agent_status"] == "unknown"
    
    # Check if a RequestInput event is returned in the response event list
    events = resp_json["events"]
    assert any(
        "Please approve or reject" in str(event.get("content") or "") or
        "Please approve or reject" in str(event.get("output") or "")
        for event in events
    )


def test_web_service_direct_payload_fallback(client: TestClient) -> None:
    """
    Test fallback to direct parsing when Pub/Sub message wrapper is missing.
    """
    expense_data = {
        "amount": 35.00,
        "submitter": "Charlie",
        "category": "Meals",
        "description": "Lunch meeting",
        "date": "2026-06-18",
    }

    # Direct post without Pub/Sub message structure
    response = client.post("/pubsub", json=expense_data)
    assert response.status_code == 200
    
    resp_json = response.json()
    assert resp_json["status"] == "success"
    assert resp_json["session_id"] == "default-subscription"
    assert resp_json["agent_status"] == "approved"
    assert resp_json["method"] == "auto-approve"
