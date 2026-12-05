from pathlib import Path
from app.config import get_settings


def get_storage_subdir(subdir: str) -> Path:
    """Ensure and return a storage subdirectory (uploads, reports, images, exports)."""
    settings = get_settings()
    path = Path(settings.storage_dir).resolve() / subdir
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_storage_path(relative_or_abs: str) -> Path:
    """Safely resolve a stored output/upload file path inside storage_dir."""
    settings = get_settings()
    base = Path(settings.storage_dir).resolve()
    candidate = Path(relative_or_abs)
    if not candidate.is_absolute():
        candidate = (base / candidate).resolve()
    else:
        candidate = candidate.resolve()

    if base not in candidate.parents and candidate != base:
        raise ValueError("Access outside storage directory is forbidden")
    return candidate
