import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from backend.api.database import get_db
from backend.api.models.vitya import Note, User
from backend.api.schemas.vitya import NoteCreate, NoteUpdate, NoteResponse
from backend.api.auth import token_required

logger = logging.getLogger(__name__)
router = APIRouter()


# ---------------------------
# GET ALL NOTES
# ---------------------------
@router.get("", response_model=List[NoteResponse])
def get_notes(
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    return (
        db.query(Note)
        .filter(Note.user_id == current_user.id)
        .order_by(Note.id.desc())
        .all()
    )


# ---------------------------
# CREATE NOTE
# ---------------------------
@router.post("", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_note(
    note: NoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    content = note.content.strip()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Note content cannot be empty",
        )

    new_note = Note(content=content, user_id=current_user.id)

    try:
        db.add(new_note)
        db.commit()
        db.refresh(new_note)
        return new_note
    except Exception as exc:
        db.rollback()
        logger.exception("Database error while creating note: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save note due to a database error. Transaction rolled back.",
        ) from exc


# ---------------------------
# UPDATE NOTE
# ---------------------------
@router.put("/{note_id}", response_model=NoteResponse)
def update_note(
    note_id: int,
    note_data: NoteUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    note = (
        db.query(Note)
        .filter(Note.id == note_id, Note.user_id == current_user.id)
        .first()
    )

    if not note:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found",
        )

    update_data = note_data.model_dump(exclude_unset=True)

    if "content" in update_data:
        content = update_data["content"].strip()
        if not content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Note content cannot be empty",
            )
        note.content = content

    try:
        db.commit()
        db.refresh(note)
        return note
    except Exception as exc:
        db.rollback()
        logger.exception("Database error while updating note %s: %s", note_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update note due to a database error. Transaction rolled back.",
        ) from exc


# ---------------------------
# DELETE NOTE
# ---------------------------
@router.delete("/{note_id}", status_code=status.HTTP_200_OK)
def delete_note(
    note_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    note = (
        db.query(Note)
        .filter(Note.id == note_id, Note.user_id == current_user.id)
        .first()
    )

    if not note:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found",
        )

    try:
        db.delete(note)
        db.commit()
        return {"message": "Note deleted successfully"}
    except Exception as exc:
        db.rollback()
        logger.exception("Database error while deleting note %s: %s", note_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete note due to a database error. Transaction rolled back.",
        ) from exc
