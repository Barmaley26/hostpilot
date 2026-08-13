"""Local end-to-end test: guest inquiry in -> autonomous handling -> reply."""
import asyncio, os, sys
from dotenv import load_dotenv
load_dotenv()

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("HOSTPILOT_DATA", "/tmp/hostpilot_data.json")
if os.path.exists("/tmp/hostpilot_data.json"):
    os.remove("/tmp/hostpilot_data.json")

from google.adk.runners import InMemoryRunner
from google.genai import types
from app.agent import root_agent


INQUIRY = (
    "Hi! We are a family of 6 (4 adults, 2 kids). We'd love to stay at your "
    "villa from December 20 to December 28. Is it free for Christmas? "
    "If yes please book it for us. My name is Sarah Mitchell, "
    "email sarah.m@example.com"
)


async def main():
    runner = InMemoryRunner(agent=root_agent)
    session = await runner.session_service.create_session(
        app_name=runner.app_name, user_id="host")
    print("=== GUEST INQUIRY ===")
    print(INQUIRY)
    print("\n=== AGENT RUN (tools + reply) ===")
    async for event in runner.run_async(
        user_id="host", session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=INQUIRY)])):
        if event.content and event.content.parts:
            for p in event.content.parts:
                if p.function_call:
                    print(f"[TOOL CALL] {p.function_call.name}({dict(p.function_call.args)})")
                elif p.function_response:
                    print(f"[TOOL RESULT] {p.function_response.name} -> {p.function_response.response}")
                elif p.text:
                    print("\n=== FINAL REPLY TO GUEST ===")
                    print(p.text)

asyncio.run(main())
