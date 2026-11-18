# SmartStudent AI — Agent Workflow Design

## 1. Overview

SmartStudent AI uses a multi-agent architecture to help students manage academic tasks, understand course materials, and organize their study schedules.

The AI system consists of a central orchestrator and three specialized agents. Each agent has a specific responsibility, allowing the system to handle different types of student requests efficiently.

The architecture is designed to support future integration with the backend through the Model Context Protocol (MCP) and document-based knowledge retrieval through Retrieval-Augmented Generation (RAG).

## 2. Overall Architecture

The proposed architecture contains the following main components:

- **AI Orchestrator:** Coordinates the workflow, analyzes student requests, selects the appropriate agents, and combines their results.
- **Task Extraction Agent:** Extracts structured academic tasks, categories, and explicitly mentioned deadlines from natural-language input.
- **Academic Assistant Agent:** Answers academic questions using information retrieved from uploaded academic documents through RAG.
- **Study Planning Agent:** Creates and adapts study schedules using academic tasks, deadlines, priorities, and student availability.
- **MCP Integration Layer:** Allows the AI system to communicate with backend services and perform operations such as retrieving and managing tasks and schedules.
- **RAG Pipeline:** Processes uploaded academic documents and retrieves relevant information for the Academic Assistant Agent.

The orchestrator acts as the central coordinator. Agents do not directly manage communication with one another; instead, they exchange information through the orchestrator's shared workflow state.

## 3. Agent Responsibilities

### 3.1 Task Extraction Agent

**Purpose:** Convert unstructured student messages into structured academic tasks.

**Responsibilities:**
- Identify academic tasks mentioned in student messages.
- Extract task titles and categories.
- Identify explicitly mentioned deadlines.
- Return structured data using the AcademicTask schema.
- Return an empty task list when no academic tasks are identified.

**Input:** Natural-language student message.

**Output:** Structured academic task information.

**Important rules:**
- Never invent or assume deadlines.
- Use `null` when a deadline is not explicitly provided.
- Only use the supported task categories: Assignment, Exam, Project, Quiz, Presentation, and Other.

**Backend interaction:** The agent extracts information but does not directly save tasks. Task creation and updates will be handled through backend tools exposed via MCP.

### 3.2 Academic Assistant Agent

**Purpose:** Answer students' academic questions using information from their uploaded academic materials.

**Responsibilities:**
- Understand academic questions.
- Retrieve relevant information from uploaded documents through the RAG pipeline.
- Summarize and explain retrieved information.
- Answer questions about course topics, exams, assignments, syllabi, and academic schedules.
- Indicate when the available documents do not contain sufficient information.

**Input:** Student's academic question and relevant retrieved document content.

**Output:** A natural-language answer grounded in the available academic materials.

**Important rules:**
- Prefer information retrieved from the student's documents.
- Do not invent academic requirements or claim that unsupported information appears in a document.
- Clearly indicate when relevant information cannot be found.

**Backend interaction:** The agent will use the RAG retrieval system to access processed academic documents.

### 3.3 Study Planning Agent

**Purpose:** Create and adapt study schedules based on the student's academic workload and availability.

**Responsibilities:**
- Analyze existing academic tasks and deadlines.
- Consider task priorities and estimated workload.
- Consider the student's available study time.
- Distribute study sessions across available days.
- Identify potential workload conflicts.
- Adapt existing plans when tasks or availability change.

**Input:** Academic tasks, deadlines, priorities, student availability, and scheduling preferences.

**Output:** A structured study plan containing scheduled study sessions.

**Important rules:**
- Do not invent task deadlines or student availability.
- Consider existing commitments before generating a schedule.
- Avoid unrealistic or overloaded schedules.
- Request missing essential information when necessary.

**Backend interaction:** The agent will retrieve existing tasks and schedules through MCP tools and may request that generated plans be saved through the backend.

## 4. AI Orchestrator

### 4.1 Purpose

The AI Orchestrator is the central component responsible for coordinating the specialized agents.

It receives student requests, identifies their intent, determines which agents are required, manages information exchange, and combines the results into a final response.

The orchestrator does not perform every task itself. Instead, it delegates specialized responsibilities to the appropriate agents.

### 4.2 Responsibilities

- Receive and analyze student messages.
- Identify the student's intent and required operations.
- Select the appropriate agent or combination of agents.
- Manage the execution order of agents.
- Maintain shared workflow state.
- Pass relevant information between agents.
- Handle missing information and agent errors.
- Combine agent results into a final response.

### 4.3 Conditional Routing

The orchestrator uses conditional routing to determine which agents should execute based on the student's request.

Examples:

| Student request | Selected agent(s) |
|---|---|
| "Add a database assignment due Friday." | Task Extraction Agent |
| "What topics are covered in my database exam?" | Academic Assistant Agent |
| "Create a study plan for next week." | Study Planning Agent |
| "I have an assignment due Friday. Organize my week." | Task Extraction → Study Planning |
| "What should I study for my exam? Create a schedule." | Academic Assistant → Study Planning |
| "Explain my exam topics and organize my study week." | Academic Assistant → Study Planning |

Multiple agents should only execute when the request requires their combined capabilities.

### 4.4 Agent Communication

Agents communicate through the orchestrator rather than calling one another directly.

The orchestrator passes relevant outputs from one agent to another.

For example:

1. The Task Extraction Agent identifies an assignment and its deadline.
2. The orchestrator receives the extracted task.
3. The orchestrator passes the task information to the Study Planning Agent.
4. The Study Planning Agent generates a schedule using the task information and other available data.
5. The orchestrator returns the final result to the student.

This approach keeps responsibilities separated and makes the architecture easier to maintain and extend.

### 4.5 Shared Workflow State

The orchestrator maintains a shared state containing information exchanged throughout the workflow.

An initial conceptual representation is:

```python
state = {
    "student_message": "",
    "identified_intents": [],
    "tasks": [],
    "academic_information": [],
    "study_plan": [],
    "response": "",
    "errors": []
}
```

Each agent reads the information it needs and updates the relevant parts of the state.

The actual state structure will be refined during implementation using LangGraph.

### 4.6 Proposed Implementation Framework

LangGraph is the proposed framework for implementing the orchestration workflow.

Its main concepts will include:

- **Nodes:** Individual agents or processing steps.
- **Edges:** Connections between workflow steps.
- **Conditional edges:** Routing decisions based on the student's request or current state.
- **Shared state:** Information maintained and exchanged throughout execution.

The architecture will initially use a central orchestrator with specialized agent nodes.

## 5. Example Agent Workflows

### 5.1 Task Creation Workflow

**Student request:**

"I have a database assignment due on November 20, 2026."

**Workflow:**

1. The student sends the message.
2. The orchestrator identifies a task creation request.
3. The Task Extraction Agent extracts the task information.
4. The orchestrator receives the structured task.
5. The orchestrator requests task creation through an MCP tool.
6. The backend validates and saves the task.
7. The orchestrator confirms the result to the student.

### 5.2 Academic Question Workflow

**Student request:**

"What topics will be covered in my database midterm?"

**Workflow:**

1. The student sends the question.
2. The orchestrator identifies an academic information request.
3. The Academic Assistant Agent receives the question.
4. The RAG pipeline retrieves relevant information from uploaded academic documents.
5. The agent generates an answer based on the retrieved information.
6. The orchestrator returns the answer to the student.

### 5.3 Study Planning Workflow

**Student request:**

"Create a study plan for my upcoming exams."

**Workflow:**

1. The student sends the request.
2. The orchestrator identifies a study planning request.
3. The orchestrator requests existing tasks and schedules through MCP.
4. The Study Planning Agent receives the relevant information.
5. The agent generates a study plan based on deadlines, priorities, and availability.
6. The orchestrator requests that the backend save the plan through MCP, when appropriate.
7. The orchestrator returns the generated plan to the student.

### 5.4 Combined Workflow

**Student request:**

"I have a database assignment due Friday. Explain the relevant topics and help me organize my week."

**Workflow:**

1. The orchestrator identifies task extraction, academic assistance, and study planning requirements.
2. The Task Extraction Agent identifies the assignment and deadline.
3. The Academic Assistant Agent retrieves relevant topics from uploaded course materials.
4. The orchestrator gathers existing tasks and availability through MCP.
5. The Study Planning Agent creates a schedule using the available task and academic information.
6. The orchestrator combines the results.
7. The student receives the extracted task information, relevant academic guidance, and study plan.

## 6. MCP Integration

The Model Context Protocol (MCP) will provide a standardized communication layer between the AI service and backend functionality.

The AI service will act as an MCP client, while the backend or a dedicated MCP server will expose the required tools.

### 6.1 Planned MCP Operations

The following operations are initially proposed:

| Operation | Purpose |
|---|---|
| Create task | Save a newly extracted academic task |
| Retrieve tasks | Get the student's existing tasks |
| Update task | Modify task information |
| Delete task | Remove a task |
| Retrieve schedule | Get the student's existing study schedule |
| Save study plan | Store a generated study plan |
| Update study plan | Modify an existing plan |

These are proposed capabilities, not implemented tools. Their exact names, parameters, and responsibilities will be agreed upon during backend integration.

### 6.2 Responsibilities

**AI Service:**
- Identify when backend information is needed.
- Request the appropriate MCP tools.
- Prepare and validate the information sent to the backend.
- Interpret tool results.
- Handle tool errors and missing information.

**Backend / MCP Server:**
- Expose the required operations as MCP tools.
- Validate incoming data.
- Apply business rules.
- Access and update persistent database records.
- Return operation results to the AI service.

The AI service will not directly access or modify the backend database.

## 7. Implementation Strategy

The system will be developed incrementally:

1. Design and document the multi-agent architecture.
2. Improve the existing Task Extraction Agent.
3. Implement the initial Academic Assistant and Study Planning Agents.
4. Implement the LangGraph orchestration workflow.
5. Develop and integrate the MCP client and backend tools.
6. Develop the RAG pipeline and connect it to the Academic Assistant Agent.
7. Test the complete multi-agent workflow.

The implementation will initially use mock data where backend or document-processing components are not yet available.

This allows AI development and backend development to progress independently before integration.

## 8. Conclusion

SmartStudent AI will use a centralized multi-agent architecture to handle academic task extraction, document-based academic assistance, and study planning.

The AI Orchestrator will coordinate specialized agents through conditional routing and shared workflow state. MCP will enable