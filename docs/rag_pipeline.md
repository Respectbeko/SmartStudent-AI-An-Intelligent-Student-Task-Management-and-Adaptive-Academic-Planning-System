# SmartStudent AI — Initial RAG Pipeline

## 1. Purpose and Scope

### 1.1 Purpose

The Retrieval-Augmented Generation (RAG) system enables SmartStudent AI to understand and retrieve information from students' uploaded academic materials and use that information to provide accurate, context-aware answers.

The system will also support automatic internet research when uploaded documents do not contain sufficient information to answer a question.

The goal is to provide students with an academic assistant that can understand their course materials, answer questions, explain academic concepts, and supplement incomplete information using reliable external sources.

### 1.2 Supported Input Formats

The initial design supports:

- PDF documents.
- Microsoft Word documents (DOCX).
- Microsoft Excel spreadsheets (XLSX).
- Standalone image files.

The system must support both text-based and image-based academic content, including scanned documents, lecture slides, screenshots, diagrams, charts, graphs, and tables.

### 1.3 Scope

The initial RAG architecture covers:

- Document upload and processing.
- Text, table, and image-content extraction.
- OCR and visual understanding.
- Document chunking and embeddings.
- Vector storage and semantic retrieval.
- Automatic external web retrieval.
- Source attribution and grounded answer generation.
- Document ownership, versioning, and deletion.

The initial task defines the architecture and technical decisions. Full implementation and integration will take place in later development tasks.

## 2. System Architecture

### 2.1 Overview

The RAG system uses a modular architecture coordinated by the LangGraph orchestrator.

Document processing, embedding generation, vector storage, document retrieval, and web retrieval are handled by separate components.

The orchestrator coordinates these components and provides relevant information to the appropriate AI agent.

### 2.2 Main Components

| Component | Responsibility |
|---|---|
| Document Upload | Receives academic documents from students. |
| Document Processors | Extract text, tables, and images from supported formats. |
| OCR Component | Extracts text from scanned documents and images. |
| Vision Component | Interprets diagrams, charts, graphs, and other visual content. |
| Chunking Component | Divides extracted content into manageable sections. |
| Embedding Component | Converts text chunks into numerical vectors. |
| ChromaDB | Stores embeddings, document chunks, and associated metadata. |
| Document Retrieval | Searches uploaded academic materials for relevant information. |
| Web Retrieval | Searches external internet sources when additional information is required. |
| LangGraph Orchestrator | Coordinates retrieval and provides relevant context to AI agents. |
| AI Agents | Use retrieved information to answer questions and perform academic tasks. |

### 2.3 High-Level Processing Flow

1. A student uploads an academic document.
2. The appropriate document processor extracts its content.
3. OCR and vision processing handle scanned text and visual information when necessary.
4. Extracted content is converted into a common document representation.
5. Content is divided into chunks while preserving useful context and source references.
6. The embedding component generates vectors using the selected embedding model.
7. Chunks, embeddings, and metadata are stored in ChromaDB.
8. When a student asks a question, the LangGraph orchestrator coordinates document retrieval.
9. If the retrieved information is insufficient, the orchestrator automatically initiates web retrieval.
10. Relevant information is provided to the appropriate AI agent.
11. The agent generates an answer with clear source attribution.

### 2.4 Modular Design

Each document format has its own processing component, but all processors produce a common output structure.

This allows individual components to be replaced or upgraded without requiring changes to the entire RAG pipeline.

The embedding model and vector database should also remain configurable to support future improvements.

## 3. Document Processing and Content Extraction

### 3.1 General Processing Approach

SmartStudent AI will use separate document processors for each supported file format.

Each processor extracts the available content and converts it into a common document representation that can be used by the RAG pipeline.

The processing system must preserve useful document structure and source information rather than extracting plain text without context.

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

OCR and vision understanding serve different purposes.

**OCR** extracts readable text from scanned pages, screenshots, and images.

**Vision understanding** interprets visual information, including:

- Network topology diagrams.
- Mathematical graphs.
- Flowcharts.
- Scientific diagrams.
- Charts and figures.
- Educational illustrations.

The vision component should generate useful textual descriptions of visual content so that the information can participate in the text-based embedding and retrieval pipeline.

The original images must also be preserved so that the system can refer back to them when necessary.

### 3.7 Common Document Representation

All document processors must produce a common structured representation containing:

- Document ID.
- Student ID or trusted ownership reference.
- Course ID, when applicable.
- Document filename and format.
- Extracted text.
- Extracted tables.
- Image references and visual descriptions.
- Page numbers, worksheet names, or section references.
- Document version.
- Processing status and errors, when applicable.

This representation provides a consistent input for the chunking and embedding components.

## 4. Chunking Strategy

### 4.1 Purpose

Chunking divides extracted document content into smaller sections that can be independently embedded, stored, and retrieved.

Instead of sending entire documents to the LLM, the retrieval system can identify and provide only the sections relevant to a student's question.

### 4.2 Initial Chunking Configuration

The initial configuration will use:

| Setting | Initial Value |
|---|---|
| Chunk Size | 500 tokens |
| Chunk Overlap | 100 tokens |

These values are initial defaults and may be adjusted after retrieval quality testing.

### 4.3 Context Preservation

The chunking component should preserve meaningful document boundaries whenever possible.

It should prioritize:

- Headings and subheadings.
- Paragraph boundaries.
- Table structures.
- Document sections.
- Related lists and explanations.

The system should avoid splitting tables or closely related information in ways that make their meaning difficult to understand.

When a section exceeds the target chunk size, it may be divided into smaller chunks while maintaining appropriate overlap.

### 4.4 Image and Visual Content Chunking

Textual descriptions generated from images, diagrams, charts, and graphs should be stored as retrievable content.

Each visual description should retain a reference to its original image and document location.

Related text and visual descriptions should be associated when they explain the same topic or section.

### 4.5 Chunk Metadata

Each chunk should preserve metadata including:

- Unique chunk ID.
- Document ID and version.
- Student ownership reference.
- Course ID, when applicable.
- Original filename.
- Page number, worksheet name, or section reference.
- Content type, such as text, table, or visual description.
- Relevant heading or section title, when available.

This metadata enables accurate retrieval, filtering, and source attribution.

## 5. Embeddings and Vector Storage

### 5.1 Embedding Model

SmartStudent AI will initially use `nomic-embed-text` through Ollama as its text embedding model.

The embedding component converts processed text chunks into numerical vectors that represent their semantic meaning.

This allows the retrieval system to identify relevant content based on meaning rather than relying only on exact keyword matches.

The embedding model must be configurable so that it can be replaced or upgraded without redesigning the entire RAG pipeline.

### 5.2 Visual Content Embeddings

The selected embedding model is designed for text embeddings.

Therefore, visual content will first be interpreted by the vision component.

The resulting textual descriptions of diagrams, charts, graphs, and other images will then be converted into embeddings using `nomic-embed-text`.

Original images must remain stored separately and linked to their corresponding descriptions and document references.

### 5.3 Vector Database

SmartStudent AI will initially use ChromaDB as its vector database.

ChromaDB will store:

- Document chunks.
- Their corresponding embeddings.
- Chunk metadata.
- Document and version references.
- Student and course ownership references.

### 5.4 Metadata Filtering

Vector retrieval must support filtering by:

- Student ownership.
- Course ID, when applicable.
- Document ID.
- Document version.
- Other relevant document metadata.

Student ownership restrictions must always be enforced. Retrieval must never expose another student's documents.

### 5.5 Storage and Configuration

The initial implementation will use a local ChromaDB deployment for development and testing.

The vector database and embedding model should remain configurable to allow future migration or replacement.

Original uploaded files and extracted image assets will be stored separately from the vector database. ChromaDB will retain references to those assets rather than serving as their primary file storage location.

## 6. Retrieval Strategy

### 6.1 Initial Retrieval Approach

SmartStudent AI will initially use semantic search to retrieve relevant document chunks.

Semantic search uses embeddings to identify content based on meaning rather than requiring exact keyword matches.

For example, a question about midterm preparation should be able to retrieve a document section titled "Topics Covered in the First Examination" even when the wording differs.

### 6.2 Course and Document Filtering

Retrieval should support searching:

- A specific course.
- All documents belonging to a specific course.
- A specific document.
- Multiple courses when the student explicitly requests a broader search.
- All relevant academic materials available to the student when appropriate.

The system must apply student ownership restrictions to every retrieval request.

### 6.3 Initial Retrieval Configuration

The initial retrieval system will:

- Generate an embedding for the student's question.
- Search ChromaDB for semantically similar chunks.
- Apply relevant student, course, and document filters.
- Retrieve the most relevant results.
- Preserve source metadata for answer attribution.

The number of retrieved chunks and similarity thresholds should be configurable and evaluated during testing.

### 6.4 Automatic Web Retrieval

SmartStudent AI must support internet search in addition to uploaded-document retrieval.

The LangGraph orchestrator will coordinate both retrieval sources.

The system should:

1. Search the student's uploaded academic materials.
2. Evaluate whether the retrieved information sufficiently answers the question.
3. Automatically initiate web retrieval when information is missing, incomplete, or insufficient.
4. Retrieve relevant information from reliable external sources.
5. Provide both file-based and externally retrieved information to the appropriate AI agent.
6. Generate an answer that clearly distinguishes the two sources.

The student should not need to approve ordinary web searches individually.

### 6.5 Source Reliability

Web retrieval should prioritize reliable sources, including:

- Official university websites.
- Academic publications and research papers.
- Official technical documentation.
- Government and educational institutions.
- Reputable educational resources.

The system should evaluate source relevance and reliability before using retrieved information.

It must not invent sources, citations, or unsupported claims.

### 6.6 Future Retrieval Improvements

Hybrid search, combining semantic search and keyword-based search, may be introduced in a future iteration.

This could improve retrieval for exact terms such as course codes, chapter numbers, assignment names, and technical terminology.

The retrieval architecture should remain modular to support this enhancement.

## 7. Agent Integration and Answer Generation

### 7.1 Retrieval Coordination

The LangGraph orchestrator will manage the retrieval process.

Individual AI agents should not connect directly to ChromaDB or independently manage the retrieval infrastructure.

Instead, the orchestrator will coordinate document retrieval and web retrieval, then provide relevant information to the appropriate agent.

This centralizes retrieval logic, security filtering, and source management.

### 7.2 Agent Responsibilities

The initial architecture will use the following agents:

**Academic Assistant Agent**

- Answers questions about uploaded academic materials.
- Explains academic concepts using retrieved information.
- Combines document-based information with external research when necessary.
- Clearly identifies the sources used in its answers.

**Task Extraction Agent**

- Identifies assignments, exams, projects, quizzes, presentations, and other academic tasks in student messages and supported documents.
- Extracts relevant details such as titles and explicitly stated deadlines.
- Uses document references to preserve the origin of extracted information.
- Follows the existing task-creation confirmation rules.

**Study Planning Agent**

- Uses relevant course materials when preparing study plans.
- Identifies topics, requirements, and academic priorities from uploaded documents.
- Uses retrieved information alongside student tasks, availability, and scheduling data.
- Avoids treating unsupported or uncertain information as confirmed requirements.

### 7.3 Retrieved Context

The orchestrator should provide agents with structured retrieval results containing:

- Retrieved text or visual descriptions.
- Source type: uploaded document or external web source.
- Document ID and filename, when applicable.
- Page number, worksheet, or section reference, when available.
- External source title and URL, when applicable.
- Relevant course and ownership metadata.
- Retrieval relevance information, when available.

### 7.4 Answer Generation

The selected agent will use the retrieved context to generate an answer.

Answers should:

- Directly address the student's question.
- Use relevant information from retrieved sources.
- Preserve the distinction between file-based and externally retrieved information.
- Avoid unsupported claims.
- Include source references whenever available.
- Clearly communicate uncertainty or missing information.

The system should not imply that information came from an uploaded document when it was obtained externally.

### 7.5 Source Attribution

Answers must distinguish between information obtained from uploaded files and information obtained from the internet.

Examples:

**Information found in uploaded files:**

"According to Database Syllabus.pdf, the midterm covers Chapters 1–4."

**Information supplemented by external research:**

"Your lecture notes introduce TCP connection establishment but do not explain the complete process. I supplemented the explanation using external networking documentation."

**Information not found in uploaded files:**

"I couldn't find this information in your uploaded course materials. The following explanation is based on external sources."

When external sources are used, the answer should provide accessible citations or links.

When file information is used, the answer should identify the original document and its location whenever available.

## 8. Document Management, Versioning, and Deletion

### 8.1 Document Identification

Every uploaded document must receive a unique document ID.

The system must associate each document with:

- Its owner.
- Its course, when applicable.
- Its original filename and format.
- Its current version.
- Its processing status.
- Its upload and modification timestamps.

### 8.2 Multiple Documents per Course

Students must be able to upload multiple documents for the same course.

For example, a Database Systems course may contain:

- Course syllabus.
- Lecture slides.
- Academic calendar.
- Assignment instructions.
- Additional study materials.

The retrieval system should be able to search across all documents belonging to a course.

Documents must remain independently identifiable and manageable.

### 8.3 Document Versioning

The system must support document updates and replacement.

When a document is replaced or updated:

1. A new document version is created.
2. The updated file is processed again.
3. Its content is extracted and divided into chunks.
4. New embeddings are generated.
5. The vector database is updated with the new content.
6. The previous version is excluded from normal retrieval.

The system must prevent outdated versions from appearing in ordinary search results.

### 8.4 Document Deletion

When a student deletes a document:

- Its chunks must be removed from ChromaDB.
- Its embeddings must no longer be retrievable.
- Its extracted image descriptions and associated metadata must be removed.
- Stored image assets and the original file must be deleted according to the document storage policy.

Deletion must not affect unrelated documents belonging to the same course.

### 8.5 Ownership and Course Isolation

Every document must remain associated with its student owner.

Documents belonging to different students must never be exposed through retrieval.

Course-specific retrieval should only search documents associated with the requested course.

Cross-course retrieval is permitted when the student explicitly requests it, but it must remain restricted to that student's own academic materials.

## 9. Security, Reliability, and Error Handling

### 9.1 Student Data Isolation

The system must enforce student ownership restrictions throughout document processing, storage, and retrieval.

- Every document and its associated content must belong to an authenticated student.
- Student identity must come from trusted authentication context rather than unverified AI-generated input.
- Every retrieval request must enforce ownership restrictions.
- Agents must not access another student's documents or extracted content.
- Course filters must not bypass student ownership restrictions.

### 9.2 Untrusted Content and Prompt Injection

Uploaded documents and retrieved web pages must be treated as untrusted content.

Instructions found inside documents, images, or web pages must not override system instructions, agent responsibilities, or security rules.

Retrieved content should be provided to agents as reference material rather than executable instructions.

### 9.3 Source Reliability and Accuracy

The system must:

- Prefer reliable and relevant external sources.
- Preserve source references throughout retrieval and answer generation.
- Avoid inventing deadlines, academic requirements, citations, or factual claims.
- Distinguish verified document information from external information.
- Communicate uncertainty when sources are incomplete or contradictory.

### 9.4 Missing or Insufficient Information

If uploaded documents do not contain enough information to answer a question, the system should automatically attempt web retrieval.

If the information is not found in uploaded documents, the answer must explicitly state that it comes from external sources.

If neither uploaded documents nor reliable external sources provide sufficient information, the system should explain that it cannot provide a reliable answer.

### 9.5 Conflicting Information

If uploaded documents or external sources contain conflicting information:

- The system must identify the disagreement.
- It must identify which sources provide the conflicting information.
- It must avoid silently choosing an unsupported answer.
- It should ask the student for clarification when the conflict cannot be resolved reliably.

A clearly established source priority may be used when appropriate, but it must not be assumed without justification.

### 9.6 Processing and Retrieval Errors

The system should handle failures gracefully, including:

- Unsupported file formats.
- Corrupted or unreadable documents.
- OCR failures.
- Vision-processing failures.
- Embedding-generation failures.
- Vector database connection failures.
- Web search failures.
- Missing or inaccessible external sources.

An error affecting one document should not unnecessarily prevent processing other valid documents.

Failed operations should provide meaningful error information and should not silently produce incomplete or misleading results.

### 9.7 Privacy and External Search

Only information necessary to perform a web search should be sent to external search services.

Private student documents must not be uploaded to external websites as part of ordinary web retrieval.

The system should search using the student's question or a carefully constructed query without unnecessarily exposing personal or private academic information.

## 10. Initial Implementation Plan and Future Improvements

### 10.1 Initial Implementation Goals

The initial implementation will focus on establishing a functional document-based RAG pipeline.

The implementation should be developed incrementally, with each component tested independently before full integration.

The initial development priorities are:

1. Implement document upload and processing interfaces.
2. Implement PDF, DOCX, XLSX, and image processing components.
3. Integrate OCR and vision-based content understanding.
4. Implement the common document representation.
5. Implement document chunking with configurable size and overlap.
6. Integrate `nomic-embed-text` through Ollama.
7. Integrate ChromaDB for vector storage.
8. Implement semantic document retrieval with metadata filtering.
9. Integrate retrieval with the LangGraph orchestrator and AI agents.
10. Implement automatic web retrieval and source attribution.
11. Implement document versioning, replacement, and deletion.
12. Test security, retrieval accuracy, and error handling.

### 10.2 Initial Technology Choices

| Component | Initial Technology or Approach |
|---|---|
| AI service | Python |
| LLM | Qwen 2.5 3B through Ollama |
| Orchestration | LangGraph |
| Embedding model | `nomic-embed-text` through Ollama |
| Vector database | ChromaDB |
| Retrieval | Semantic search |
| Document processing | Modular format-specific processors |
| Image processing | OCR and vision model |
| External information | Web search component |

These are initial choices and may be adjusted based on testing, hardware limitations, and integration requirements.

### 10.3 Future Improvements

Potential improvements include:

- Hybrid search combining semantic and keyword retrieval.
- Multimodal embeddings for more advanced image retrieval.
- Improved document understanding and table extraction.
- Better retrieval ranking and relevance evaluation.
- Support for additional academic file formats.
- Improved handling of handwritten notes.
- More advanced source verification.
- Scalable vector database deployment.
- Background document processing for larger uploads.

### 10.4 Testing and Evaluation

The RAG pipeline should be evaluated using representative academic documents and student questions.

Testing should cover:

- Correct text and table extraction.
- Accurate interpretation of diagrams and charts.
- Preservation of document structure and source references.
- Correct chunking and metadata association.
- Retrieval of relevant information.
- Student and course data isolation.
- Accurate distinction between file-based and web-based information.
- Appropriate handling of missing or conflicting information.
- Correct document replacement and deletion.
- Graceful handling of processing and retrieval failures.

The system should be improved based on retrieval accuracy, answer quality, reliability, and resource consumption.

### 10.5 Scope of This Document

This document defines the initial RAG architecture and its intended behavior.

It does not represent a fully implemented RAG system. Detailed library selection, configuration, API contracts, and implementation decisions may be refined during development.