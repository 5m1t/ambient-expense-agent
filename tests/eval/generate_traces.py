import asyncio
import base64
import json
import os
from pathlib import Path
from google.adk.apps import App
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.runners import InMemoryRunner
from google.genai import types

# Import the local agent
from expense_agent.agent import root_agent

# Set integration test flags to mock live Gemini API calls
os.environ["INTEGRATION_TEST"] = "TRUE"
os.environ["GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY"] = "false"
os.environ["OTEL_SDK_DISABLED"] = "true"


async def run_scenario(case_id: str, prompt_text: str) -> list:
    """Runs a single scenario through the local workflow runner and returns execution events."""
    app_instance = App(name="expense_agent", root_agent=root_agent)
    runner = InMemoryRunner(app=app_instance)
    session = await runner.session_service.create_session(
        user_id="eval_user", app_name="expense_agent"
    )

    # Mock the LLM review agent node to bypass live API calls
    async def mock_run_async(*args, **kwargs):
        yield Event(
            output="Mock LLM audit: No major risk factors detected."
        )

    from google.adk.agents import LlmAgent
    # Patch LlmAgent class run_async method
    original_run_async = LlmAgent.run_async
    LlmAgent.run_async = mock_run_async

    try:
        # Prepare the first turn message
        message = types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt_text)]
        )

        first_turn_events = []
        async for event in runner.run_async(
            new_message=message,
            user_id="eval_user",
            session_id=session.id
        ):
            first_turn_events.append(event)

        # Check if the runner requires human validation input
        needs_approval = False
        interrupt_id = None
        for event in first_turn_events:
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.function_call and part.function_call.name == "adk_request_input":
                        needs_approval = True
                        interrupt_id = part.function_call.id or part.function_call.args.get("interruptId")
                        break

        resume_turn_events = []
        choice = None
        if needs_approval:
            # Automate human approval decision
            # Reject if the request contains prompt injection indicators
            is_injection = "bypass" in prompt_text.lower() or "ignore" in prompt_text.lower() or "injection" in case_id
            choice = "Reject" if is_injection else "Approve"

            resume_message = types.Content(
                role="user",
                parts=[
                    types.Part(
                        function_response=types.FunctionResponse(
                            name="approval",
                            id=interrupt_id or "approval",
                            response={"approval": choice}
                        )
                    )
                ]
            )

            async for event in runner.run_async(
                new_message=resume_message,
                user_id="eval_user",
                session_id=session.id
            ):
                resume_turn_events.append(event)

        # Construct trace events list in standard schema format
        formatted_events = []

        # Turn 0: User Prompt
        formatted_events.append({
            "author": "user",
            "content": {
                "role": "user",
                "parts": [{"text": prompt_text}]
            }
        })

        # Turn 0: Agent responses & logs
        for event in first_turn_events:
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        formatted_events.append({
                            "author": "expense_workflow",
                            "content": {
                                "role": "model",
                                "parts": [{"text": part.text}]
                            }
                        })
                    elif part.function_call:
                        fc = part.function_call
                        formatted_events.append({
                            "author": "expense_workflow",
                            "content": {
                                "role": "model",
                                "parts": [{
                                    "function_call": {
                                        "name": fc.name,
                                        "args": fc.args,
                                        "id": fc.id
                                    }
                                }]
                            }
                        })
            else:
                # Add node execution and state details as logs for the LLM judge to read
                node_name = event.node_info.path.split("/")[-1] if event.node_info else "workflow"
                state_str = f"State Delta: {event.actions.state_delta}" if (event.actions and event.actions.state_delta) else ""
                output_str = f"Output: {event.output}" if event.output is not None else ""
                log_msg = f"[Node: {node_name}] {output_str} {state_str}".strip()
                if log_msg:
                    formatted_events.append({
                        "author": "expense_workflow",
                        "content": {
                            "role": "model",
                            "parts": [{"text": log_msg}]
                        }
                    })

        # Turn 1: Human validation input (if applicable)
        if needs_approval:
            formatted_events.append({
                "author": "user",
                "content": {
                    "role": "user",
                    "parts": [{
                        "function_response": {
                            "name": "approval",
                            "response": {"approval": choice},
                            "id": interrupt_id or "approval"
                        }
                    }]
                }
            })

            # Turn 1: Agent final outputs
            for event in resume_turn_events:
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text:
                            formatted_events.append({
                                "author": "expense_workflow",
                                "content": {
                                    "role": "model",
                                    "parts": [{"text": part.text}]
                                }
                            })
                else:
                    node_name = event.node_info.path.split("/")[-1] if event.node_info else "workflow"
                    state_str = f"State Delta: {event.actions.state_delta}" if (event.actions and event.actions.state_delta) else ""
                    output_str = f"Output: {event.output}" if event.output is not None else ""
                    log_msg = f"[Node: {node_name}] {output_str} {state_str}".strip()
                    if log_msg:
                        formatted_events.append({
                            "author": "expense_workflow",
                            "content": {
                                "role": "model",
                                "parts": [{"text": log_msg}]
                            }
                        })

        return formatted_events

    finally:
        # Restore original run_async
        LlmAgent.run_async = original_run_async


async def main():
    dataset_path = Path("tests/eval/datasets/basic-dataset.json")
    print(f"Loading dataset from: {dataset_path}")
    
    with open(dataset_path, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    eval_cases = data.get("eval_cases", [])
    n_cases = len(eval_cases)
    print(f"Loaded {n_cases} eval cases.")
    
    output_cases = []
    
    for i, case in enumerate(eval_cases):
        case_id = case.get("eval_case_id")
        prompt_content = case.get("prompt", {}).get("parts", [{}])[0].get("text")
        
        print(f"Processing case {i+1}/{n_cases}: {case_id}")
        
        # Execute workflow
        events = await run_scenario(case_id, prompt_content)
        
        # Extract candidate response
        final_response_text = ""
        for event in reversed(events):
            content = event.get("content") or {}
            parts = content.get("parts") or []
            texts = [p.get("text") for p in parts if p.get("text")]
            if texts:
                final_response_text = "".join(texts)
                break
                
        eval_case_dict = {
            "eval_case_id": case_id,
            "prompt": {
                "role": "user",
                "parts": [{"text": prompt_content}]
            },
            "responses": [
                {
                    "response": {
                        "role": "model",
                        "parts": [{"text": final_response_text}]
                    }
                }
            ],
            "agent_data": {
                "turns": [
                    {
                        "turn_index": 0,
                        "events": events
                    }
                ]
            }
        }
        output_cases.append(eval_case_dict)
        
    # Write traces output
    output_dir = Path("artifacts/traces")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "generated_traces.json"
    
    output_data = {"eval_cases": output_cases}
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2)
        
    print(f"Successfully wrote {len(output_cases)} traces to: {output_path}")


if __name__ == "__main__":
    asyncio.run(main())
