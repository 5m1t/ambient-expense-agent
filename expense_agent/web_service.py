import base64
import json
import logging
from typing import Any, Dict
from fastapi import FastAPI, HTTPException
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from expense_agent.agent import root_agent
from expense_agent.app_utils.telemetry import setup_telemetry

# Configure standard Python logging for console logs
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("expense_agent.web_service")

# Setup telemetry: Set otel_to_cloud=False
setup_telemetry(otel_to_cloud=False)

app = FastAPI(title="Ambient Expense Agent Pub/Sub Service")

# Setup ADK session service and runner
session_service = InMemorySessionService()
runner = Runner(
    agent=root_agent,
    session_service=session_service,
    app_name="expense_agent",
    auto_create_session=True
)

def normalize_subscription(subscription_path: str) -> str:
    """
    Normalizes a fully-qualified subscription path to a short name.
    Example: 'projects/my-project/subscriptions/my-sub' -> 'my-sub'
    """
    if subscription_path and "/" in subscription_path:
        return subscription_path.split("/")[-1]
    return subscription_path or "default-subscription"

@app.post("/apps/expense_agent/trigger/pubsub")
@app.post("/pubsub")
@app.post("/")
async def handle_pubsub(payload: Dict[str, Any]):
    """
    Accepts Pub/Sub trigger messages and feeds each one into the agent workflow.
    """
    logger.info(f"Received request payload: {payload}")
    
    # 1. Normalize session ID from subscription path
    subscription_path = payload.get("subscription")
    session_id = normalize_subscription(subscription_path)
    logger.info(f"Normalized subscription path to session ID: {session_id}")
    
    # 2. Extract message data
    message_data = payload.get("message")
    if not message_data:
        # Fallback if request is not wrapped in Pub/Sub message structure
        logger.warning("Missing 'message' wrapper; parsing payload as direct input data")
        message_data = payload

    # 3. Ensure the message has a "data" wrapper (as parse_expense expects either
    # a base64 string or dictionary wrapped under "data")
    if "data" not in message_data:
        logger.info("Wrapping direct input data under 'data' key")
        message_data = {"data": message_data}

    try:
        # 4. Serialize to JSON string and pass to ADK workflow runner
        input_text = json.dumps(message_data)
        message = types.Content(
            role="user",
            parts=[types.Part.from_text(text=input_text)]
        )
        
        logger.info(f"Running agent workflow for session {session_id}")
        events = list(
            runner.run(
                new_message=message,
                user_id="pubsub_trigger",
                session_id=session_id
            )
        )
        
        # 5. Process events and format response
        response_events = []
        status = "unknown"
        method = "none"
        
        for event in events:
            # Log event details to console using standard Python logging
            logger.info(f"Workflow Event: {event}")
            
            event_text = ""
            function_calls = []
            if event.content and event.content.parts:
                part_texts = []
                for part in event.content.parts:
                    if part.text:
                        part_texts.append(part.text)
                    elif part.function_call:
                        fc = part.function_call
                        function_calls.append({
                            "name": fc.name,
                            "args": fc.args,
                            "id": fc.id
                        })
                        if fc.args and "message" in fc.args:
                            part_texts.append(fc.args["message"])
                event_text = "".join(part_texts)
                
            event_info = {
                "author": event.author,
                "content": event_text,
                "output": event.output,
                "function_calls": function_calls,
                "state_delta": event.actions.state_delta if event.actions else None
            }
            response_events.append(event_info)
            
            # Extract approval status if updated
            if event.actions and event.actions.state_delta:
                if "status" in event.actions.state_delta:
                    status = event.actions.state_delta["status"]
                if "method" in event.actions.state_delta:
                    method = event.actions.state_delta["method"]
                    
        return {
            "status": "success",
            "session_id": session_id,
            "agent_status": status,
            "method": method,
            "events": response_events
        }
        
    except Exception as e:
        logger.exception(f"Exception raised during agent execution: {e}")
        raise HTTPException(status_code=500, detail=str(e))
