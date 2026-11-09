import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from backend.api.database import get_db
from backend.api.models.vitya import Task, User
from backend.api.schemas.vitya import TaskCreate, TaskUpdate, TaskResponse
from backend.api.auth import token_required

logger = logging.getLogger(__name__)
router = APIRouter()


# ---------------------------
# GET ALL TASKS
# ---------------------------
@router.get("", response_model=List[TaskResponse])
def get_tasks(
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    return (
        db.query(Task)
        .filter(Task.user_id == current_user.id)
        .order_by(Task.id.desc())
        .all()
    )


# ---------------------------
# CREATE TASK
# ---------------------------
@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    task: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    title = task.title.strip()

    if not title:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Task title cannot be empty",
        )

    new_task = Task(title=title, user_id=current_user.id)

    try:
        db.add(new_task)
        db.commit()
        db.refresh(new_task)
    except Exception as exc:
        db.rollback()
        logger.exception("Database error while creating task: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save task due to a database error. Transaction rolled back.",
        ) from exc

    try:
        from backend.api.services.notification_service import create_notification
        create_notification(
            db=db,
            user_id=current_user.id,
            type="task_reminder",
            title="New Task Created ⏰",
            body=f"Task '{title}' has been added to your workspace.",
            data={"url": "/apps/tasks", "task_id": new_task.id},
            category="reminders",
        )
    except Exception as notif_err:
        logger.warning("Failed to create reminder notification for task %s: %s", new_task.id, notif_err)

    return new_task


# ---------------------------
# UPDATE TASK (Partial Update Supported)
# ---------------------------
@router.put("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    task_data: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_id, Task.user_id == current_user.id)
        .first()
    )

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found",
        )

    update_data = task_data.model_dump(exclude_unset=True)

    if "title" in update_data:
        title = update_data["title"].strip()
        if not title:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Task title cannot be empty",
            )
        task.title = title

    try:
        db.commit()
        db.refresh(task)
        return task
    except Exception as exc:
        db.rollback()
        logger.exception("Database error while updating task %s: %s", task_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update task due to a database error. Transaction rolled back.",
        ) from exc


# ---------------------------
# DELETE TASK
# ---------------------------
@router.delete("/{task_id}", status_code=status.HTTP_200_OK)
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(token_required),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_id, Task.user_id == current_user.id)
        .first()
    )

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found",
        )

    try:
        db.delete(task)
        db.commit()
        return {"message": "Task deleted successfully"}
    except Exception as exc:
        db.rollback()
        logger.exception("Database error while deleting task %s: %s", task_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete task due to a database error. Transaction rolled back.",
        ) from exc
