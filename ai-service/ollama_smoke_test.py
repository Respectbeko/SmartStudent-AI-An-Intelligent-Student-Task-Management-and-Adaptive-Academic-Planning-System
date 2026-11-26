
from ollama import Client

from app.config import (
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OLLAMA_TIMEOUT_SECONDS,
)

# Connect to Ollama
client = Client(
    host=OLLAMA_BASE_URL,
    timeout=OLLAMA_TIMEOUT_SECONDS,
)

# Send a test prompt
response = client.chat(
    model=OLLAMA_MODEL,
    messages=[
        {
            "role": "user",
            "content": "Explain what an AI academic task management system does in three sentences."
        }
    ]
)

# Display the response
print("\nOllama Response:\n")
print(response.message.content)
