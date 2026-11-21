
import os
from dotenv import load_dotenv
from ollama import Client

# Load configuration
load_dotenv("ai-service/.env")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL")

# Connect to Ollama
client = Client(host=OLLAMA_BASE_URL)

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
