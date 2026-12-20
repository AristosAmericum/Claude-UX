from pathlib import Path


class AudioError(Exception):
    pass


def resolve_cache_path(uri: str, cache_dir: Path) -> Path:
    filename = uri.rstrip("/").split("/")[-1]
    path = cache_dir / filename
    if not path.exists():
        raise AudioError(f"Audio file not found in cache: {path}")
    return path
