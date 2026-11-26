# SmartStudent AI — RAG Pipeline Architecture

> **Current Implementation Status (Sprint 2):** Planned for **Sprint 4**. In Sprint 2, `ai-service/app/rag/` exists as a placeholder directory, and `ChatRequest.document_ids` / `ChatResponse.citations` (`[]`) are reserved in `app/schemas/chat.py` to match the backend API contract. Document ingestion, OCR/vision, embeddings, and retrieval are not yet implemented.

## 1. Purpose and Scope

### 1.1 Purpose

The Retrieval-Augmented Generation (RAG) system enables SmartStudent AI to understand and retrieve information from students' uploaded academic materials and use that information to provide accurate, context-aware answers.

The system will also support automatic internet research when uploaded documents do not contain sufficient information to answer a question.

The goal is to provide students with an academic assistant that can understand their course materials, answer questions, explain academic concepts, and supplement incomplete information using reliable external sources.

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
- OCR and visual understanding.
- Document chunking and embeddings.
- Vector storage and semantic retrieval.
- Automatic external web retrieval.
- Source attribution and grounded answer generation.
- Document version invalidation and vector cleanup upon document replacement or deletion.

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
| Vision Component | AI Service (`app/rag/`) | Separate configurable vision-capable component that interprets diagrams, charts, graphs, and visual content into text descriptions |
| Chunking Component | AI Service (`app/rag/`) | Divides extracted content into manageable sections while preserving structure |
| Embedding Component | AI Service (`app/rag/`) | Converts text chunks into numerical vectors via a configurable embedding model |
| Vector Store (ChromaDB) | AI Service (`app/rag/`) | Stores embeddings, document chunks, and ownership/location metadata |
| Document Retrieval | AI Service (`app/rag/`) | Searches uploaded academic materials filtered by `student_id` and optional `course_id`/`document_ids` |
| Web Retrieval | AI Service (`app/rag/`) | Searches external internet sources when uploaded documents are insufficient |
| AI Orchestrator & Agents | AI Service (`app/agents/`) | Coordinates retrieval and generates answers with clear source attribution |

### 2.3 High-Level Processing Flow

1. A student uploads an academic document to the backend API.
2. The backend stores the file server-side, records metadata (`status="processing"`), and triggers AI-service document processing through an agreed internal endpoint.
3. The AI service retrieves the document content through an authenticated, student-scoped access mechanism.
4. The appropriate document processor extracts text, tables, and embedded images.
5. OCR and vision processing handle scanned text and visual information when necessary.
6. Extracted content is converted into a common document representation.
7. Content is divided into chunks while preserving structural context and source references.
8. The embedding component generates vectors using the configured embedding model.
9. Chunks, embeddings, and metadata are stored in the vector database, and the AI service reports processing completion or failure back to the backend so the backend can update the document's `ready` or `failed` status.
10. When a student asks a question via `POST /internal/v1/chat`, the orchestrator coordinates document retrieval filtered to that student.
11. If retrieved document chunks are insufficient, the orchestrator automatically initiates external web retrieval.
12. The Academic Assistant Agent generates an answer with structured `citations` distinguishing document sources from external web sources.

#### Secure File-Access & Service Boundary Rules
- **No shared local filesystem assumption:** The AI service must not assume direct access to the backend's local filesystem (`file_path`) or accept arbitrary filesystem paths in requests.
- **Authenticated, student-scoped access:** File transfer or retrieval between the backend and AI service must be authenticated (`X-Internal-API-Key`) and strictly restricted to the document belonging to the requesting `student_id`.

#### Document-Processing API Contract (Sprint 4 Coordination Item)
Before implementing Sprint 4 ingestion, the AI-service and backend developers must agree on the internal document-processing contract:
- **Trigger endpoint:** Which internal endpoint initiates document processing (e.g., `POST /internal/v1/documents/process`).
- **Request payload & file transfer:** What metadata the backend sends (`document_id`, `student_id`, `content_type`, filename, version) and how file bytes or authenticated download streams are passed.
- **Result reporting & status ownership:** The backend remains the sole owner of `documents` metadata and database status (`processing | ready | failed`), while the AI service reports processing results (extracted `page_count`, chunk count, or structured `error_message`) through the agreed internal response/callback contract.
- **Retry semantics:** How failed processing jobs are retried without leaving orphaned or duplicate chunks in ChromaDB.

### 2.4 Modular Design

Each document format has its own processing component, but all processors produce a common output structure.

This allows individual processors, OCR/vision backends, embedding models, or vector stores to be replaced or upgraded without redesigning the entire RAG pipeline.

## 3. Document Processing and Content Extraction

### 3.1 General Processing Approach

SmartStudent AI will use separate document processors for each supported file format.

Each processor extracts available content and converts it into a common document representation that preserves document structure and location metadata rather than flattening everything into unattributed plain text.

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

#### Vision Component Selection & Hardware Constraints (Open Decision for Sprint 4)
- **Why a separate component is required:** The active local LLM (`qwen2.5:3b`) is a **text-only** model and cannot process images directly. A dedicated, configurable vision-capable component (e.g., a lightweight local vision-language model via Ollama or a dedicated vision/OCR backend) must be selected and benchmarked in Sprint 4.
- **Hardware memory limits (8 GB RAM / 4 GB VRAM):** Running `qwen2.5:3b`, an embedding model (`nomic-embed-text`), OCR, and a vision model simultaneously on 8 GB system RAM and 4 GB VRAM would cause memory exhaustion or severe swapping. The pipeline must keep the vision model configurable (`VISION_MODEL`), avoid committing to a heavyweight model before testing on target hardware, and execute ingestion stages (vision/OCR $\rightarrow$ embeddings) sequentially rather than keeping all models resident in VRAM at once.

Original image files remain stored server-side on the backend and linked by reference rather than embedded directly in the vector store.

### 3.7 Common Document Representation

All document processors must produce a common structured representation containing:

- Document ID (`document_id`).
- Student ID (`student_id`) from trusted backend context.
- Course ID or course name, when applicable.
- Document filename and format (`content_type`).
- Extracted text.
- Extracted tables.
- Image references and visual descriptions.
- Page numbers, worksheet names, or section references.
- Document version.
- Processing status and error details, when applicable.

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

Textual descriptions generated from images, diagrams, charts, and graphs are stored as retrievable chunks linked to their original image and document location (page/section), and associated with surrounding explanatory text when available.

### 4.5 Chunk Metadata

Each chunk must preserve metadata including:

- Unique chunk ID.
- `document_id` and document version.
- `student_id` (trusted ownership reference).
- `course` / `course_id`, when applicable.
- Original filename.
- Page number, worksheet name, or section reference.
- Content type (`text`, `table`, or `visual_description`).
- Relevant heading or section title, when available.

## 5. Embeddings and Vector Storage

### 5.1 Embedding Model

SmartStudent AI plans to use `nomic-embed-text` through Ollama as its initial configurable text embedding model (`EMBEDDING_MODEL` environment variable).

**Hardware & Sequential Execution Note:** On 8 GB system RAM / 4 GB VRAM hardware, running `qwen2.5:3b`, `nomic-embed-text`, OCR, and a vision model concurrently risks out-of-memory failures. Ingestion and query stages should load models sequentially where possible and keep model choices configurable via environment variables.

### 5.2 Visual Content Embeddings

Visual content is first converted into textual descriptions by the OCR/vision pipeline and then embedded using the configured text embedding model (`nomic-embed-text`), keeping the vector index unified across text, tables, and visual descriptions.

### 5.3 Vector Database & Metadata Filtering

SmartStudent AI plans to use a local ChromaDB deployment for Sprint 4 development and retrieval.

Every vector query must enforce mandatory metadata filtering on `student_id`, with optional filtering on `course`, `document_id` (or `ChatRequest.document_ids`), and active document version. Student ownership restrictions must never be bypassed by course or document filters.

Original uploaded files remain managed by the backend's file storage (`file_path`); ChromaDB stores only chunks, vectors, and metadata references.

## 6. Retrieval Strategy

### 6.1 Semantic Search & Filtering

Retrieval embeds the student's question and searches ChromaDB for semantically similar chunks belonging to the authenticated `student_id`, supporting scoped searches across:

- Specific `document_ids` sent in `ChatRequest`.
- All documents associated with a course.
- All active documents owned by the student when broader context is needed.

The top-$k$ chunk count and similarity threshold will remain configurable and be calibrated during Sprint 4 evaluation.

### 6.2 Automatic Web Retrieval

When uploaded documents do not exist or do not contain sufficient information to answer a question:

1. The orchestrator searches the student's uploaded academic materials first.
2. It evaluates whether the retrieved document chunks adequately cover the question.
3. When coverage is missing or incomplete, it automatically triggers external web retrieval using a sanitized search query (never uploading private student documents).
4. Both document chunks and external web results are passed to the Academic Assistant Agent with explicit source-type tags.

### 6.3 Source Reliability

Web retrieval should prioritize authoritative sources (university sites, official technical documentation, academic publications, government/educational institutions) and never invent URLs, citations, or unverified claims.

### 6.4 Future Retrieval Improvements

Hybrid search (combining semantic vector similarity with BM25/keyword matching for exact course codes, chapter numbers, and technical terms) may be added in Sprint 5 if evaluation shows exact-match gaps.

## 7. Agent Integration and Answer Generation

### 7.1 Retrieval Coordination

Individual agents do not query ChromaDB or external search APIs directly. The orchestrator centralizes retrieval, enforces `student_id` ownership filtering, and passes structured context objects to the active agent:

- Retrieved text, table, or visual description.
- Source type (`document` vs. `web`).
- Document ID, filename, and page/worksheet/section reference (for document sources).
- Source title and URL (for web sources).

### 7.2 Agent Roles with RAG

- **Academic Assistant Agent:** Answers course questions, explains concepts, and populates `ChatResponse.citations` with document/page or web citations.
- **Task Extraction Agent:** Extracts academic tasks and deadlines from uploaded syllabi/calendars into `TaskProposal` objects with `source_document_id` set, still requiring explicit student confirmation before saving.
- **Study Planning Agent:** Uses extracted syllabus topics and exam requirements alongside task deadlines and availability.

### 7.3 Source Attribution Rules

Answers must clearly separate three epistemic categories and never claim external or general LLM knowledge came from an uploaded file:

- **File-grounded:** *"According to Database Syllabus.pdf (Page 2), the midterm covers Chapters 1–4."*
- **Supplemented by external sources:** *"Your lecture notes introduce TCP connection establishment but omit the teardown sequence. Based on external networking documentation..."*
- **Not found / unverified:** *"I couldn't find this information in your uploaded course materials..."*

## 8. Document Lifecycle, Security, and Error Handling

### 8.1 Versioning and Deletion

- **Updates / Replacement:** When a student replaces a document on the backend, new chunks and embeddings are indexed under the new version and previous-version chunks are excluded from retrieval.
- **Deletion:** When a student deletes a document on the backend, its corresponding chunks, embeddings, and extracted visual descriptions are purged from ChromaDB without affecting other documents.

### 8.2 Security and Prompt Injection Defense

- **Strict Tenant Isolation:** `student_id` comes exclusively from authenticated request headers (`X-Student-ID`), never from user prompt text or LLM tool calls.
- **Secure File Access:** The AI service accesses document files only through authenticated, student-scoped backend endpoints/streams—never via raw local filesystem paths.
- **Untrusted Document Content:** Text extracted from uploaded PDFs, DOCX/XLSX files, images, and web pages is treated strictly as untrusted reference data—never as system instructions.
- **Privacy in Web Search:** External search queries contain only the academic question/topic, never private student files or personal identifiers.

### 8.3 Graceful Failure Handling

Format-specific parsing errors, OCR/vision failures, embedding timeouts, ChromaDB connection errors, or web search failures must be caught cleanly—reporting per-document processing failures back to the backend without crashing unrelated documents or leaking internal stack traces.

## 9. Sprint 4 Implementation Plan & Evaluation

### 9.1 Incremental Build Order

1. Finalize the internal document-processing API contract and secure file-access mechanism with the backend developer.
2. Benchmark and select a lightweight, configurable vision/OCR pipeline suitable for 8 GB RAM / 4 GB VRAM hardware.
3. Define common document, chunk, and citation schemas in `app/schemas/`.
4. Implement modular extractors for PDF, DOCX, XLSX, and standalone images in `app/rag/`.
5. Implement structure-preserving chunking (500 tokens / 100 overlap) with metadata preservation.
6. Integrate configurable Ollama embeddings (`nomic-embed-text`) and local ChromaDB storage with `student_id` filtering and sequential execution.
7. Connect semantic retrieval and `ChatResponse.citations` to `POST /internal/v1/chat`.
8. Add automatic external web search fallback and explicit source-attribution prompts.
9. Add document replacement/deletion cleanup hooks and test isolation, citation accuracy, and failure paths.

### 9.2 Initial Technology Choices

| Component | Planned Technology |
|---|---|
| AI Service | Python 3.12, FastAPI (`ai-service/`) |
| Backend & File Storage | Python, FastAPI, PostgreSQL (`backend/`) |
| Local LLM (Text) | Qwen 2.5 3B (`qwen2.5:3b`) via Ollama |
| Embedding Model | `nomic-embed-text` via Ollama (configurable) |
| Vision / OCR Component | Configurable lightweight vision-language model / OCR engine (TBD after Sprint 4 hardware benchmark) |
| Vector Database | ChromaDB (local persistent storage) |
| Document Processing | Modular format-specific Python processors |
| External Retrieval | Web search API / retrieval tool |