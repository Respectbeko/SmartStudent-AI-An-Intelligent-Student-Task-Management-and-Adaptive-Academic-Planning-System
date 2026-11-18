
# SmartStudent AI — LLM Proof of Concept

## 1. Overview

The purpose of this proof of concept is to verify that a locally running Large Language Model (LLM) can understand student messages and extract academic tasks in a structured format.

The implementation uses Ollama to run the Qwen 2.5 3B model locally and Python to communicate with it.

## 2. Technology Stack

- **Programming Language:** Python 3.12
- **LLM Runtime:** Ollama
- **LLM Model:** Qwen 2.5 3B
- **Data Validation:** Pydantic
- **Environment Configuration:** python-dotenv
- **Testing Framework:** pytest

## 3. Implementation

The proof of concept consists of three main components:

### 3.1 Model Configuration

The model connection settings are stored in an environment file (`.env`).

- `OLLAMA_BASE_URL`: Defines the local Ollama server address.
- `OLLAMA_MODEL`: Specifies the model used for task extraction.

This allows the model and connection settings to be changed without modifying the main application code.

### 3.2 Task Schema

Pydantic models define the expected structure of extracted academic tasks.

Each task contains:

- **Title:** A concise description of the academic task.
- **Deadline:** The task deadline, if explicitly provided. Otherwise, it is null.
- **Category:** One of Assignment, Exam, Project, Quiz, Presentation, or Other.

The schema validates the model's output and prevents unsupported task categories.

### 3.3 Task Extraction Agent

The task extraction agent sends student messages to the local LLM.

A system prompt instructs the model to:

- Identify explicitly mentioned academic tasks.
- Extract task titles and categories.
- Identify deadlines only when dates are explicitly provided.
- Avoid inventing tasks or deadlines.
- Return an empty task list when no academic tasks are mentioned.

The model's structured response is validated using the Pydantic schema.

## 4. Testing and Results

The implementation was tested using pytest.

The tests cover:

- Extraction of multiple academic tasks.
- Extraction of tasks without specified deadlines.
- Recognition of different academic task categories.
- Handling of non-academic messages.
- Validation of task schemas.
- Rejection of invalid task categories.

**Latest test result:** 8 tests passed.

## 5. Conclusion

The proof of concept demonstrates that a locally hosted LLM can extract academic tasks from natural-language student messages and return structured, validated data.

Qwen 2.5 3B was selected provisionally following the initial model comparison.

This implementation provides the foundation for future development, including multi-agent orchestration, document processing, RAG, and MCP integration.
