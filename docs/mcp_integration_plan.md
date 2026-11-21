# SmartStudent AI — MCP Integration Plan

## 1. Purpose and Architecture

SmartStudent AI uses the Model Context Protocol (MCP) to let its Python AI service access backend functionality.

- **AI service (MCP client):** connects to the MCP server, discovers tools, prepares and validates inputs, invokes tools when the orchestrator or an agent needs them, processes responses, and handles communication errors.
- **Backend (MCP server):** exposes backend operations as MCP tools, authenticates and authorizes requests, validates data, accesses the database, and returns structured results and errors.

The backend language and framework have not yet been selected. These contracts are therefore technology-independent.

## 2. Proposed MCP Toolset

| Tool | Purpose |
|---|---|
| `create_task` | Create an academic task |
| `get_student_tasks` | Retrieve academic tasks |
| `update_task` | Update a task or its completion state |
| `delete_task` | Permanently delete a task |
| `get_student_availability` | Retrieve resolved availability |
| `update_student_availability` | Change recurring availability or date-specific exceptions |
| `get_student_schedule` | Retrieve calendar events and commitments |
| `save_study_plan` | Save a student-approved study plan |
| `get_student_study_plans` | Retrieve saved study plans |
| `update_study_plan` | Modify a saved study plan |

These are proposed contracts for agreement between the AI-service and backend developers before implementation.

## 3. Shared Rules

### 3.1 Identity and security

- Every tool operates on the authenticated student’s account.
- Student identity must come from trusted backend authentication context, not an AI-supplied `student_id`.
- The backend must verify ownership for every task, plan, session, and other student record accessed or changed.
- The backend must independently validate all tool inputs. AI-side validation does not replace backend validation.

### 3.2 Dates, times, and timezones

- Dates use `YYYY-MM-DD`.
- Times use 24-hour `HH:MM`.
- The student’s saved timezone must be used when interpreting local dates and times, including relative expressions such as “next Wednesday”.
- Date ranges must be validated; an end date must not precede a start date.

### 3.3 Responses and errors

- Successful operations return `success: true` and the requested data or a confirmation message.
- Failed operations return `success: false` with a meaningful error. Duplicate detection and schedule conflicts should include enough information for the AI to explain the issue.
- The AI must never tell the student that an operation succeeded until the backend confirms success.
- Empty retrieval results should return an empty list, not be treated as an error.

### 3.4 Student authorization and ambiguity

- A statement that merely mentions an academic task does not authorize creating it. The AI must ask for confirmation unless the student explicitly asks to add or record it.
- If a student explicitly requests an operation but required information or the target record is ambiguous, the AI must ask a clarifying question rather than guessing.
- The AI must not invent task deadlines, availability, calendar events, or study sessions.
- Destructive or persistent changes must follow the specific authorization and approval rules in the relevant tool sections.

## 4. Tool Specifications

### 4.1 `create_task`

**Purpose:** Create an academic task for the authenticated student.

**When to call:** Only after the student explicitly asks to add/record the task, or confirms the AI’s proposal. Merely mentioning an assignment, exam, or project is not authorization.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `title` | string | Yes | Non-empty task title |
| `category` | string | Yes | `Assignment`, `Exam`, `Project`, `Quiz`, `Presentation`, or `Other` |
| `deadline` | string or null | No | `YYYY-MM-DD`; null if no deadline is known |
| `description` | string or null | No | Additional details; planned enhancement |
| `allow_duplicate` | boolean | No | Set true only after the student confirms an intentional duplicate |

**Example:**
```json
{
  "title": "Database Assignment",
  "category": "Assignment",
  "deadline": "2026-11-20",
  "description": "Complete chapters 3 and 4 exercises.",
  "allow_duplicate": false
}
```

**Successful response:**
```json
{
  "success": true,
  "message": "Task created successfully.",
  "task": {
    "id": "task_123",
    "title": "Database Assignment",
    "category": "Assignment",
    "deadline": "2026-11-20",
    "description": "Complete chapters 3 and 4 exercises."
  }
}
```

**Rules:**
- Validate title, category, date, and permissions. Null deadlines are allowed; deadlines must never be guessed.
- Detect similar existing tasks. If a possible duplicate is found, return `success: false`, `duplicate: true`, and a warning. The AI asks the student whether to proceed.
- `allow_duplicate` is not authorization by itself. The AI may set it to true only after explicit student confirmation.
- Do not report success if persistence fails.

**Current implementation note:** The current `AcademicTask` schema and Task Extraction Agent support `title`, `category`, and `deadline`. `description` is a planned enhancement and must only be sent when actually available and reliably known.

### 4.2 `get_student_tasks`

**Purpose:** Retrieve the authenticated student’s tasks for workload review, progress tracking, and study planning.

**Task statuses:**

| Status | Meaning |
|---|---|
| `Pending` | Not completed and deadline has not passed |
| `Completed` | Marked as completed by the student |
| `Overdue` | Deadline has passed and the task is not completed |

The backend calculates `Overdue` from the deadline and completion state. A task without a deadline does not become overdue. Completed and overdue tasks remain stored and retrievable.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `category` | string or null | No | Optional category filter |
| `status` | string or null | No | `Pending`, `Completed`, or `Overdue` |
| `start_date` | string or null | No | Earliest deadline to include |
| `end_date` | string or null | No | Latest deadline to include |

If no filters are supplied, return all the student’s tasks, including every status.

**Example:**
```json
{
  "category": null,
  "status": null,
  "start_date": null,
  "end_date": null
}
```

**Successful response:**
```json
{
  "success": true,
  "tasks": [
    {
      "id": "task_123",
      "title": "Database Assignment",
      "category": "Assignment",
      "deadline": "2026-11-20",
      "status": "Pending"
    },
    {
      "id": "task_124",
      "title": "Networking Exam",
      "category": "Exam",
      "deadline": "2026-11-15",
      "status": "Overdue"
    },
    {
      "id": "task_125",
      "title": "Software Engineering Quiz",
      "category": "Quiz",
      "deadline": "2026-11-10",
      "status": "Completed"
    }
  ]
}
```

**Rules:** Validate filters and date ranges; return an empty `tasks` array if nothing matches. The backend must only return the authenticated student’s tasks. Task IDs are used by update and delete operations.

### 4.3 `update_task`

**Purpose:** Update task details or mark a task completed / undo completion.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `task_id` | string | Yes | Unique task identifier |
| `title` | string | No | New title, when supplied |
| `category` | string | No | New supported category, when supplied |
| `deadline` | string or null | No | New deadline; explicit null removes it |
| `status` | string | No | `Completed` or `Pending` |
| `description` | string or null | No | Planned enhancement |

Only supplied fields are changed. Omitted fields retain their existing values. Explicit null has meaning where allowed, such as removing a deadline.

**Examples:**
```json
{
  "task_id": "task_123",
  "deadline": "2026-11-25"
}
```

```json
{
  "task_id": "task_123",
  "status": "Completed"
}
```

```json
{
  "task_id": "task_123",
  "status": "Pending"
}
```

**Completion rules:**
- If the student clearly says a task is finished, the AI may mark it `Completed` without asking for another confirmation.
- The AI must identify the intended task confidently. If multiple tasks match, ask which one; never guess or update several tasks based on an ambiguous statement.
- The student can undo completion. When status is changed back to `Pending`, the backend recalculates the effective status: it becomes `Overdue` if its deadline has passed, otherwise `Pending`.
- `Overdue` is backend-derived and must not be set directly by the AI. The AI may request `Completed` or `Pending`; the backend calculates whether an unfinished task is overdue.

**Rules:** Verify that the task exists and belongs to the student. Validate changed fields, preserve omitted fields, and return the updated task. Updating a task must not delete it; task history remains available when completion is undone.

### 4.4 `delete_task`

**Purpose:** Permanently delete a task when the student explicitly requests deletion.

**Input:**
```json
{
  "task_id": "task_123"
}
```

**Successful response:**
```json
{
  "success": true,
  "message": "Task deleted successfully.",
  "deleted_task_id": "task_123"
}
```

**Rules:**
- The AI must identify the exact task and have an explicit deletion request. Saying a task is no longer needed is not, by itself, authorization.
- If more than one task could match, ask the student to clarify.
- The backend verifies ownership and permanently deletes only the specified task.
- Deletion is permanent: no soft deletion, recovery period, or restore operation is required.
- Completed and overdue tasks may also be deleted when explicitly requested.

### 4.5 `get_student_availability`

**Purpose:** Retrieve the student’s resolved available and unavailable periods for a requested date range. The Study Planning Agent uses these periods when building a study plan.

The system supports:

- **Recurring weekly availability:** usual periods for each weekday, repeated until changed.
- **Date-specific exceptions:** temporary availability changes for a particular date or period. These override recurring availability for the affected period.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `start_date` | string or null | No | First date requested |
| `end_date` | string or null | No | Last date requested |

**Example:**
```json
{
  "start_date": "2026-11-17",
  "end_date": "2026-11-23"
}
```

**Successful response:**
```json
{
  "success": true,
  "availability": [
    {
      "date": "2026-11-18",
      "start_time": "16:00",
      "end_time": "20:00",
      "type": "Available",
      "source": "Recurring"
    },
    {
      "date": "2026-11-19",
      "start_time": "09:00",
      "end_time": "12:00",
      "type": "Unavailable",
      "source": "Date-Specific Exception"
    }
  ]
}
```

The response represents resolved availability after applying date-specific exceptions to recurring availability for the requested dates.

**Rules:** The backend stores both recurring availability and exceptions, resolves them for the requested range, handles overlaps consistently, and returns an empty `availability` array if none is configured. Use the student’s saved timezone.

### 4.6 `update_student_availability`

**Purpose:** Update recurring weekly availability or date-specific exceptions from an explicit student request.

**Supported changes:**
- Add, change, or remove available periods for a weekday.
- Add, change, or remove a date-specific exception.
- Mark a date or period as available or unavailable.
- Remove an exception to return to the recurring schedule.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `operation` | string | Yes | `add`, `update`, or `remove` |
| `schedule_type` | string | Yes | `Recurring` or `Date-Specific` |
| `day_of_week` | string or null | Conditional | Required for recurring changes |
| `date` | string or null | Conditional | Required for date-specific changes |
| `start_time` | string or null | No | Start of the affected period |
| `end_time` | string or null | No | End of the affected period |
| `availability_type` | string or null | Conditional | `Available` or `Unavailable` |

**Example — add a recurring period:**
```json
{
  "operation": "add",
  "schedule_type": "Recurring",
  "day_of_week": "Monday",
  "date": null,
  "start_time": "17:00",
  "end_time": "21:00",
  "availability_type": "Available"
}
```

**Example — mark a whole date unavailable:**
```json
{
  "operation": "add",
  "schedule_type": "Date-Specific",
  "day_of_week": null,
  "date": "2026-11-25",
  "start_time": null,
  "end_time": null,
  "availability_type": "Unavailable"
}
```

**Successful response:**
```json
{
  "success": true,
  "message": "Student availability updated successfully."
}
```

**Rules:**
- Only make changes when the student’s intent is explicit.
- Clarify whether the request is recurring or date-specific, and ask when its date, weekday, or time range is ambiguous.
- Resolve relative dates using the student’s local date and timezone; do not invent periods.
- The backend validates dates, weekdays, time ranges, and overlaps.
- Date-specific exceptions take priority over recurring availability.
- An availability change does not automatically modify saved study plans. The AI may offer to review affected plans separately.

**Implementation detail to agree before coding:** Define the exact conditional requirements for `add`, `update`, and `remove`, including how the backend identifies the existing period to update or remove. The table above is the proposed shared input shape; the backend and AI developers must finalize these operation details together.

### 4.7 `get_student_schedule`

**Purpose:** Retrieve existing calendar events and commitments so the Study Planning Agent can avoid scheduling over them.

Events may include:
- University classes and lectures
- Exams and other academic events
- Personal appointments
- Work commitments
- Existing study sessions
- Other calendar events

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `start_date` | string or null | No | First date requested |
| `end_date` | string or null | No | Last date requested |
| `event_type` | string or null | No | Optional event-type filter |

If `event_type` is null, return all event types.

**Example:**
```json
{
  "start_date": "2026-11-17",
  "end_date": "2026-11-23",
  "event_type": null
}
```

**Successful response:**
```json
{
  "success": true,
  "events": [
    {
      "id": "event_101",
      "title": "Database Lecture",
      "event_type": "Class",
      "date": "2026-11-18",
      "start_time": "10:00",
      "end_time": "12:00"
    },
    {
      "id": "event_102",
      "title": "Doctor Appointment",
      "event_type": "Personal",
      "date": "2026-11-18",
      "start_time": "14:00",
      "end_time": "15:00"
    },
    {
      "id": "event_103",
      "title": "Mathematics Study Session",
      "event_type": "Study",
      "date": "2026-11-18",
      "start_time": "17:00",
      "end_time": "18:00"
    }
  ]
}
```

**Rules:** Validate filters and date ranges; return an empty `events` array if there are no matches. The backend enforces student ownership and uses the student’s timezone. Existing study sessions must be included to prevent duplicate scheduling. This tool retrieves events; study-session creation and modification are handled by the study-plan tools.

### 4.8 `save_study_plan`

**Purpose:** Save a generated study plan after the student has reviewed and approved it.

**Workflow:**
1. Retrieve tasks, availability, and existing calendar events.
2. Generate a proposed plan.
3. Present it to the student.
4. Obtain the student’s approval.
5. Call this tool to save the approved plan.
6. Report success only after backend confirmation.

Generating or displaying a plan does not authorize saving it.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `plan_title` | string | Yes | Plan name |
| `start_date` | string | Yes | Plan start |
| `end_date` | string | Yes | Plan end |
| `sessions` | array | Yes | Proposed study sessions |

Each session contains:

| Field | Type | Required | Notes |
|---|---|---:|---|
| `task_id` | string or null | No | Related task, if applicable |
| `title` | string | Yes | Session title |
| `date` | string | Yes | Session date |
| `start_time` | string | Yes | Start time |
| `end_time` | string | Yes | End time |
| `description` | string or null | No | What to study |

**Example:**
```json
{
  "plan_title": "Database Exam Preparation",
  "start_date": "2026-11-18",
  "end_date": "2026-11-22",
  "sessions": [
    {
      "task_id": "task_124",
      "title": "Review Database Normalization",
      "date": "2026-11-18",
      "start_time": "17:00",
      "end_time": "18:30",
      "description": "Review normalization concepts and solve practice questions."
    }
  ]
}
```

**Successful response:**
```json
{
  "success": true,
  "message": "Study plan saved successfully.",
  "plan": {
    "id": "plan_101",
    "title": "Database Exam Preparation",
    "start_date": "2026-11-18",
    "end_date": "2026-11-22",
    "sessions_saved": 1
  }
}
```

**Rules:**
- Students may maintain multiple plans. Saving a new plan must not overwrite an existing one.
- The backend validates plan and session fields, date ranges, time ranges, and ownership of referenced task IDs.
- Check every proposed session against calendar events and sessions in other saved plans.
- Do not silently save conflicts. Return conflict details so the AI can explain them and propose changes.
- Avoid duplicate plans when a request is retried.
- Each plan and each session must have a unique ID.

### 4.9 `get_student_study_plans`

**Purpose:** Retrieve saved plans and their sessions, allowing the AI to answer questions and identify the correct plan before modifying it.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `plan_id` | string or null | No | Retrieve one plan |
| `start_date` | string or null | No | Beginning of requested period |
| `end_date` | string or null | No | End of requested period |

If no filters are supplied, return all saved plans for the authenticated student.

**Examples:**
```json
{
  "plan_id": null,
  "start_date": null,
  "end_date": null
}
```

```json
{
  "plan_id": "plan_101",
  "start_date": null,
  "end_date": null
}
```

**Successful response:**
```json
{
  "success": true,
  "plans": [
    {
      "id": "plan_101",
      "title": "Database Exam Preparation",
      "start_date": "2026-11-18",
      "end_date": "2026-11-22",
      "sessions": [
        {
          "session_id": "session_201",
          "task_id": "task_124",
          "title": "Review Database Normalization",
          "date": "2026-11-18",
          "start_time": "17:00",
          "end_time": "18:30",
          "description": "Review normalization concepts and solve practice questions."
        }
      ]
    }
  ]
}
```

**Rules:** Validate plan IDs and date filters; return matching plans with their sessions, or an empty `plans` array. The backend must enforce student ownership. Retrieval must not modify plans. Plan and session IDs are used to identify records for updates.

### 4.10 `update_study_plan`

**Purpose:** Modify a saved plan while preserving sessions that the student did not ask to change.

**Input:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `plan_id` | string | Yes | Plan to update |
| `plan_title` | string or null | No | New title, when supplied |
| `start_date` | string or null | No | New start date, when supplied |
| `end_date` | string or null | No | New end date, when supplied |
| `sessions_to_add` | array or null | No | New sessions |
| `sessions_to_update` | array or null | No | Existing sessions to change; each includes `session_id` |
| `session_ids_to_remove` | array or null | No | Existing session IDs to remove |

**Update behavior:**
- Modify only the plan fields and sessions explicitly included in the request.
- Preserve all unaffected sessions.
- Add, update, or remove individual sessions without replacing the whole plan.
- Updating one plan must not affect other plans.
- Full regeneration is allowed only when the student explicitly requests it.

**Example — reschedule one session:**
```json
{
  "plan_id": "plan_101",
  "sessions_to_update": [
    {
      "session_id": "session_201",
      "date": "2026-11-20",
      "start_time": "18:00",
      "end_time": "19:30"
    }
  ]
}
```

**Successful response:**
```json
{
  "success": true,
  "message": "Study plan updated successfully.",
  "plan": {
    "id": "plan_101",
    "title": "Database Exam Preparation",
    "sessions_updated": 1,
    "sessions_added": 0,
    "sessions_removed": 0
  }
}
```

**Approval and conflict rules:**
- Identify the intended plan and sessions. Ask for clarification if more than one could match.
- Present the proposed changes and obtain student approval before applying them.
- The AI may prepare a change directly from a clear student request, without unnecessary clarification, but must still obtain approval for the proposed saved changes.
- The backend checks the resulting schedule against calendar events, other sessions in the same plan, and sessions in other saved plans.
- Do not silently accept conflicts or change unaffected sessions to resolve them. Return conflict details so the AI can propose alternatives for student approval.

**Validation:** Verify plan and session ownership; validate IDs, dates, times, and the updated plan range; preserve omitted fields; and return meaningful errors if the update fails.

**Implementation detail to agree before coding:** Define patch semantics clearly. An omitted field means “leave unchanged”; explicit null should mean “clear this field” only where clearing is supported. The backend and AI developers should agree on the exact session fields and null behavior.

## 5. Integration Responsibilities and Next Steps

### AI-service responsibilities

- Implement the Python MCP client.
- Connect to the MCP server and discover the available tools.
- Expose appropriate tool calls to the orchestrator and specialized agents.
- Interpret student intent, gather missing information, and enforce the AI-side authorization and approval flows described above.
- Validate and prepare tool arguments, process structured results, and handle connection or tool errors.
- Never treat a successful AI response as proof that a backend operation succeeded; rely on the MCP tool result.

### Backend responsibilities

- Implement and expose the ten MCP tools.
- Authenticate the student and scope every operation to that student.
- Validate inputs and enforce business rules independently of the AI service.
- Persist and retrieve tasks, availability, calendar events, study plans, and sessions.
- Return structured success, error, duplicate, and conflict information.

### Coordination before implementation

The AI-service and backend developers should agree on:
1. The final input and output schemas for all ten tools.
2. Authentication and secure communication between the AI service and MCP server.
3. Exact availability `operation` behavior and record identification.
4. Exact partial-update and null semantics for task and study-plan updates.
5. Error formats, duplicate warnings, and schedule-conflict responses.

The backend language and framework can be chosen independently, provided the server implements the agreed MCP contracts.