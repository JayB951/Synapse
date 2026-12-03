"""Shared per-run circuit breaker for exhausted Gemini free-tier quota."""
import os
from pathlib import Path

def flag_path():
    return Path(os.getenv("WORLD_SHARDS_GEMINI_QUOTA_FLAG", ".world-shards-gemini-quota-exhausted"))

def quota_exhausted():
    return flag_path().is_file()

def mark_quota_exhausted(reason="Gemini daily quota exhausted"):
    path = flag_path()
    path.write_text(str(reason)[:1000], encoding="utf-8")
