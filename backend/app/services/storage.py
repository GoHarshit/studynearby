import os
import uuid
from pathlib import Path

from fastapi import UploadFile, HTTPException


BASE_DIR = Path(__file__).resolve().parents[2]

UPLOAD_DIR = BASE_DIR / "data" / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 10 * 1024 * 1024

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".docx"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def validate_private_upload(file: UploadFile):
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="Unsupported file type")

    file_size = file.file.seek(0, 2)
    file.file.seek(0)

    if not 0 < file_size <= MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400, detail="File must be between 1 byte and 10 MB"
        )

    return file_size


def upload_private_file(file: UploadFile, user_id: str):
    original_name = Path(file.filename or "file").name

    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file format.")

    file_id = uuid.uuid4().hex

    stored_name = f"{file_id}{extension}"

    user_folder = UPLOAD_DIR / user_id

    user_folder.mkdir(parents=True, exist_ok=True)

    destination = user_folder / stored_name

    total_size = 0

    try:
        with destination.open("wb") as output:
            while True:
                chunk = file.file.read(1024 * 1024)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413, detail="File size cannot exceed 10 MB."
                    )

                output.write(chunk)

        return {
            "file_id": file_id,
            "original_name": original_name,
            "stored_name": stored_name,
            "storage_path": str(destination),
            "size": total_size,
            "content_type": file.content_type,
            "uploaded_by": user_id,
        }

    except Exception:
        if destination.exists():
            destination.unlink()
        raise


def delete_private_file(storage_path: str):
    path = Path(storage_path).resolve()

    try:
        path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid storage path.")

    if path.exists() and path.is_file():
        path.unlink()

    return True


def get_private_file_path(storage_path: str):
    path = Path(storage_path).resolve()

    try:
        path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="File not found.")

    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found.")

    return path
