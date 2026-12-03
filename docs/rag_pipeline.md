# SmartStudent AI — RAG Pipeline Architecture

> **Current Implementation Status (Sprint 4):** Document ingestion (`POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`), text/table/OCR extraction (`PDF`, `DOCX`, `XLSX`, `PNG`, `JPEG`), chunking, `nomic-embed-text` embeddings, ChromaDB storage with `student_id` + `document_id` tenant isolation, citation-backed Q&A (`POST /internal/v1/ask`), document-grounded chat (`POST /internal/v1/chat` with `citations`), and document task extraction (`POST /internal/v1/extract-tasks` with `document_id` and `evidence`) are implemented in `ai-service/app/rag/`. There is no vision model: scanned pages are not read, and images (PNG, JPEG) are read by OCR (Tesseract) only. Vision interpretation of diagrams and charts (sections 3.6 and 4.4) remains future work.

## 1. Purpose and Scope

### 1.1 Purpose

The Retrieval-Augmented Generation (RAG) system enables SmartStudent AI to understand and retrieve information from students' uploaded academic materials and use that information to provide accurate, context-aware answers.

The goal is to provide students with an academic assistant that can understand their course materials, answer questions grounded strictly in uploaded files, and clearly report when the documents do not contain enough evidence. Automatic external web search citations are out of scope until a web-citation shape is agreed upon in the API contract.

### 1.2 Supported Input Formats

The design supports:

- PDF documents.
- Microsoft Word documents (DOCX).
- Microsoft Excel spreadsheets (XLSX).
- Standalone image files.

The system must support both text-based and image-based academic content, including scanned documents, lecture slides, screenshots, diagrams, charts, graphs, and tables.

### 1.3 Scope

The RAG architecture covers:

- Processing uploaded academic files received through an authenticated backend-to-AI-service integration contract.
- Text, table, and image-content extraction.
- OCR for standalone images (visual understanding is future work).
- Document chunking and embeddings.
- Vector storage and semantic retrieval scoped to the student's uploaded documents.
- Source attribution with structured citations and deterministic `insufficient_evidence` handling.
- Vector cleanup upon document deletion (`DELETE /internal/v1/documents/{document_id}`).

## 2. System Architecture

### 2.1 Overview

The RAG system uses a modular architecture inside `ai-service/app/rag/`, coordinated by the central AI orchestrator.

Document upload, file storage (`file_path`), and document metadata (`documents` table: `content_type`, `status: processing | ready | failed`, `page_count`, `error_message`) are owned by the FastAPI backend (`backend/`). The AI service processes the files, manages chunk embeddings and retrieval, and returns grounded answers, citations, and processing outcomes to the backend.

### 2.2 Main Components

| Component | Owner | Responsibility |
|---|---|---|
| Document Upload & Metadata | Backend (`backend/`) | Receives uploads, stores original files server-side, owns `documents` metadata and status (`processing \| ready \| failed`) |
| Document Processors | AI Service (`app/rag/`) | Extract text, tables, and embedded images from PDF, DOCX, XLSX, and image formats |
| OCR Component | AI Service (`app/rag/`) | Extracts readable text from scanned documents and images |
| Vision Component (not built) | AI Service (`app/rag/`) | Future work: a separate vision-capable component that interprets diagrams, charts and graphs into text descriptions |
| Chunking Component | AI Service (`app/rag/`) | Divides extracted content into manageable sections while preserving structure |
| Embedding Component | AI Service (`app/rag/`) | Converts text chunks into numerical vectors via a configurable embedding model |
| Vector Store (ChromaDB) | AI Service (`app/rag/`) | Stores embeddings, document chunks, and ownership/location metadata |
| Document Retrieval | AI Service (`app/rag/`) | Searches uploaded academic materials filtered by `student_id` and restricted to the explicit `document_ids` list sent by the backend |
| AI Orchestrator & Agents | AI Service (`app/agents/`) | Coordinates retrieval and generates citation-backed answers (`POST /internal/v1/ask` and `POST /internal/v1/chat`) |

### 2.3 High-Level Processing Flow

1. A student uploads an academic document to the backend API.
2. The backend stores the file server-side, records metadata (`status="processing"`), and sends the file directly to the AI service via synchronous `multipart/form-data` upload (`POST /internal/v1/documents`).
3. The appropriate document processor extracts text, tables, and embedded images.
4. OCR (Tesseract) reads the text of standalone images. A PDF page without selectable text is not read (a PDF with no text at all is rejected with `422`).
5. Extracted content is converted into a common document representation.
6. Content is divided into chunks while preserving structural context and source references.
7. The embedding component generates vectors using the configured embedding model.
8. Chunks, embeddings, and metadata are stored in ChromaDB under `student_id` and `document_id`.
9. The AI service returns `200 {"page_count", "warnings"}` (or `422 {"error_message"}` if the file cannot be read) directly in the HTTP response—no async callback is used—and the backend updates the document's `ready` or `failed` status.
10. When a student asks an academic question via `POST /internal/v1/ask` (or includes `document_ids` in `POST /internal/v1/chat`), the AI service retrieves matching chunks filtered to that student and to the explicit `document_ids` list the backend sends.
11. If no chunk is within the relevance cut-off (section 6.1), `ask` returns `status: "insufficient_evidence"` with `citations: []` without invoking the LLM. Otherwise the model answers from the excerpts, and the answer counts only when its quote is really in them (section 6.2).
12. When a student deletes a document on the backend, the backend calls `DELETE /internal/v1/documents/{document_id}` so the AI service purges its indexed chunks from ChromaDB.

#### Secure File-Access & Service Boundary Rules
- **No shared local filesystem assumption:** The AI service must not assume direct access to the backend's local filesystem (`file_path`) or accept arbitrary filesystem paths in requests.
- **Authenticated, student-scoped access:** All requests between the backend and AI service must be authenticated (`X-Internal-API-Key`) and strictly restricted to the document belonging to the requesting `student_id` (`X-Student-ID`).

#### Internal Document & Q&A Endpoints (Sprint 4 Contract)
- **Ingestion (`POST /internal/v1/documents`):** Synchronous `multipart/form-data` upload with the form fields `file`, `document_id`, `filename` and `content_type`; the student comes from the `X-Student-ID` header, never from a form field. Returns `200 {"page_count", "warnings"}` on success or `422 {"error_message"}` on extraction failure (shown to the student as the document's error). The backend checks PDF page counts and image size itself; for DOCX the AI service answers `page_count` and rejects more than 100 pages with `422` (`page_count` is `null` when no reliable count is available, and for XLSX and images). No document versioning or replacement exists; a document is uploaded once and deleted.
- **Deletion (`DELETE /internal/v1/documents/{document_id}`):** Purges all ChromaDB chunks and embeddings associated with `document_id` for the authenticated `student_id`.
- **Academic Q&A (`POST /internal/v1/ask`):** Dedicated endpoint returning `{"status", "answer", "citations", "warnings"}` (`status`: `"answered"` or `"insufficient_evidence"`) for the request `{"student_id", "question", "document_ids", "timezone", "current_time_utc"}`. `document_ids` is always an explicit list of the student's `ready` documents (never `null`); an empty list means no documents. `POST /internal/v1/chat` keeps `document_ids` and `citations` as defined in the contract.

### 2.4 Modular Design

Each document format has its own processing component, but all processors produce a common output structure.

This allows individual processors, OCR/vision backends, embedding models, or vector stores to be replaced or upgraded without redesigning the entire RAG pipeline.

## 3. Document Processing and Content Extraction

### 3.1 General Processing Approach

SmartStudent AI uses separate document processors for each supported file format.

Each processor extracts available content and converts it into a common document representation that preserves document structure and location metadata rather than flattening everything into unattributed plain text.

**As built (Sprint 4, `app/rag/extractors.py`):** PDF selectable text per page; DOCX paragraphs, headings and tables in document order; XLSX cell values per sheet in row blocks; PNG/JPEG text through OCR. Embedded images and charts inside PDF, DOCX and XLSX files, and scanned PDF pages, are not read yet. The lists in 3.2–3.5 are the design target.

### 3.2 PDF Processing

The PDF processor must support:

- Extracting selectable text from PDF pages.
- Extracting tables where possible.
- Identifying and extracting embedded images.
- Processing scanned PDF pages through OCR.
- Sending relevant visual content to the vision component.
- Preserving page numbers and document structure.

### 3.3 DOCX Processing

The Word processor must support:

- Extracting paragraphs and headings.
- Extracting tables.
- Identifying and extracting embedded images.
- Processing relevant images through OCR and vision understanding.
- Preserving document sections and their order.

### 3.4 XLSX Processing

The Excel processor must support:

- Extracting worksheet names and cell values.
- Identifying tables and their structure.
- Preserving row and column relationships.
- Identifying and extracting embedded images and charts where possible.
- Interpreting relevant charts and visual content through the vision component.

### 3.5 Standalone Image Processing

The image processor must support common academic image formats.

It should:

- Extract printed and handwritten text using OCR where supported.
- Interpret diagrams, charts, graphs, and other visual content.
- Generate textual descriptions of relevant visual information.
- Preserve references to the original image.

### 3.6 OCR and Vision Understanding

OCR and vision understanding serve distinct roles in the pipeline:

- **OCR** extracts readable text from scanned pages, screenshots, and images.
- **Vision understanding** interprets non-textual or structural visual information—including network topology diagrams, mathematical graphs, flowcharts, scientific illustrations, charts, and lecture-slide diagrams—and generates textual descriptions so visual information participates in semantic retrieval.

#### Vision Component Selection & Hardware Constraints (not built; future work)

Sprint 4 shipped OCR only (Tesseract, standalone images up to 20 MP). The points below remain the plan for a vision component.
- **Why a separate component is required:** The active local LLM (`qwen2.5:3b`) is a **text-only** model and cannot process images directly. A dedicated, configurable vision-capable component (e.g., a lightweight local vision-language model via Ollama or a dedicated vision/OCR backend) must be selected and benchmarked in Sprint 4.
- **Hardware memory limits (8 GB RAM / 4 GB VRAM):** Running `qwen2.5:3b`, an embedding model (`nomic-embed-text`), OCR, and a vision model simultaneously on 8 GB system RAM and 4 GB VRAM would cause memory exhaustion or severe swapping. The pipeline must keep the vision model configurable (`VISION_MODEL`), avoid committing to a heavyweight model before testing on target hardware, and execute ingestion stages (vision/OCR $\rightarrow$ embeddings) sequentially rather than keeping all models resident in VRAM at once.

Original image files remain stored server-side on the backend and linked by reference rather than embedded directly in the vector store.

### 3.7 Common Document Representation

All document processors must produce a common structured representation containing:

- Document ID (`document_id`).
- Student ID (`student_id`) from trusted backend context.
- Document filename and format (`content_type`).
- Extracted text.
- Extracted tables.
- Image references and visual descriptions.
- Page numbers, worksheet names, or section references.
- Processing warnings and error details, when applicable.

## 4. Chunking Strategy

### 4.1 Purpose

Chunking divides extracted document content into smaller sections that can be independently embedded, stored, and retrieved, keeping context focused and within local LLM token limits.

### 4.2 Initial Chunking Configuration

| Setting | Initial Value |
|---|---|
| Chunk Size | 500 tokens |
| Chunk Overlap | 100 tokens |

These values are initial defaults and may be tuned during Sprint 4 retrieval quality evaluation.

### 4.3 Context Preservation

The chunking component should prioritize:

- Headings and subheadings.
- Paragraph boundaries.
- Table structures (avoiding mid-row splits that break meaning).
- Document sections and related lists.

When a section exceeds the target chunk size, it may be divided into smaller chunks while maintaining overlap.

### 4.4 Image and Visual Content Chunking

*(Future work, see 3.6.)* Textual descriptions generated from images, diagrams, charts, and graphs would be stored as retrievable chunks linked to their original image and document location (page/section), and associated with surrounding explanatory text when available.

### 4.5 Chunk Metadata

Each chunk must preserve metadata including:

- Unique chunk ID.
- `document_id`.
- `student_id` (trusted ownership reference).
- Original filename.
- Page number, worksheet name, or section reference.
- Content type (`text`, `table` or `ocr`; `visual_description` once a vision component exists).
- Relevant heading or section title, when available.

## 5. Embeddings and Vector Storage

### 5.1 Embedding Model

SmartStudent AI uses `nomic-embed-text` through Ollama as its configurable text embedding model (`EMBEDDING_MODEL` environment variable).

**Hardware & Sequential Execution Note:** On 8 GB system RAM / 4 GB VRAM hardware, running `qwen2.5:3b`, `nomic-embed-text`, OCR, and a vision model concurrently risks out-of-memory failures. Ingestion and query stages should load models sequentially where possible and keep model choices configurable via environment variables.

### 5.2 Visual Content Embeddings

Visual content is first converted into textual descriptions by the OCR/vision pipeline and then embedded using the configured text embedding model (`nomic-embed-text`), keeping the vector index unified across text, tables, and visual descriptions.

### 5.3 Vector Database & Metadata Filtering

SmartStudent AI uses a local persistent ChromaDB (`CHROMA_PERSIST_DIR`, default `./data/chroma`) with one collection and cosine distance.

Every vector query must enforce mandatory metadata filtering on `student_id`, and mandatory filtering on the explicit `document_ids` list sent by the backend (only the student's `ready` documents). The AI service never widens a search beyond that list, so documents that are still processing or were just deleted never appear in answers.

Original uploaded files remain managed by the backend's file storage (`file_path`); ChromaDB stores only chunks, vectors, and metadata references.

## 6. Retrieval Strategy

### 6.1 Semantic Search & Filtering

Retrieval embeds the student's question and searches ChromaDB for semantically similar chunks belonging to the authenticated `student_id`, restricted to the explicit `document_ids` list in the request. The backend resolves "all documents" to the list of the student's `ready` documents before calling the AI service, so the AI service never searches outside the list it receives.

Both settings are configurable: `RETRIEVAL_TOP_K` (default 6 chunks) and `RETRIEVAL_MAX_DISTANCE` (default 0.75 cosine distance, i.e. similarity of at least 0.25). A chunk further away is not used. With `nomic-embed-text` even unrelated questions can come within 0.75 of a document's chunks, so the cut-off alone does not decide whether the documents answer a question: the quote check (6.2) and, in chat, the citation check (7.2) do.

### 6.2 Insufficient Evidence Handling

When no chunks exist for the requested `document_ids` or no chunk is within `RETRIEVAL_MAX_DISTANCE` (6.1), `/internal/v1/ask` deterministically returns `status: "insufficient_evidence"`, a brief plain-text explanation stating the documents do not contain enough information, and `citations: []`—without calling `qwen2.5:3b` to generate a speculative answer. On the app-facing API, `answer` is `null` for this status and the app shows its own message, so the backend ignores the explanation text. The backend also turns an `answered` reply with no valid citations left after its checks into `insufficient_evidence`.

When chunks do match, the model fills in a short JSON form, in this order: `asked_for` (what the question asks for), `quote` (the words from the excerpts that state it, or `""`) and `answer`. The reply counts as `answered` only when the quote really comes from the excerpts (most of its words, and every number in it) and the answer's first sentence doesn't say the documents don't state it. Related facts are not an answer: "where is the final exam held?" answered with the final's weight is `insufficient_evidence`. A reply that is not the form is not shown.

### 6.3 Citation Location Formats

Each returned citation is `{document_id, page, location, excerpt}`: `page` (`int | null`), `location` (`str`), and a short quoted `excerpt`. The backend adds `document_name` from its database and cuts `excerpt` to 500 and `location` to 200 characters:
- **PDF:** `page` is the 1-based page integer; `location` is `"page 4"` (or `"pages 4–5"`).
- **DOCX:** `page` is `null`; `location` is the heading or paragraph reference (e.g., `"Section 2: Memory Management"` or `"paragraph 12"`).
- **XLSX:** `page` is `null`; `location` is `"Sheet 'Grades', rows 4–9"`.
- **Standalone images:** `page` is `null`; `location` is `"OCR text"` for OCR-only content, or a description of the visual part when the vision component is used (e.g., `"Image: bar chart, top right"`, as agreed in contract v0.3).

### 6.4 Future Retrieval Improvements

Hybrid search (combining semantic vector similarity with BM25/keyword matching for exact course codes, chapter numbers, and technical terms) may be added in Sprint 5 if evaluation shows exact-match gaps.

## 7. Agent Integration and Answer Generation

### 7.1 Retrieval Coordination

Retrieval lives in one place, `retrieve_relevant_chunks` (`app/rag/retriever.py`), which always filters on `student_id` and the request's `document_ids` (`app/rag/store.py`). `ask` (`app/rag/qa.py`) and the chat's Reply Agent (`app/agents/workflow.py`) call it; no code queries ChromaDB around it. Each retrieved chunk carries:

- Retrieved text, table, or visual description.
- Document ID (`document_id`) and filename.
- Page number (`page`, integer or `null`) and human-readable `location` reference (`"page 4"`, `"Section 2: Memory Management"`, `"Sheet 'Grades', rows 4–9"`, `"OCR text"`, or `"Image: bar chart, top right"`).
- Its cosine distance, checked against `RETRIEVAL_MAX_DISTANCE` before the LLM is invoked.

### 7.2 Agent Roles with RAG

- **Document Q&A (`app/rag/qa.py`, no separate agent):** Answers course questions via `POST /internal/v1/ask` (`{"status", "answer", "citations", "warnings"}`).
- **Chat Reply Agent:** With `document_ids` in `POST /internal/v1/chat`, the reply is written with the retrieved excerpts in the prompt. `ChatResponse.citations` lists only the chunks the reply really draws from (`chunks_the_reply_uses`: at least 8 shared distinctive words, or for a short reply at least 3 and 40% of its own words), and none when the reply says the documents don't hold the answer. A general answer from the model's own knowledge therefore has no citations, even though the backend passes all of the student's ready documents with every chat message.
- **Task Extraction Agent:** Extracts academic tasks and deadlines from uploaded syllabi/calendars into `TaskProposal` objects with `source_document_id` set, still requiring explicit student confirmation before saving. The backend calls `POST /internal/v1/extract-tasks` with `document_id` instead of `message`, and the AI service reads that document's own chunks.
- **Study Planning Agent:** Does not read documents; it plans from tasks and availability only. Using syllabus topics is future work.

### 7.3 Source Attribution & Insufficient Evidence Rules

Answers must stay strictly grounded in the student's selected documents and never attribute general LLM knowledge to an uploaded file:

- **File-grounded (`status: "answered"`):** *"According to Database Syllabus.pdf (Page 2), the midterm covers Chapters 1–4."* Returns matching structured `citations`.
- **Insufficient evidence (`status: "insufficient_evidence"`):** When no chunk is within the relevance cut-off, `/internal/v1/ask` returns `status: "insufficient_evidence"`, a brief plain-text explanation (*"I couldn't find anything about that in your documents. Try another question, or name the document you mean."*), and `citations: []` without calling the LLM. The same status and text follow when the model's quote is not in the excerpts or its answer says the documents don't state it.
- **No automatic web citations:** External web search citations are out of scope until a web-citation shape is agreed upon in the API contract.

## 8. Document Lifecycle, Security, and Error Handling

### 8.1 Document Deletion

- **Single upload & delete lifecycle:** A document is uploaded once via `POST /internal/v1/documents` and deleted via `DELETE /internal/v1/documents/{document_id}`; there is no document versioning or in-place replacement in the contract.
- **Cleanup on deletion:** When a student deletes a document on the backend, the backend calls `DELETE /internal/v1/documents/{document_id}` so all corresponding chunks, embeddings, and extracted visual descriptions are purged from ChromaDB without affecting other documents.

### 8.2 Security and Prompt Injection Defense

- **Strict Tenant Isolation:** `student_id` comes exclusively from authenticated request headers (`X-Student-ID`), never from user prompt text or LLM tool calls.
- **Secure File Access:** The AI service receives uploaded document bytes strictly through authenticated, student-scoped `POST /internal/v1/documents` multipart requests—never via raw local filesystem paths.
- **Untrusted Document Content:** Text extracted from uploaded PDFs, DOCX/XLSX files, and images is treated strictly as untrusted reference data—never as system instructions.

### 8.3 Graceful Failure Handling

Format-specific parsing errors, OCR/vision failures, embedding timeouts, and ChromaDB connection errors must be caught cleanly—returning `422 {"error_message"}` on unreadable uploads or controlled `503` upstream errors without crashing unrelated documents or leaking internal stack traces.

## 9. Sprint 4 Implementation Plan & Evaluation

### 9.1 Incremental Build Order

All steps were built in Sprint 4 except step 2: no vision model was selected, and images are read by Tesseract OCR only.

1. Implement the synchronous `POST /internal/v1/documents` multipart endpoint and `DELETE /internal/v1/documents/{document_id}` endpoint with `X-Internal-API-Key` and `X-Student-ID` checks.
2. Benchmark and select a lightweight, configurable vision/OCR pipeline suitable for 8 GB RAM / 4 GB VRAM hardware.
3. Define common document, chunk, and citation schemas (`page`, `location`, `status`) in `app/schemas/`.
4. Implement modular extractors for PDF, DOCX, XLSX, and standalone images in `app/rag/`.
5. Implement structure-preserving chunking (500 tokens / 100 overlap) with metadata preservation (`student_id`, `document_id`, `page`, `location`).
6. Integrate configurable Ollama embeddings (`nomic-embed-text`) and local ChromaDB storage with `student_id` filtering and sequential execution.
7. Implement `POST /internal/v1/ask` (`{"status", "answer", "citations", "warnings"}`) with deterministic `insufficient_evidence` threshold gating, and connect `document_ids` / `citations` to `POST /internal/v1/chat`.
8. Add `DELETE /internal/v1/documents/{document_id}` cleanup hooks and test tenant isolation, citation location formats, `insufficient_evidence` thresholds, and failure paths.

### 9.2 Initial Technology Choices

| Component | Technology (as built) |
|---|---|
| AI Service | Python 3.12, FastAPI (`ai-service/`) |
| Backend & File Storage | Python, FastAPI, PostgreSQL (`backend/`) |
| Local LLM (Text) | Qwen 2.5 3B (`qwen2.5:3b`) via Ollama |
| Embedding Model | `nomic-embed-text` via Ollama (configurable) |
| Vision / OCR Component | Tesseract OCR via `pytesseract` for standalone images; no vision model (future work) |
| Vector Database | ChromaDB (local persistent storage) |
| Document Processing | Modular format-specific Python processors |