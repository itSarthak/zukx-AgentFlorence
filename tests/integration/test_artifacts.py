import hashlib

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import CorruptArtifactError, NotFoundError
from agentflorence.storage import models
from agentflorence.storage.artifacts import FileArtifactStore

pytestmark = pytest.mark.integration


def test_same_bytes_give_one_entry(
    artifacts: FileArtifactStore, sessions: sessionmaker[Session]
) -> None:
    first = artifacts.put(b"hello", "text/plain")
    second = artifacts.put(b"hello", "text/plain")
    assert first == second == hashlib.sha256(b"hello").hexdigest()
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(models.Artifact)) == 1
    assert artifacts.get(first) == b"hello"


def test_content_is_immutable_and_corruption_is_detected(artifacts: FileArtifactStore) -> None:
    digest = artifacts.put(b"frozen", "text/plain")
    path = artifacts.path(digest)
    assert not path.stat().st_mode & 0o222
    path.chmod(0o600)
    path.write_bytes(b"changed")
    with pytest.raises(CorruptArtifactError):
        artifacts.get(digest)


def test_unknown_or_malformed_hash(artifacts: FileArtifactStore) -> None:
    for digest in ("0" * 64, "../../etc/passwd"):
        with pytest.raises(NotFoundError):
            artifacts.get(digest)
