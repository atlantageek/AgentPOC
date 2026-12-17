import ollama

import json

model_name="hf.co/Indexnusrefather/gemma-3-4b-it-roleplay-tuned-v2:Q4_K_M"

class MemoryManager:
    def __init__(self, db):
        self.db = db

    def extract_and_store_memories(self, session_id):
        extraction_instructions=[{"role": "system", "content": """
Extract memories.

Only include relevant memories from the session:
- User preferences
- Important events
- Key decisions made
- Any other relevant context

Assistant messages are included for context. Do not treat assistant-generated
statements as facts about the user unless the user confirms them.

High value words or phrases:
- favorite
- important
- decision
- goal
- like
- please

Ignore:
- Greetings
- Off-topic discussions
- Redundant information

Respond only with JSON.
It should be an array of objects.
The object will have three attributes: category, importance, and content
Categories will be 'work' and 'personal'
Importance will be a number between 1-10 with 10 being the most imporant
content will be the memory that will be stored

Conversation:

        """}]
        messages=self.db.get_messages(session_id)
        for msg in messages:
            if msg["role"] in ["user", "assistant"]:
                extraction_instructions.append(msg)
        
        print("Extraction instructions:\n\n\n")
        print(extraction_instructions)
        print(":\n\n\n")

        last_error = None
        for attempt in range(3):
            messages = extraction_instructions
            if last_error is not None:
                messages = extraction_instructions + [{
                    "role": "system",
                    "content": (
                        "The previous response could not be parsed as JSON. "
                        f"Parser error: {last_error}. Return a valid JSON array only."
                    ),
                }]

            response = ollama.chat(model_name, messages)
            content = response.get("message", {}).get("content")
            if content is None:
                memories = []
                break

            try:
                memories = json.loads(content)
                break
            except json.JSONDecodeError as error:
                print(f"JSON parsing failed on attempt {attempt + 1}/3: {error}")
                if attempt == 2:
                    raise
                last_error = str(error)

        # Loop through the response to extract memories and  write them to memories table in the database if needed
        for memory in memories:
            self.db.save_memory(
                memory["category"],
                memory["importance"],
                memory["content"],
            )
        return memories