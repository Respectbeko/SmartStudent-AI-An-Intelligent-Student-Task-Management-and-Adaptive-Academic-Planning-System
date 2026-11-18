# LLM Comparison and Selection

## 1. Objective

The objective of this evaluation is to select a suitable Large Language Model (LLM) for the SmartStudent AI project.

The selected model should be capable of understanding natural-language student requests, extracting academic tasks, identifying deadlines, and producing structured outputs that can be processed by the Python backend.

Since the application is intended to run on relatively limited hardware, lightweight models that support local execution are preferred.

## 2. Candidate Models

Three models were initially considered:

| Model | Approximate Size | Main Considerations |
|---|---:|---|
| Qwen 2.5 3B | 3 billion parameters | Lightweight, suitable for structured text tasks |
| Llama 3.2 3B | 3 billion parameters | Lightweight alternative with good general language capabilities |
| Gemma 3 4B | 4 billion parameters | More demanding hardware requirements; also supports image input |

Gemma 3 4B was excluded from practical testing because of its comparatively higher hardware requirements.

## 3. Testing Environment

The initial evaluation was performed using:

- Operating System: Windows
- Programming Language: Python 3.12
- Local LLM Runtime: Ollama
- Python Integration: Ollama Python library
- Data Validation: Pydantic
- Selected Hardware Consideration: NVIDIA GTX 1650 with 4 GB VRAM and 8 GB system RAM

The models were downloaded and executed locally using Ollama.

## 4. Evaluation Criteria

The models were evaluated based on the following criteria:

1. **Task Extraction:** Can the model identify academic tasks from natural-language input?
2. **Deadline Extraction:** Can it correctly identify explicitly stated deadlines?
3. **Missing Information Handling:** Does it avoid inventing deadlines when none are provided?
4. **Structured Output:** Can it produce output suitable for validation and processing by the application?
5. **Hardware Suitability:** Can it run locally within the available hardware constraints?

## 5. Practical Test Results

### Test 1: Multiple Task Extraction

Input:

"I have a database assignment due on November 10, 2026, and a networking exam on November 15, 2026. Extract these tasks and their deadlines."

Results:

- Qwen 2.5 3B: Successfully extracted both tasks and their deadlines through the Python implementation.
- Llama 3.2 3B: Successfully identified both tasks and their deadlines through an interactive Ollama test.

### Test 2: Missing Deadline Handling

Input:

"I need to prepare for my database exam. Extract the task and deadline. If no deadline is mentioned, do not invent one."

Expected result:

- Task: Database Exam Preparation
- Deadline: null

Results:

- Qwen 2.5 3B: Initially generated an incorrect deadline. After strengthening the system prompt with explicit deadline rules, it successfully returned a task without an invented deadline.
- Llama 3.2 3B: Avoided inventing a deadline but failed to recognize that preparing for the database exam was itself a task.

### 5.1 Summary of Initial Results

| Evaluation | Qwen 2.5 3B | Llama 3.2 3B |
|---|---|---|
| Multiple task extraction | Passed | Passed |
| Explicit deadline extraction | Passed | Passed |
| Recognizing tasks without deadlines | Passed after prompt improvement | Failed |
| Avoiding invented deadlines | Passed after prompt improvement | Avoided inventing, but missed the task |

Note: The tests were not yet performed under completely identical conditions. Qwen was tested through the Python structured-output implementation, while Llama was initially tested interactively through Ollama. A controlled benchmark using identical prompts and output formats is recommended for further evaluation.

## 6. Selected Model

**Provisional Selection: Qwen 2.5 3B**

Qwen 2.5 3B was selected provisionally because it performed better in the initial task-extraction tests, particularly when handling tasks without explicitly stated deadlines.

Another important advantage is its successful integration with the project's Python environment using Ollama and Pydantic.

Llama 3.2 3B will remain an alternative model in case further testing reveals issues with Qwen.

Gemma 3 4B was not selected for practical testing because of its comparatively higher hardware requirements.

## 7. Limitations and Future Improvements

The current evaluation is preliminary and does not establish that Qwen is universally better than the alternatives.

Further evaluation should include:

- Testing all candidate models with identical prompts and structured-output requirements.
- Measuring response time and resource consumption.
- Testing multiple tasks, ambiguous dates, and missing information.
- Testing multilingual student input.
- Evaluating document-based task extraction from PDF, DOCX, and XLSX files.

The selected model may be changed if future testing identifies a more suitable alternative.

## 8. Conclusion

Qwen 2.5 3B is the provisional LLM selection for SmartStudent AI.

It will serve as the initial model for developing the AI service and task extraction functionality. Its suitability will continue to be evaluated as the system's requirements and capabilities expand.