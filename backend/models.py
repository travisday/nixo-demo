from typing import Literal, Optional
from pydantic import BaseModel


class RelevanceResult(BaseModel):
    relevant: bool


class MatchResult(BaseModel):
    group_key: Optional[str] = None


class NewGroupResult(BaseModel):
    category: Literal["bug", "feature_request", "support_question", "general_question"]
    group_key: str
    title: str


class MessageOut(BaseModel):
    id: str
    group_key: str
    slack_ts: str
    slack_channel: str
    channel_name: str | None
    slack_user_id: str | None
    user_name: str | None
    text: str
    created_at: str


class TicketOut(BaseModel):
    group_key: str
    title: str
    category: str
    created_at: str
    updated_at: str
    messages: list[MessageOut]


class PipelineResult(BaseModel):
    group_key: Optional[str]
    new_group: Optional[NewGroupResult]
    embedding: Optional[list[float]]
    dropped_reason: Optional[str] = None
