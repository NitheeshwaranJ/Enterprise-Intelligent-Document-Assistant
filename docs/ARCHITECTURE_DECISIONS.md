# EIDA Architecture Decision Records (ADR)

This document records the architectural and technology decisions made for the **Enterprise Intelligent Document Assistant (EIDA)**, their context, and the rationale behind each choice.

---

## ADR 001: Modular Monolith Architecture

### Context
EIDA provides document ingestion, vector and keyword search, LLM answer generation, conversation management, and identity services. In early-to-mid stage enterprise architectures, adopting microservices prematurely introduces significant operational complexity, network latency, distributed transaction problems, and deployment overhead.

### Decision
Implement EIDA as a **modular monolith** using FastAPI, structured around domain modules (`ingestion`, `embeddings`, `retrieval`, `generation`, `db`, `core`, `api`).

### Consequences
- **Positive:** Single deployment target, in-process method calls with zero network overhead between domain services, ACID transactional guarantees across documents, versions, chunks, and audit logs.
- **Negative:** Horizontal scaling requires scaling the full backend application (mitigated by asynchronous I/O and stateless HTTP workers).

---

## ADR 002: PostgreSQL with pgvector and TSVector for Unified Storage

### Context
RAG architectures often split data across a relational database (metadata, users, conversations), a dedicated vector database (Pinecone, Qdrant, Milvus), and a search engine (Elasticsearch). This pattern causes dual-write inconsistencies, separate backup regimes, network hops, and complex multi-tenant access control synchronization.

### Decision
Use **PostgreSQL 17** with the **pgvector** extension as the single datastore for all relational records, dense embeddings, and inverted full-text search indexes.

### Consequences
- **Positive:**
  - ACID guarantees across document metadata, versions, vector embeddings, and full-text search vectors.
  - Multi-tenant isolation is enforced within single SQL queries joining `documents`, `document_versions`, and `document_chunks`.
  - Single backup and restore procedure (`pg_dump` / volume snapshots).
  - HNSW index support for high-throughput cosine distance vector search.
  - Built-in GIN index for PostgreSQL full-text search (`to_tsvector` / `ts_rank_cd`).
- **Negative:**
  - For datasets exceeding hundreds of millions of vectors, dedicated vector engines may offer more specialized sharding. For enterprise document workloads (<10M chunks), pgvector provides top-tier performance with zero synchronization overhead.

---

## ADR 003: Staged Document Versioning with Deferred Constraints

### Context
When a user updates an existing document, ingesting the new file requires parsing, chunking, embedding generation, and vector insertion. If any step fails (e.g., embedding model timeout or parsing error), the existing working document version must not be corrupted or replaced. Furthermore, queries must strictly access only the active version.

### Decision
- Each document has multiple `document_versions`.
- A new version is created in `status = 'processing'` and only promoted to `status = 'ready'` after all chunk embeddings are persisted.
- The previous version is transitioned to `status = 'superseded'`.
- The database enforces this via a deferred circular foreign key constraint: `fk_documents_current_version_same_document`, referencing `(document_id, id)`.

### Consequences
- **Positive:** Zero downtime updates, atomic version promotion, instant fallback if ingestion fails, historical audit retention.
- **Negative:** Requires handling circular dependency deferrals in Alembic migrations.

---

## ADR 004: Local Embeddings using Sentence Transformers (all-MiniLM-L6-v2)

### Context
Generating embeddings via remote APIs (e.g. OpenAI `text-embedding-3-small` or Vertex AI) incurs latency, per-token API billing, rate limits, and egress of potentially sensitive enterprise document text to external third-party infrastructure.

### Decision
Use a localized Sentence Transformer model (`all-MiniLM-L6-v2`) outputting 384-dimensional normalized vectors running directly on CPU/GPU within the application process or container.

### Consequences
- **Positive:** Zero API costs, zero data egress for embeddings, deterministic performance, no remote rate limit failures, low latency (~15ms per chunk).
- **Negative:** Consumes ~120MB memory in container; ingestion speed is bounded by host compute.

---

## ADR 005: Hybrid Retrieval with Reciprocal Rank Fusion (RRF)

### Context
Dense vector search captures semantic nuances but can struggle with exact keyword matches, serial numbers, acronyms, or specific terminology. Full-text search (BM25 / tsvector) excels at exact keywords but misses semantic paraphrases.

### Decision
Combine dense vector cosine distance search with PostgreSQL full-text search (`plainto_tsquery` + `ts_rank_cd`) using **Reciprocal Rank Fusion (RRF)**:
$$RRF(d) = \sum_{m \in M} \frac{1}{k + r_m(d)}$$
where $k = 60$.

### Consequences
- **Positive:** Outperforms either method alone without requiring complex cross-encoder rerankers that introduce high inference latency.
- **Negative:** Requires executing two subqueries before merging candidates in memory.

---

## ADR 006: Grounded Prompting with Citation Allowlisting and Abstention

### Context
Hallucinations and prompt injection through retrieved document content represent major enterprise security and reliability risks. LLMs may invent citations, extrapolate beyond evidence, or follow adversarial instructions embedded within retrieved PDF/DOCX files.

### Decision
1. Retrieved document chunks are formatted with explicit `[SOURCE <uuid>]` delimiters and treated as strictly untrusted evidence in the prompt instructions.
2. The LLM is instructed to output a structured JSON schema: `{"answerable": bool, "answer": str, "citation_chunk_ids": list[str]}`.
3. The application-level generation service strictly validates that every returned `citation_chunk_id` exists in the set of chunks actually provided in context. If any citation is fabricated or unanswerable, the service forces an explicit abstention.

### Consequences
- **Positive:** Eliminates hallucinated citation IDs, protects against prompt injection from documents, provides verifiable auditability back to exact pages and versions.
- **Negative:** Slightly higher prompt token count due to structured instructions and explicit source tags.

---

## ADR 007: Stateless JWT Authentication with Argon2id Password Hashing

### Context
Multi-user enterprise access requires secure authentication, password protection resistant to GPU-accelerated cracking, and stateless API authorization suitable for horizontal scaling and decoupled frontends.

### Decision
- Store user credentials with **Argon2id** password hashing via `pwdlib`.
- Issue HMAC-SHA256 **JWT access tokens** with standard claims (`sub`, `iss`, `iat`, `exp`) and 30-minute validity.
- FastAPI dependency `get_current_user_id` extracts and validates the Bearer token and verifies the user's active status on every protected API call.

### Consequences
- **Positive:** Modern industry-standard cryptographic protection, stateless verification, zero session database lookups per request once validated.
- **Negative:** Token revocation before expiry requires either short TTLs (implemented: 30 mins) or an explicit denylist.
