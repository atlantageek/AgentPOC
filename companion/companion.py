
from datetime import datetime

import math
import time
from datetime import datetime
from db import Database
from memory import MemoryManager
#from personality import PERSONA
import ollama
import prompt_builder


model_name="hf.co/Indexnusrefather/gemma-3-4b-it-roleplay-tuned-v2:Q4_K_M"
print("Starting chat with model:", model_name)
ollama.chat(model_name,[])
db = Database("fantasy2.db")
#Start a session
session_id= math.floor(time.time())
db.start_session(session_id)
#memory_manager = MemoryManager(db)
#     #Load character state
#     #Retrieve relevant memories
#     #Build the prompt

recent_messages = db.get_recent_messages(limit=20)
conversation_history = "\n".join(
    f"{message['role'].capitalize()}: {message['content']}"
    for message in recent_messages
)
pb = prompt_builder.PromptBuilder(
    db,
    datetime.now(),
    db.get_elapsed_time(),
    "",
    conversation_history,
)
current_prompt = pb.build_prompt()
messages = [{"role": "system", "content": current_prompt}]
print(current_prompt)
while True: #At each iteration the last message should be a system message.

    last_message = messages[-1]
    if last_message["role"] != "system" and last_message["role"] != "assistant":
        raise ValueError("Last message must be a system or assistant message.")
    user_input = input("You (commands: /prompt, /forget, exit, quit): ")

    if (user_input.lower() in ["exit", "quit"]):
        break
    if user_input.strip().lower() == "/prompt":
        print("Current prompt:")
        print(messages[0]["content"])
        continue
    if user_input.strip().lower() == "/forget":
        db.forget()
        current_prompt = prompt_builder.PromptBuilder(
            db,
            datetime.now(),
            db.get_elapsed_time(),
            "",
            "",
        ).build_prompt()
        messages = [{"role": "system", "content": current_prompt}]
        print("Conversations, memories, and journals cleared.")
        continue
    db.save_message(session_id, "user", user_input)

    messages.append({"role": "user", "content": user_input})

    print("Thinking...")
    #Send it to Ollama
    response = ollama.chat(model_name, messages)
    content=response["message"]["content"]
    role=response["message"]["role"]
    messages.append({"role": role, "content": response["message"]["content"]})
    print(f"\033[32m{role.capitalize()}: {content}\033[0m")
    db.save_message(session_id, role, content)
    #memory_manager.extract_memories(session_id)


#     #Trigger memory extraction
#     #Close the session
db.end_session(session_id)
if db.get_messages(session_id):
    memory_manager = MemoryManager(db)
    memories = memory_manager.extract_and_store_memories(session_id)

# End of chat loop
# Session ended
#Save messages and close the session