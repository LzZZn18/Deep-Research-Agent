from pydantic import BaseModel


class ResearchRequest(BaseModel):
    question: str


class FavoriteUpdate(BaseModel):
    is_favorite: bool
