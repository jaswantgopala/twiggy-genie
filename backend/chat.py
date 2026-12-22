"""Chat with Genie in the terminal. Usage: python chat.py [server address]"""
import json
import sys

import httpx2

SERVER = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}

with httpx2.Client(base_url=SERVER, timeout=90) as http:
    token = http.post("/api/eval/token", json=PROFILE).raise_for_status().json()["token"]
    http.headers["Authorization"] = f"Bearer {token}"
    print("Chat with Genie. You are a vegetarian in Bengaluru with a peanut allergy.")
    print("Press Enter on an empty line to stop.")
    while text := input("\nYou: ").strip():
        with http.stream("POST", "/api/chat", json={"message": text}) as reply:
            for line in reply.iter_lines():
                event = json.loads(line)
                if event["type"] == "tool":
                    print(f"   [{event['name']}: {'ok' if event['ok'] else 'refused'}]")
                elif "text" in event:
                    print(f"\nGenie: {event['text']}")
                elif event["type"] == "done":
                    print(f"   [{event['model_calls']} AI requests, {event['seconds']} seconds]")