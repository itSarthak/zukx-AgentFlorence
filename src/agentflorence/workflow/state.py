"""Graph state holds ids and hashes only; content lives in the database and artifact store."""

from typing import Literal, TypedDict

Parts = Literal["upstream", "production", "full"]


class RunState(TypedDict, total=False):
    experiment_id: str
    branch_id: str
    parts: Parts
    article_hash: str
    angles_hash: str
    angle: str
    plan_version_id: str
    critique_hash: str
    narration_id: str
    rejection: str
    scene_hash: str
    video_hash: str
