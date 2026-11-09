from __future__ import annotations

import os
import re
import time
import uuid
import logging
import urllib.parse
from dataclasses import dataclass
from typing import Optional, Literal, Dict, Tuple, Any
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.chats.services.finance_client import finance_client
from backend.chats.utils.text_utils import extract_title
from backend.chats.utils.document_generators import (
    generate_csv_from_text,
    generate_doc_from_text,
    generate_pdf_from_text,
)
from backend.chats.utils.presentation_generators import generate_ppt_from_text
from backend.chats.utils.themes import detect_theme

logger = logging.getLogger(__name__)

FileType = Literal["csv", "docx", "pdf", "pptx", "unknown"]

FILE_COMMAND_TRIGGERS = [
    "/file", "/export", "/download", "/pdf", "/csv", "/docx", "/doc", "/pptx", "/ppt",
    "export", "download", "generate file", "make file", "create document",
    "save as", "export to", "download as", "send file", "file bhejo", "download karo",
    "pdf bana", "pdf bna", "pdf chahiye", "pdf do", "pdf generate",
    "pdf export", "pdf download", "pdf file", "iska pdf", "resume pdf", "cv pdf",
    "docx bana", "word file", "word document", "word me", "ppt bana", "slides bana",
    "make pdf", "create pdf", "give me pdf", "convert to pdf", "convert into pdf",
    "generate pdf", "export pdf", "download pdf", "save pdf"
]


@dataclass
class PromptIntent:
    file_type: FileType
    filename: str
    is_expense: bool = False
    is_income: bool = False
    theme: Optional[Dict] = None


def normalize_text(value: Optional[str]) -> str:
    return (value or "").strip().lower()


def make_safe_filename(title: str, default: str = "vitya_document") -> str:
    title = (title or "").strip()
    if not title:
        return default

    # Remove non-alphanumeric chars
    cleaned = re.sub(r"[^\w\s\-]", "", title)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_")
    return cleaned[:50] if cleaned else default


def extract_document_clean_title(text: str, default: str = "Document") -> str:
    """Extract clean title for document, ignoring conversational filler words."""
    t = (text or "").strip()
    # Check for Markdown heading
    h_match = re.search(r"^\s*#+\s+(.+)$", t, flags=re.MULTILINE)
    if h_match:
        cand = h_match.group(1).strip()
        cand = re.sub(r"[*_`]", "", cand)
        if len(cand) > 3 and not any(cand.lower().startswith(bad) for bad in ["arre", "hello", "hi", "output", "sure"]):
            return make_safe_filename(cand)

    # Check for common keywords
    low = t.lower()
    if "curriculum vitae" in low or "cv" in low:
        return "Professional_CV"
    if "resume" in low:
        return "Resume"
    if "financial" in low or "expense" in low:
        return "Financial_Report"

    raw = extract_title(text, None)
    clean = re.sub(r"^(arre|hello|hi|yes|sure|okay|outputsdocuments)\w*\s*", "", raw, flags=re.IGNORECASE).strip()
    return make_safe_filename(clean) if len(clean) > 3 else default


def has_file_intent(msg: str) -> bool:
    """
    Check if message expresses an explicit intent to export/download a file (PDF, DOCX, CSV, PPTX).
    Questions inquiring about document content ('is pdf me kya hai', 'explain pdf', 'pdf me kya likha hai')
    are RAG inquiries and MUST return False so they are answered by the Q&A pipeline.
    """
    t = normalize_text(msg)
    if not t:
        return False
    if t.startswith("/"):
        return any(t.startswith(cmd) for cmd in ["/file", "/export", "/download", "/pdf", "/csv", "/docx", "/doc", "/pptx", "/ppt"])

    # Explicit inquiry phrases that ask what is inside the document or how-to
    how_to_or_inquiry = [
        "kya hai", "kya h", "kya likha", "what is", "what does", "explain", 
        "samjhao", "padho", "read this", "read it", "details batao", "kya kehta", "kaise hai",
        "kaise banaye", "kaise banate", "how to", "kaise banega"
    ]
    if any(q in t for q in how_to_or_inquiry):
        return False

    file_keywords = ["pdf", "doc", "docx", "word", "csv", "excel", "ppt", "pptx", "file", "document", "resume", "cv"]
    has_file_word = any(re.search(rf"\b{re.escape(w)}\b", t) for w in file_keywords)

    gen_verbs = [
        "bana", "bna", "banao", "bnao", "banaye", "generate", "create", "make",
        "export", "download", "save as", "convert", "chahiye",
        "dedo", "de do", "dena", "bhejo", "ready", "taiyar", "tayyar"
    ]
    has_action = any(re.search(rf"\b{re.escape(v)}\b", t) or v in t for v in gen_verbs)

    return bool(has_file_word and has_action)


def is_generative_file_request(msg: str) -> bool:
    """
    Returns True if user asks for newly generated creative content from scratch
    rather than exporting existing context or an uploaded document.
    """
    t = normalize_text(msg)
    creative_words = ["write an essay", "create a story", "compose", "par likho", "topic par"]
    return any(w in t for w in creative_words) and len(t) > 60


def detect_file_type(msg: str) -> FileType:
    t = normalize_text(msg)

    if re.search(r"\b(pptx|ppt|powerpoint|slides|presentation|deck)\b", t):
        return "pptx"

    if re.search(r"\b(csv|excel|spreadsheet|sheet|xlsx)\b", t):
        return "csv"

    if re.search(r"\b(docx|word\s+doc|word\s+file|word\s+document)\b", t) or re.search(r"\bdoc\b", t):
        return "docx"

    if re.search(r"\b(pdf|portable document)\b", t) or "pdf" in t:
        return "pdf"

    return "unknown"


def detect_special_type(msg: str) -> Tuple[bool, bool]:
    t = normalize_text(msg)
    is_expense = bool(re.search(r"\b(expense|expenses|kharcha|spending|spends)\b", t))
    is_income = bool(re.search(r"\b(income|incomes|salary|aamdani|kamai|earnings)\b", t))
    return is_expense, is_income


def build_intent(msg: str, user_message: Optional[str]) -> PromptIntent:
    msg_norm = normalize_text(msg)
    filename = extract_document_clean_title(user_message or "", default="Document")

    file_type = detect_file_type(msg_norm)
    is_expense, is_income = detect_special_type(msg_norm)
    theme = detect_theme(user_message or "")

    return PromptIntent(
        file_type=file_type,
        filename=filename,
        is_expense=is_expense,
        is_income=is_income,
        theme=theme,
    )


def make_download_response(file_obj, media_type: str, filename: str) -> StreamingResponse:
    return StreamingResponse(
        file_obj,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def clean_html_to_markdown(raw_html: str) -> str:
    """Clean raw HTML string or data URL into structured markdown for PDF generator."""
    if "data:text/html" in raw_html:
        match = re.search(r"data:text/html[^,\s]*,([^\s\)]+)", raw_html)
        if match:
            raw_html = urllib.parse.unquote(match.group(1))

    clean = re.sub(r"<style.*?</style>", "", raw_html, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<head.*?</head>", "", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<h1[^>]*>(.*?)</h1>", r"# \1\n", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<h2[^>]*>(.*?)</h2>", r"\n## \1\n", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<h3[^>]*>(.*?)</h3>", r"\n### \1\n", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<li[^>]*>(.*?)</li>", r"- \1\n", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<p[^>]*>(.*?)</p>", r"\1\n", clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<br\s*/?>", r"\n", clean, flags=re.IGNORECASE)
    clean = re.sub(r"<[^>]+>", "", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean


def handle_file_request(
    msg: str,
    user_message: str,
    current_user: Any,
    force: bool = False,
    db: Optional[Session] = None,
    conversation_id: Optional[int] = None,
    as_stream: bool = False,
) -> Any:
    """
    Handles export and document generation requests (CSV, DOCX, PDF, PPTX).
    1. If user query refers to preceding content ('Iska PDF bana do'), extracts previous assistant message.
    2. Generates file and saves to /outputs/documents for reliable in-chat 1-click download.
    3. Returns structured download card or StreamingResponse depending on context.
    """
    if not force and not has_file_intent(msg):
        return None

    intent = build_intent(msg, user_message)

    if intent.file_type == "unknown":
        if force or "pdf" in normalize_text(msg):
            intent.file_type = "pdf"
        else:
            return None

    # Determine effective document text
    effective_text = (user_message or "").strip()

    # If the user query is a command (e.g. "Iska pdf bana do", "make a pdf of this", "download pdf"),
    # pull the content from the latest assistant message in the conversation!
    is_reference_query = (
        len(effective_text) < 160
        or any(w in normalize_text(msg) for w in ["is", "iska", "iske", "ye", "this", "above", "preceding", "cv", "resume", "report", "same", "pichla", "updated"])
    )
    if is_reference_query and db and conversation_id:
        try:
            from backend.api.models.vitya import ChatMessage
            prev_msg = (
                db.query(ChatMessage)
                .filter(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.role == "assistant",
                )
                .order_by(ChatMessage.id.desc())
                .first()
            )
            if prev_msg and prev_msg.content:
                cleaned_prev = prev_msg.content.strip()
                if cleaned_prev.startswith("{") and cleaned_prev.endswith("}"):
                    try:
                        import json
                        d = json.loads(cleaned_prev)
                        cleaned_prev = d.get("content") or d.get("reply") or d.get("text") or cleaned_prev
                    except Exception:
                        pass
                if len(cleaned_prev) > 40:
                    effective_text = cleaned_prev
                    intent.filename = extract_document_clean_title(effective_text, default="Document")
        except Exception as e:
            logger.warning("Error fetching previous message for file generation: %s", e)

    # Strip conversational chat prefixes ('Maine aapke updated resume ko...', 'Aap copy karke paste karein...')
    doc_match = re.search(r"(?:---\s*\n+)?(#{1,4}\s+\**[A-Za-z\s]{3,}\**.*)", effective_text, flags=re.DOTALL)
    if doc_match and len(doc_match.group(1).strip()) > 80:
        effective_text = doc_match.group(1).strip()

    # Clean any HTML or data:text/html tags if present in document text
    if "<html" in effective_text.lower() or "data:text/html" in effective_text:
        effective_text = clean_html_to_markdown(effective_text)

    # 1. CSV / Excel Export
    if intent.file_type == "csv":
        if intent.is_expense:
            return finance_client.export_csv("expense", current_user)
        if intent.is_income:
            return finance_client.export_csv("income", current_user)

        file_obj = generate_csv_from_text(effective_text, user_title=intent.filename)
        media_type = "text/csv"

    # 2. DOCX Word Document
    elif intent.file_type == "docx":
        file_obj = generate_doc_from_text(effective_text, user_title=intent.filename)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    # 3. PDF Document
    elif intent.file_type == "pdf":
        file_obj = generate_pdf_from_text(effective_text, user_title=intent.filename)
        media_type = "application/pdf"

    # 4. PPTX Presentation Slides
    elif intent.file_type == "pptx":
        file_obj = generate_ppt_from_text(effective_text, user_title=intent.filename)
        media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    else:
        return None

    if as_stream:
        return make_download_response(file_obj, media_type, f"{intent.filename}.{intent.file_type}")

    # Save to outputs/documents for permanent, reliable one-click download
    root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    output_dir = os.path.join(root_dir, "outputs", "documents")
    os.makedirs(output_dir, exist_ok=True)

    timestamp = int(time.time())
    unique_suffix = f"{timestamp}_{uuid.uuid4().hex[:6]}"
    disk_filename = f"{intent.filename}_{unique_suffix}.{intent.file_type}"
    target_path = os.path.join(output_dir, disk_filename)

    with open(target_path, "wb") as f:
        f.write(file_obj.getvalue() if hasattr(file_obj, "getvalue") else file_obj.read())

    download_url = f"/outputs/documents/{disk_filename}"
    display_title = intent.filename.replace("_", " ").title()
    type_upper = intent.file_type.upper()

    return {
        "type": "download_link",
        "fileType": intent.file_type,
        "title": f"{display_title} ({type_upper})",
        "fileName": f"{intent.filename}.{intent.file_type}",
        "content": download_url,
        "download_url": download_url,
        "text": f"✅ Aapka **{display_title}** successfully **{type_upper}** format mein generate ho gaya hai!\n\nNeeche diye gaye button par click karke direct download karein.",
    }
