
class PromptBuilder:
    def __init__(self, db,  now, elapsed_text, memory_text, conversation_history):
        with open("persona2.md", "r", encoding="utf-8") as file:
            content = file.read()
        relationships = db.get_relationship()
        self.persona = content
        self.trust = relationships.get("trust")
        self.friendship = relationships.get("friendship")
        self.affection = relationships.get("affection")
        self.now = now
        self.elapsed_text = elapsed_text
        self.memory_text = memory_text
        self.conversation_history = conversation_history

    def build_prompt(self):
        # Implement the logic to build the prompt here
        final_prompt = f"""
    # CHARACTER
    {self.persona}

    # RELATIONSHIP

    Trust: {self.trust}
    Friendship: {self.friendship}
    Affection: {self.affection}

    # TIME

    Current time:
    {self.now}

    Last seen:
    {self.elapsed_text}

    # MEMORIES

    {self.memory_text}

    # RECENT CONVERSATION

    {self.conversation_history}
    """
        return final_prompt
