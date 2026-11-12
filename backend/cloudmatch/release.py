"""Identify the code actually serving requests, independently of mutable image tags."""
import hashlib
from pathlib import Path


def backend_digest(directory=None):
    root = Path(directory) if directory else Path(__file__).parent
    digest = hashlib.sha256()
    for path in sorted(root.glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()
