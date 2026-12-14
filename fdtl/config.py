"""Settings, read from the environment (and an optional .env file in the project folder)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Read KEY=VALUE lines into os.environ without overriding what is already set."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ.get("FDTL_DATABASE_URL", "postgresql://fdtl:fdtl@127.0.0.1:5442/fdtl")
CORPUS_DIR = ROOT / "corpus"
SOURCES_FILE = CORPUS_DIR / "sources.yaml"
FILES_DIR = CORPUS_DIR / "files"
TRACES_DIR = ROOT / "traces"
MODEL_CACHE = Path(os.environ.get("FDTL_MODEL_CACHE", ROOT / ".models"))

EMBED_MODEL = os.environ.get("FDTL_EMBED_MODEL", "BAAI/bge-base-en-v1.5")
EMBED_DIM = 768
# BGE models expect this instruction in front of a search query (not in front of passages).
EMBED_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RERANK_MODEL = os.environ.get("FDTL_RERANK_MODEL", "jinaai/jina-reranker-v1-turbo-en")

ANSWER_MODEL = os.environ.get("FDTL_ANSWER_MODEL", "claude-haiku-5-5")
# "high" suits answers that must follow strict citation rules; Haiku's own default is "medium".
ANSWER_EFFORT = os.environ.get("FDTL_ANSWER_EFFORT", "high")

# How many candidates each search returns, and how many passages go to the model.
CANDIDATES = int(os.environ.get("FDTL_CANDIDATES", "30"))
PASSAGES_TO_MODEL = int(os.environ.get("FDTL_PASSAGES", "8"))

# A page with fewer characters than this in its text layer is treated as scanned and read with OCR.
OCR_MIN_CHARS = 60
