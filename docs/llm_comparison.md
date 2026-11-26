# LLM Comparison and Selection

## 1. Objective

The objective of this evaluation is to select a suitable Large Language Model (LLM) for the SmartStudent AI project.

The selected model must understand natural-language student requests, extract academic tasks and deadlines, handle follow-up conversation context, and produce structured JSON outputs validated by Pydantic in the Python AI service (`ai-service/`).

Because the system runs locally on modest student/developer hardware without relying on hosted LLM APIs, lightweight models (~3B parameters) that fit comfortably within 4 GB VRAM and 8 GB system RAM are required.

## 2. Candidate Models

Three models were initially considered:

| Model | Ollama Tag | Approximate Size | Main Considerations |
|---|---|---:|---|
| Qwen 2.5 3B | `qwen2.5:3b` | ~1.9 GB | Lightweight, strong structured JSON/schema adherence |
| Llama 3.2 3B | `llama3.2:3b` | ~2.0 GB | Lightweight alternative with strong general dialogue capability |
| Gemma 3 4B | `gemma3:4b` | >3 GB | Higher VRAM/RAM footprint; excluded to preserve headroom |

Gemma 3 4B was excluded from practical testing because of its higher memory footprint on 4 GB VRAM hardware.

## 3. Testing Environment

The evaluation and subsequent Sprint 2 validation were performed using:

- **Operating System:** Windows (PowerShell)
- **Programming Language:** Python 3.12.10
- **Local LLM Runtime:** Ollama (`OLLAMA_BASE_URL=http://127.0.0.1:11434`)
- **Python Integration:** `ollama` Python client with explicit timeout (`OLLAMA_TIMEOUT_SECONDS=60`)
- **Schema & Output Validation:** Pydantic (`TaskExtraction` in Sprint 1; `TaskProposal` / `ProposalResponse` in Sprint 2)
- **Target Hardware:** NVIDIA GTX 1650 (4 GB VRAM) and 8 GB system RAM (with ~16 GB RAM / 6 GB VRAM expected for the final demo machine)

## 4. Evaluation Criteria

The models were evaluated based on the following criteria:

1. **Task Extraction:** Can the model identify academic tasks from natural-language input?
2. **Deadline Extraction:** Can it correctly identify explicitly stated deadlines and resolve relative dates from timezone/UTC context?
3. **Missing Information Handling:** Does it avoid inventing deadlines when none are provided?
4. **Structured Output:** Can it consistently emit JSON matching Pydantic schemas via Ollama's structured `format` parameter?
5. **Hardware Suitability:** Can it run locally within 4 GB VRAM / 8 GB RAM constraints?

## 5. Practical Test Results

### Test 1: Multiple Task Extraction

Input:

"I have a database assignment due on November 10, 2026, and a networking exam on November 15, 2026. Extract these tasks and their deadlines."

Results:

- **Qwen 2.5 3B (`qwen2.5:3b`):** Successfully extracted both tasks and their deadlines through the Python structured-output implementation.
- **Llama 3.2 3B (`llama3.2:3b`):** Successfully identified both tasks and their deadlines through an interactive Ollama test.

### Test 2: Missing Deadline Handling

Input:

"I need to prepare for my database exam. Extract the task and deadline. If no deadline is mentioned, do not invent one."

Expected result:

- **Task:** Database Exam Preparation
- **Deadline:** `null`

Results:

- **Qwen 2.5 3B (`qwen2.5:3b`):** Initially generated an incorrect deadline. After strengthening the system prompt with explicit deadline rules, it reliably returned a task without an invented deadline.
- **Llama 3.2 3B (`llama3.2:3b`):** Avoided inventing a deadline but failed to recognize that preparing for the database exam was itself a task.

### 5.1 Summary of Initial Results

| Evaluation | Qwen 2.5 3B (`qwen2.5:3b`) | Llama 3.2 3B (`llama3.2:3b`) |
|---|---|---|
| Multiple task extraction | Passed | Passed |
| Explicit deadline extraction | Passed | Passed |
| Recognizing tasks without deadlines | Passed after prompt improvement | Failed |
| Avoiding invented deadlines | Passed after prompt improvement | Avoided inventing, but missed the task |

Note: Initial Sprint 1 tests were not performed under identical harnesses (Qwen was tested through the Python structured-output implementation, while Llama was initially tested interactively).

## 6. Selected Model & Sprint 2 Confirmation

**Active Default Selection: Qwen 2.5 3B (`OLLAMA_MODEL=qwen2.5:3b`)**

- **Sprint 1 Provisional Choice:** `qwen2.5:3b` was selected provisionally for superior handling of tasks without deadlines and reliable structured JSON generation with Ollama and Pydantic.
- **Sprint 2 Confirmation:** `qwen2.5:3b` is now configured as the default model in `app/config.py` and `.env.example`, and has been validated across the Sprint 2 `TaskProposal` / `ProposalResponse` extraction pipeline (including timezone-aware relative deadline resolution, priority defaults, bounded conversation history follow-ups, and 15 live Ollama extraction tests in `tests/test_task_extraction.py`, marked `ollama`).
- **Fallback Option:** `llama3.2:3b` remains installed locally and configurable via the `OLLAMA_MODEL` environment variable if needed.

## 7. Limitations and Future Improvements

- **Hardware Headroom in Sprints 3–5:** When adding Study Planning (Sprint 3) and RAG document intelligence with local embeddings such as `nomic-embed-text` (Sprint 4), memory usage must be monitored so `qwen2.5:3b` and the embedding model do not exceed 8 GB system RAM / 4 GB VRAM.
- **Future Evaluation Needs:**
  - Benchmark latency and memory usage under multi-turn conversation history and multi-task prompts.
  - Evaluate study-plan generation quality (Sprint 3) and document-grounded citation QA (Sprint 4) on `qwen2.5:3b`.
  - Test multilingual student input if required.

## 8. Conclusion

`qwen2.5:3b` is confirmed as the active local LLM for `ai-service` in Sprint 2. It satisfies the project's structured-output requirements for academic task proposals while staying within local hardware limits, while `OLLAMA_MODEL` remains environment-configurable for future sprints.