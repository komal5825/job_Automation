"""Local-first file storage for resumes (PRD 13.2). Swap for Supabase Storage later behind the same functions."""
from pathlib import Path
import uuid

from app.core.config import get_settings


def _root() -> Path:
    root = Path(get_settings().storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save(user_id: uuid.UUID, resume_id: uuid.UUID, file_type: str, data: bytes) -> str:
    rel = Path(str(user_id)) / f"{resume_id}.{file_type}"
    path = _root() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel.as_posix()


def save_file(user_id: uuid.UUID, name: str, data: bytes) -> str:
    rel = Path(str(user_id)) / "tailored" / name
    path = _root() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel.as_posix()


def path_for(rel: str) -> Path:
    root = _root()
    path = (root / rel).resolve()
    if root not in path.parents:
        raise ValueError("Invalid storage path")
    return path


def delete(rel: str) -> None:
    path_for(rel).unlink(missing_ok=True)
