"""Content-addressed, immutable files. The hash is checked on every read (Constitution III)."""

import hashlib
import os
import re
import tempfile
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import CorruptArtifactError, NotFoundError
from agentflorence.storage import models

_DIGEST = re.compile(r"[0-9a-f]{64}")


class FileArtifactStore:
    def __init__(self, root: Path, sessions: sessionmaker[Session]) -> None:
        self.root = root
        self._sessions = sessions

    def path(self, digest: str) -> Path:
        # The pattern check keeps a caller-supplied hash from naming a path outside the store.
        if not _DIGEST.fullmatch(digest):
            raise NotFoundError("no such artifact")
        return self.root / digest[:2] / digest

    def put(self, data: bytes, media_type: str) -> str:
        digest = hashlib.sha256(data).hexdigest()
        path = self.path(digest)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=path.parent)
            with os.fdopen(handle, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.chmod(temporary, 0o444)
            os.replace(temporary, path)
        with self._sessions.begin() as session:
            session.execute(
                insert(models.Artifact)
                .values(hash=digest, media_type=media_type, uri=str(path), bytes=len(data))
                .on_conflict_do_nothing()
            )
        return digest

    def get(self, digest: str) -> bytes:
        path = self.path(digest)
        if not path.is_file():
            raise NotFoundError("no such artifact")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise CorruptArtifactError(f"artifact {digest[:12]} does not match its hash")
        return data

    def media_type(self, digest: str) -> str:
        with self._sessions() as session:
            row = session.get(models.Artifact, digest)
        if row is None:
            raise NotFoundError("no such artifact")
        return row.media_type
