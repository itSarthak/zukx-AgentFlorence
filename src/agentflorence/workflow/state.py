"""Graph state holds ids and hashes only; content lives in the database and artifact store."""

from typing import Any, Literal, TypedDict

Parts = Literal["upstream", "production", "full"]


class RunState(TypedDict, total=False):
    experiment_id: str
    branch_id: str
    parts: Parts
    article_hash: str
    angles_hash: str
    angle: str
    draft_hash: str
    approval: dict[str, Any]
    plan_version_id: str
    critique_hash: str
    narration_id: str
    rejection: str
    scene_hash: str
    video_hash: str
    engine_digest: str
