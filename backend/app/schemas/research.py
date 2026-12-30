from pydantic import BaseModel, Field

from app.core.research_strategy import Mode, Options


class ResearchRequest(BaseModel, extra="forbid"):
    question: str
    research_mode: Mode = "auto"
    options: Options = Field(default_factory=Options)


class FavoriteUpdate(BaseModel):
    is_favorite: bool
