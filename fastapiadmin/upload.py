import os
import uuid
from pathlib import Path

from starlette.datastructures import UploadFile


async def save_upload(file: UploadFile, upload_dir: str, base_path: str = "uploads") -> str:
    full_dir = Path(base_path) / upload_dir
    full_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename).suffix if file.filename else ""
    unique_name = f"{uuid.uuid4().hex}{ext}"
    file_path = full_dir / unique_name

    content = await file.read()
    with open(file_path, "wb") as f:
        f.write(content)

    return str(file_path)


def delete_file(file_path: str) -> bool:
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
            return True
    except OSError:
        pass
    return False
