"""memory app 请求/响应 Pydantic 模型"""
from __future__ import annotations

from pydantic import BaseModel, Field


class UserInitRequest(BaseModel):
    paper_id: str = Field(description="8圈用户标识")
    user_name: str = ""
    site_id: str = Field("", alias="store_id")
    store_name: str = ""
    machine_id: str = ""
    account_level: int = 0
    area_name: str = ""
    sex: int = 0

    model_config = {"populate_by_name": True}


class ActionInput(BaseModel):
    site_id: str = Field("", alias="store_id")
    session_id: int | None = None
    action_type: str = Field(description="game_play/order/query/complaint/chat")
    content: dict = {}
    text_content: str = ""

    model_config = {"populate_by_name": True}


class SessionEndInput(BaseModel):
    summary: str = ""
    key_topics: list[str] = []
    learned_preferences: dict = {}


class ProfileUpdate(BaseModel):
    favorite_games: list[str] | None = None
    favorite_food: list[str] | None = None
    preferred_genres: list[str] | None = None
    preferred_zone: str | None = None
    avg_group_size: int | None = None
    preferred_time: str | None = None
    communication_style: str | None = None
    tags: list[str] | None = None
    skill_level: str | None = None
