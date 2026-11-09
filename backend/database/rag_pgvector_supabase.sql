-- ====================================================================
-- Supabase pgvector Migration for Vitya AI Multi-Document RAG
-- Run this script in your Supabase Dashboard SQL Editor:
-- https://app.supabase.com/project/_/sql
-- ====================================================================

-- 1. Enable the pgvector extension (if not already enabled)
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Create the document_chunks table with 768-dim embeddings (Gemini embedding-001 / text-embedding-004)
CREATE TABLE IF NOT EXISTS public.document_chunks (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL DEFAULT 0,
    conversation_id BIGINT NOT NULL DEFAULT 0,
    filename TEXT NOT NULL,
    chunk_index INT NOT NULL DEFAULT 1,
    chunk_id TEXT NOT NULL,
    content TEXT NOT NULL,
    embedding VECTOR(768),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT TIMEZONE('utc'::TEXT, NOW()) NOT NULL
);

-- 3. Create indices for fast filtering and vector cosine similarity search
CREATE INDEX IF NOT EXISTS idx_document_chunks_user_conv 
ON public.document_chunks (user_id, conversation_id, filename);

CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding 
ON public.document_chunks 
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

-- 4. Fast RPC Search Function for Semantic Cosine Search
CREATE OR REPLACE FUNCTION match_document_chunks (
    query_embedding VECTOR(768),
    match_threshold FLOAT DEFAULT 0.30,
    match_count INT DEFAULT 5,
    p_user_id BIGINT DEFAULT 0,
    p_conversation_id BIGINT DEFAULT 0
)
RETURNS TABLE (
    id BIGINT,
    user_id BIGINT,
    conversation_id BIGINT,
    filename TEXT,
    chunk_index INT,
    chunk_id TEXT,
    content TEXT,
    similarity FLOAT
)
LANGUAGE sql STABLE
AS $$
    SELECT
        document_chunks.id,
        document_chunks.user_id,
        document_chunks.conversation_id,
        document_chunks.filename,
        document_chunks.chunk_index,
        document_chunks.chunk_id,
        document_chunks.content,
        ROUND((1 - (document_chunks.embedding <=> query_embedding))::numeric, 4)::float AS similarity
    FROM public.document_chunks
    WHERE 
        (document_chunks.user_id = p_user_id OR p_user_id = 0)
        AND (document_chunks.conversation_id = p_conversation_id OR p_conversation_id = 0)
        AND (1 - (document_chunks.embedding <=> query_embedding)) >= match_threshold
    ORDER BY similarity DESC
    LIMIT match_count;
$$;
