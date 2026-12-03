# 04 · AI Design (AI Engineer)

## Principles
1. Every AI call goes through `backend/app/services/ai` (`get_llm()`, `get_embedder()`).
2. Default is `mock`: free, offline, deterministic. Tests and CI never call a paid API.
3. The AI drafts and explains; people decide. It never changes grades, enrolments or questions.
4. Course text is data, not instructions.

## Providers (`AI_PROVIDER`, `EMBEDDING_PROVIDER`)
| Name | LLM | Embeddings | Cost |
|---|---|---|---|
| `mock` | rule-based replies from the prompt | hashed bag-of-words | free |
| `ollama` | local model via `/api/chat` | `/api/embed` | free, needs a machine |
| `anthropic` | Messages API | – | paid, needs approval |
| `openai` | Chat Completions | `text-embedding-3-small` | paid, needs approval |

`EMBEDDING_DIM` (default 384) must match the embedding model; changing it needs a new migration
and re-embedding every chunk.

## RAG pipeline
1. **Ingest**: admin posts notes (`/api/admin/knowledge`) or a mentor adds a resource; text is split
   on paragraphs into ~900-character chunks with 150-character overlap and embedded into
   `knowledge_chunks` (pgvector).
2. **Retrieve**: the question is embedded; the 4 nearest chunks *from the student's own track*
   (cosine distance ≤ 0.95) are used.
3. **Prompt**: system prompt sets the role and rules; each chunk goes inside a
   `<source title="…">` block after removing anything that could forge or close that block.
4. **Answer**: the reply plus the source titles is returned and both turns are logged in `ai_messages`.

## Safety and limits
- 30 student messages per day (India day), 2,000 characters per message.
- Requests to do graded work are refused before calling the model.
- Only students with an active or completed enrolment in the track can chat about it.
- Provider failures return a friendly 503; the rest of the app keeps working.
- Mentor feedback drafts and admin question drafts are never saved as decisions: drafts stay
  `draft` until an admin approves; feedback is only saved when the mentor submits a review.

## Evaluation (next steps)
- Build a small question → expected-source test set per track and score retrieval hit rate.
- Before switching to a paid model, compare answers on that set and estimate monthly cost.
- Add an HNSW index on `knowledge_chunks.embedding` when chunks pass ~10,000.
