from __future__ import annotations

import io
import re
import csv
import json
import sqlite3
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import numpy as np

from backend.api.services.gemini_service import get_gemini_client

logger = logging.getLogger(__name__)

# Constants
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768
DEFAULT_SIMILARITY_THRESHOLD = 0.28
SQLITE_DB_PATH = Path("instance") / "rag_storage.db"


# ====================================================================
# 1. Document Parsers
# ====================================================================

def parse_txt(file_bytes: bytes) -> str:
    """Parse TXT or Markdown file content."""
    try:
        return file_bytes.decode("utf-8")
    except Exception:
        try:
            return file_bytes.decode("latin-1")
        except Exception:
            return file_bytes.decode("utf-8", errors="ignore")


def parse_csv(file_bytes: bytes) -> str:
    """Parse CSV file content into readable structured rows."""
    text_content = parse_txt(file_bytes)
    lines = text_content.splitlines()
    if not lines:
        return ""

    reader = csv.reader(lines)
    output_lines = []
    headers = []

    for idx, row in enumerate(reader):
        if not row or not any(row):
            continue
        if idx == 0:
            headers = [h.strip() for h in row]
            output_lines.append(f"CSV Headers: {', '.join(headers)}")
        else:
            if headers:
                row_str = "; ".join(f"{h}: {val.strip()}" for h, val in zip(headers, row) if val.strip())
            else:
                row_str = ", ".join(val.strip() for val in row if val.strip())
            output_lines.append(f"Row {idx}: {row_str}")

    return "\n".join(output_lines)


def parse_pdf(file_bytes: bytes) -> str:
    """Parse PDF document text using pypdf or PyPDF2."""
    text_parts = []

    # Attempt 1: pypdf
    try:
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
        for page_num, page in enumerate(reader.pages, 1):
            t = page.extract_text() or ""
            if t.strip():
                text_parts.append(f"[Page {page_num}]\n{t.strip()}")
        if text_parts:
            return "\n\n".join(text_parts)
    except Exception as exc:
        logger.debug("pypdf extraction failed: %s", exc)

    # Attempt 2: PyPDF2
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(io.BytesIO(file_bytes))
        for page_num, page in enumerate(reader.pages, 1):
            t = page.extract_text() or ""
            if t.strip():
                text_parts.append(f"[Page {page_num}]\n{t.strip()}")
        if text_parts:
            return "\n\n".join(text_parts)
    except Exception as exc:
        logger.debug("PyPDF2 extraction failed: %s", exc)

    return parse_txt(file_bytes)


def parse_docx(file_bytes: bytes) -> str:
    """Parse DOCX Word document text extracting paragraphs and tables."""
    try:
        import docx
        doc = docx.Document(io.BytesIO(file_bytes))
        parts = []
        for p in doc.paragraphs:
            text = p.text.strip()
            if text:
                parts.append(text)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts)
    except Exception as exc:
        logger.warning("DOCX parsing error: %s", exc)
        return parse_txt(file_bytes)


def extract_document_text(filename: str, file_bytes: bytes) -> str:
    """Detect file extension and extract text content."""
    fn_lower = filename.lower()
    if fn_lower.endswith(".pdf"):
        return parse_pdf(file_bytes)
    elif fn_lower.endswith(".csv"):
        return parse_csv(file_bytes)
    elif fn_lower.endswith((".docx", ".doc")):
        return parse_docx(file_bytes)
    else:
        return parse_txt(file_bytes)


# ====================================================================
# 2. Tokenization & Chunking
# ====================================================================

def tokenize(text: str) -> Set[str]:
    """Tokenize string into lowercase alphanumeric keyword set."""
    words = re.findall(r"\w+", (text or "").lower())
    stopwords = {
        "the", "a", "an", "is", "are", "was", "were", "in", "on", "at", 
        "to", "for", "of", "and", "or", "it", "this", "that", "with", "as", "by"
    }
    return {w for w in words if len(w) > 1 and w not in stopwords}


def chunk_text(text: str, filename: str, chunk_size: int = 700, overlap: int = 120) -> List[Dict[str, Any]]:
    """Chunk document text into overlapping segments with metadata."""
    text = (text or "").strip()
    if not text:
        return []

    chunks = []
    start = 0
    chunk_idx = 1

    while start < len(text):
        end = min(start + chunk_size, len(text))

        if end < len(text):
            sentence_end = max(text.rfind(". ", start, end), text.rfind("\n", start, end))
            if sentence_end > start + 200:
                end = sentence_end + 1

        segment = text[start:end].strip()
        if segment:
            chunks.append({
                "chunk_id": f"{filename}_chunk_{chunk_idx}",
                "filename": filename,
                "chunk_index": chunk_idx,
                "text": segment,
                "tokens": tokenize(segment),
            })
            chunk_idx += 1

        if end >= len(text):
            break

        start = max(start + 1, end - overlap)

    return chunks


# ====================================================================
# 3. Gemini Embeddings Generator
# ====================================================================

def generate_embeddings_batch(texts: List[str]) -> List[List[float]]:
    """
    Generate dense 768-dimensional embeddings via Gemini API.
    Falls back gracefully to zero vectors if API is unreachable.
    """
    if not texts:
        return []

    client = get_gemini_client()
    if not client:
        logger.warning("Gemini client unavailable for embeddings; fallback to zero-vectors")
        return [[0.0] * EMBEDDING_DIM for _ in texts]

    from google.genai import types

    results: List[List[float]] = []
    batch_size = 16

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        try:
            resp = client.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=batch,
                config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
            )
            if resp and resp.embeddings:
                for emb in resp.embeddings:
                    results.append(list(emb.values))
            else:
                for _ in batch:
                    results.append([0.0] * EMBEDDING_DIM)
        except Exception as exc:
            logger.warning("Gemini batch embedding error: %s. Using individual fallback.", exc)
            for item in batch:
                try:
                    single_resp = client.models.embed_content(
                        model=EMBEDDING_MODEL,
                        contents=item,
                        config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
                    )
                    if single_resp and single_resp.embeddings:
                        results.append(list(single_resp.embeddings[0].values))
                    else:
                        results.append([0.0] * EMBEDDING_DIM)
                except Exception:
                    results.append([0.0] * EMBEDDING_DIM)

    return results


def generate_single_embedding(text: str) -> List[float]:
    """Generate dense embedding for a single text query."""
    embeddings = generate_embeddings_batch([text])
    return embeddings[0] if embeddings else [0.0] * EMBEDDING_DIM


# ====================================================================
# 4. Hybrid Search Math
# ====================================================================

def compute_cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    """Compute cosine similarity between two float vectors."""
    a = np.array(vec1, dtype=np.float32)
    b = np.array(vec2, dtype=np.float32)
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


# ====================================================================
# 5. Hybrid Persistent RAG Store (Supabase + Local SQLite + In-Memory)
# ====================================================================

class RAGStore:
    """
    Production Hybrid Vector RAG Store:
    1. In-memory indexing for sub-millisecond retrieval
    2. Local SQLite persistence (resilient against server restart & reloads)
    3. Supabase pgvector cloud sync (when credentials configured)
    """

    def __init__(self, db_path: Path = SQLITE_DB_PATH) -> None:
        self.db_path = db_path
        self._store: Dict[tuple[int, int], List[Dict[str, Any]]] = {}
        self._doc_meta: Dict[tuple[int, int], List[Dict[str, Any]]] = {}
        self._init_sqlite()
        self._load_from_sqlite()

    def _get_key(self, conversation_id: Optional[int], user_id: Optional[int] = None) -> tuple[int, int]:
        return (user_id or 0, conversation_id or 0)

    def _init_sqlite(self) -> None:
        """Initialize local SQLite persistence tables."""
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS rag_documents (
                        user_id INTEGER NOT NULL,
                        conversation_id INTEGER NOT NULL,
                        filename TEXT NOT NULL,
                        chunk_count INTEGER NOT NULL,
                        char_count INTEGER NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (user_id, conversation_id, filename)
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS rag_chunks (
                        chunk_id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        conversation_id INTEGER NOT NULL,
                        filename TEXT NOT NULL,
                        chunk_index INTEGER NOT NULL,
                        text TEXT NOT NULL,
                        tokens_json TEXT,
                        embedding_json TEXT
                    )
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_rag_chunks_scope 
                    ON rag_chunks (user_id, conversation_id, filename)
                """)
                conn.commit()
        except Exception as exc:
            logger.warning("Failed to initialize SQLite RAG store: %s", exc)

    def _load_from_sqlite(self) -> None:
        """Load stored chunks and metadata into memory on startup."""
        if not self.db_path.exists():
            return

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT user_id, conversation_id, filename, chunk_count, char_count FROM rag_documents")
                for u_id, c_id, fn, c_count, ch_count in cursor.fetchall():
                    key = (u_id, c_id)
                    if key not in self._doc_meta:
                        self._doc_meta[key] = []
                    self._doc_meta[key].append({
                        "filename": fn,
                        "chunk_count": c_count,
                        "char_count": ch_count,
                    })

                cursor.execute("SELECT chunk_id, user_id, conversation_id, filename, chunk_index, text, tokens_json, embedding_json FROM rag_chunks")
                for chunk_id, u_id, c_id, fn, idx, text, tokens_json, emb_json in cursor.fetchall():
                    key = (u_id, c_id)
                    if key not in self._store:
                        self._store[key] = []
                    tokens = set(json.loads(tokens_json)) if tokens_json else tokenize(text)
                    embedding = json.loads(emb_json) if emb_json else []
                    self._store[key].append({
                        "chunk_id": chunk_id,
                        "filename": fn,
                        "chunk_index": idx,
                        "text": text,
                        "tokens": tokens,
                        "embedding": embedding,
                    })
            logger.info("Loaded %d conversation RAG scopes from persistent storage.", len(self._store))
        except Exception as exc:
            logger.warning("Failed to load chunks from SQLite: %s", exc)

    def _persist_document(self, user_id: int, conversation_id: int, doc_info: Dict[str, Any], chunks: List[Dict[str, Any]]) -> None:
        """Persist document metadata and chunks into SQLite."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO rag_documents (user_id, conversation_id, filename, chunk_count, char_count)
                    VALUES (?, ?, ?, ?, ?)
                """, (user_id, conversation_id, doc_info["filename"], doc_info["chunk_count"], doc_info["char_count"]))

                # Remove existing chunks for this file
                cursor.execute("""
                    DELETE FROM rag_chunks WHERE user_id = ? AND conversation_id = ? AND filename = ?
                """, (user_id, conversation_id, doc_info["filename"]))

                # Batch insert new chunks
                rows = [
                    (
                        c["chunk_id"],
                        user_id,
                        conversation_id,
                        c["filename"],
                        c["chunk_index"],
                        c["text"],
                        json.dumps(list(c["tokens"])),
                        json.dumps(c.get("embedding", [])),
                    )
                    for c in chunks
                ]
                cursor.executemany("""
                    INSERT INTO rag_chunks (chunk_id, user_id, conversation_id, filename, chunk_index, text, tokens_json, embedding_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, rows)
                conn.commit()
        except Exception as exc:
            logger.warning("Error persisting document chunks to SQLite: %s", exc)

    def _sync_to_supabase(self, user_id: int, conversation_id: int, filename: str, chunks: List[Dict[str, Any]]) -> None:
        """Sync chunks and embeddings to Supabase pgvector if configured."""
        try:
            from backend.api.supabase_client import get_supabase_client
            client = get_supabase_client()
            if not client:
                return

            try:
                client.table("document_chunks").delete().match({
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "filename": filename,
                }).execute()
            except Exception:
                pass

            records = [
                {
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "filename": filename,
                    "chunk_index": c["chunk_index"],
                    "chunk_id": c["chunk_id"],
                    "content": c["text"],
                    "embedding": c.get("embedding", []),
                }
                for c in chunks
            ]
            if records:
                client.table("document_chunks").insert(records).execute()
                logger.info("Successfully synced %d chunks to Supabase pgvector for '%s'", len(records), filename)
        except Exception as exc:
            logger.debug("Supabase pgvector sync skipped / not available: %s", exc)

    def _delete_from_supabase(self, user_id: int, conversation_id: int, filename: Optional[str] = None) -> None:
        """Delete document records from Supabase."""
        try:
            from backend.api.supabase_client import get_supabase_client
            client = get_supabase_client()
            if not client:
                return

            match_dict: Dict[str, Any] = {"user_id": user_id, "conversation_id": conversation_id}
            if filename:
                match_dict["filename"] = filename
            client.table("document_chunks").delete().match(match_dict).execute()
        except Exception:
            pass

    def index_document(
        self,
        conversation_id: int,
        filename: str,
        file_bytes: bytes,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Index a document: extract text, generate chunks & dense embeddings, persist to SQLite and Supabase."""
        u_id = user_id or 0
        c_id = conversation_id or 0
        key = (u_id, c_id)

        text = extract_document_text(filename, file_bytes)
        chunks = chunk_text(text, filename)

        # Generate dense Gemini embeddings in batches
        chunk_texts = [c["text"] for c in chunks]
        embeddings = generate_embeddings_batch(chunk_texts)
        for c, emb in zip(chunks, embeddings):
            c["embedding"] = emb

        if key not in self._store:
            self._store[key] = []
            self._doc_meta[key] = []

        # Remove previous chunks of the same filename if re-uploaded
        self._store[key] = [c for c in self._store[key] if c["filename"] != filename]
        self._doc_meta[key] = [d for d in self._doc_meta[key] if d["filename"] != filename]

        self._store[key].extend(chunks)
        doc_info = {
            "filename": filename,
            "chunk_count": len(chunks),
            "char_count": len(text),
        }
        self._doc_meta[key].append(doc_info)

        # Persist locally to SQLite
        self._persist_document(u_id, c_id, doc_info, chunks)

        # Cloud sync to Supabase pgvector
        self._sync_to_supabase(u_id, c_id, filename, chunks)

        logger.info(
            "Indexed document '%s' with %d chunks and %d-dim embeddings (User %s, Conv %s)",
            filename, len(chunks), EMBEDDING_DIM, u_id, c_id
        )
        return doc_info

    def get_documents(self, conversation_id: int, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        u_id = user_id or 0
        c_id = conversation_id or 0
        key = (u_id, c_id)
        docs = list(self._doc_meta.get(key, []))

        # Check conversation_id 0 if searching specific conversation
        if not docs and c_id != 0 and u_id:
            docs = list(self._doc_meta.get((u_id, 0), []))

        # If still empty, collect all active documents for this user
        if not docs and u_id:
            seen_files = set()
            for (uid_stored, _), doc_list in self._doc_meta.items():
                if uid_stored == u_id:
                    for d in doc_list:
                        if d["filename"] not in seen_files:
                            seen_files.add(d["filename"])
                            docs.append(d)
        return docs

    def delete_document(self, conversation_id: int, filename: str, user_id: Optional[int] = None) -> bool:
        """Delete a single document from in-memory, SQLite, and Supabase."""
        u_id = user_id or 0
        c_id = conversation_id or 0
        key = (u_id, c_id)

        if key in self._store:
            self._store[key] = [c for c in self._store[key] if c["filename"] != filename]
        if key in self._doc_meta:
            self._doc_meta[key] = [d for d in self._doc_meta[key] if d["filename"] != filename]

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("DELETE FROM rag_documents WHERE user_id = ? AND filename = ?", (u_id, filename))
                conn.execute("DELETE FROM rag_chunks WHERE user_id = ? AND filename = ?", (u_id, filename))
                conn.commit()
        except Exception as exc:
            logger.warning("Error deleting document from SQLite: %s", exc)

        self._delete_from_supabase(u_id, c_id, filename)
        return True

    def clear_documents(self, conversation_id: int, user_id: Optional[int] = None) -> bool:
        """Clear all uploaded documents for a conversation scope."""
        u_id = user_id or 0
        c_id = conversation_id or 0
        key = (u_id, c_id)

        if key in self._store:
            del self._store[key]
        if key in self._doc_meta:
            del self._doc_meta[key]

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("DELETE FROM rag_documents WHERE user_id = ? AND conversation_id = ?", (u_id, c_id))
                conn.execute("DELETE FROM rag_chunks WHERE user_id = ? AND conversation_id = ?", (u_id, c_id))
                conn.commit()
        except Exception as exc:
            logger.warning("Error clearing documents from SQLite: %s", exc)

        self._delete_from_supabase(u_id, c_id)
        return True

    def search(
        self,
        conversation_id: int,
        query: str,
        top_k: int = 4,
        user_id: Optional[int] = None,
        threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid Semantic Search:
        1. Combines Gemini dense embedding cosine similarity (70% weight) with keyword token overlap & boost.
        2. Automatically detects overview/summary queries (e.g. 'is pdf main kya hai') and supplies
           document intro/overview chunks if specific keywords are not mentioned.
        3. Scopes across user conversations so uploaded docs are never missed.
        """
        u_id = user_id or 0
        c_id = conversation_id or 0
        key = (u_id, c_id)

        chunks = list(self._store.get(key, []))
        if not chunks and c_id != 0 and u_id:
            chunks = list(self._store.get((u_id, 0), []))

        # Broaden search to all user chunks if active conversation scope has none
        if not chunks:
            seen_chunk_ids = set()
            for (uid_stored, _), stored_chunks in self._store.items():
                if u_id == 0 or uid_stored == u_id or uid_stored == 0:
                    for ch in stored_chunks:
                        if ch["chunk_id"] not in seen_chunk_ids:
                            seen_chunk_ids.add(ch["chunk_id"])
                            chunks.append(ch)

        if not chunks or not query.strip():
            return []

        q_lower = query.lower().strip()

        # Check for meta/overview queries (e.g. "is pdf main kya hai", "summarize", "kya likha hai")
        meta_triggers = [
            "pdf", "document", "doc", "file", "kya hai", "summary", "summarize",
            "overview", "explain", "batao", "what is in", "what does", "content",
            "topic", "about", "isme", "is mein", "is file"
        ]
        is_meta_query = any(trigger in q_lower for trigger in meta_triggers)

        # Check if query directly references any uploaded filename
        matching_filenames = set()
        for c in chunks:
            fn = c.get("filename", "").lower()
            fn_base = re.sub(r"\.[^.]+$", "", fn)
            if (fn and fn in q_lower) or (fn_base and fn_base in q_lower):
                matching_filenames.add(c.get("filename"))
                is_meta_query = True

        # Generate query dense vector and tokens
        query_embedding = generate_single_embedding(query)
        query_tokens = tokenize(query)
        query_has_vector = any(v != 0.0 for v in query_embedding)

        scored_chunks: List[tuple[float, Dict[str, Any]]] = []

        for c in chunks:
            chunk_embedding = c.get("embedding", [])
            chunk_has_vector = chunk_embedding and any(v != 0.0 for v in chunk_embedding)

            # 1. Dense Semantic Cosine Similarity
            cosine_score = 0.0
            if query_has_vector and chunk_has_vector:
                cosine_score = compute_cosine_similarity(query_embedding, chunk_embedding)

            # 2. Keyword Jaccard Overlap
            keyword_score = 0.0
            intersection = query_tokens.intersection(c.get("tokens", set()))
            if intersection:
                union_len = len(query_tokens) + len(c.get("tokens", set())) - len(intersection)
                keyword_score = len(intersection) / float(union_len + 1e-5)

            # 3. Exact phrase / keyword match boost
            substring_boost = 0.0
            chunk_lower = c["text"].lower()
            if query.lower().strip() in chunk_lower:
                substring_boost += 0.30
            else:
                for q_tok in query_tokens:
                    if q_tok in chunk_lower:
                        substring_boost += 0.05
            substring_boost = min(substring_boost, 0.35)

            # 4. Boost chunks from explicitly mentioned filename
            if c.get("filename") in matching_filenames:
                substring_boost += 0.25

            # 5. Weighted Hybrid Fusion
            if query_has_vector and chunk_has_vector:
                hybrid_score = (0.70 * cosine_score) + (0.30 * keyword_score) + substring_boost
            else:
                hybrid_score = keyword_score + substring_boost

            if hybrid_score >= threshold:
                c_with_score = dict(c)
                c_with_score["relevance_score"] = round(hybrid_score, 4)
                scored_chunks.append((hybrid_score, c_with_score))

        # Fallback for Overview / Summary / Meta Queries:
        # If specific keyword search yielded no chunks OR user specifically asked about the document itself:
        if (not scored_chunks or is_meta_query) and chunks:
            target_chunks = [c for c in chunks if c.get("filename") in matching_filenames] if matching_filenames else chunks
            # Sort by chunk_index so beginning of document (intro, executive summary) is prioritized
            sorted_by_index = sorted(target_chunks, key=lambda x: x.get("chunk_index", 1))

            existing_chunk_ids = {item[1]["chunk_id"] for item in scored_chunks}
            for c in sorted_by_index[:top_k]:
                if c["chunk_id"] not in existing_chunk_ids:
                    c_copy = dict(c)
                    c_copy["relevance_score"] = 0.60
                    scored_chunks.append((0.60, c_copy))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored_chunks[:top_k]]


# Global singleton instance
rag_store = RAGStore()


def format_rag_context(query: str, chunks: List[Dict[str, Any]]) -> str:
    """Format top retrieved document chunks into LLM prompt context."""
    if not chunks:
        return ""

    doc_names = list(dict.fromkeys(c['filename'] for c in chunks))
    lines = [
        f'=== MULTI-DOCUMENT RAG CONTEXT FOR USER QUESTION: "{query}" ===',
        f"The user has actively uploaded the following document(s): {', '.join(doc_names)}.",
        "CRITICAL INSTRUCTION: You MUST use the authoritative document passages below to directly answer the user's question.",
        "Do NOT tell the user they haven't uploaded a PDF or document, because their uploaded document content is provided right here:\n",
    ]

    for idx, c in enumerate(chunks, 1):
        rel = c.get("relevance_score")
        rel_str = f" (Confidence: {int(rel * 100)}%)" if rel is not None else ""
        lines.append(f"Passage {idx} [Document: {c['filename']}, Section {c.get('chunk_index', idx)}{rel_str}]")
        lines.append(f'"{c["text"]}"\n')

    return "\n".join(lines)
