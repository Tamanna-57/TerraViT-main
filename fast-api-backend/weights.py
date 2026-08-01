"""Resolve the TerraViT checkpoint, downloading it on first use if needed.

The checkpoint is ~348 MiB, so it is not committed to git (see .gitignore).
On Render the container filesystem is ephemeral, so the file is fetched on the
first cold start unless a persistent disk is mounted at WEIGHTS_DIR.

Two sources are supported, checked in order:
  1. HF_WEIGHTS_REPO / HF_WEIGHTS_FILENAME  -> Hugging Face Hub model repo
  2. WEIGHTS_URL                            -> any direct HTTPS URL

Hugging Face file hosting is independent of Spaces compute, so a model repo
still serves downloads even while a Space is paused on quota.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import httpx


def _download_url(url: str, dest: Path) -> None:
    """Stream a URL to dest, writing via a temp file so partial downloads
    never leave a truncated checkpoint behind."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), suffix=".part")
    os.close(fd)
    tmp = Path(tmp_name)

    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=300.0) as resp:
            resp.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                    fh.write(chunk)
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink()


def _download_from_hub(repo_id: str, filename: str, dest: Path) -> None:
    from huggingface_hub import hf_hub_download

    cached = hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        token=os.getenv("HF_TOKEN") or None,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Copy out of the HF cache so the cache dir can be evicted independently.
    shutil.copyfile(cached, dest)


def ensure_weights(path: str) -> str:
    """Return a path to the checkpoint, fetching it if not already present."""
    dest = Path(path)
    if dest.exists():
        return str(dest)

    repo_id = os.getenv("HF_WEIGHTS_REPO")
    filename = os.getenv("HF_WEIGHTS_FILENAME", dest.name)
    url = os.getenv("WEIGHTS_URL")

    if repo_id:
        _download_from_hub(repo_id, filename, dest)
    elif url:
        _download_url(url, dest)
    else:
        raise RuntimeError(
            f"Model weights not found at '{dest}' and no download source configured. "
            "Set HF_WEIGHTS_REPO (plus HF_WEIGHTS_FILENAME) or WEIGHTS_URL."
        )

    return str(dest)
