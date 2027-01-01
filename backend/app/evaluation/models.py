import hashlib
from pathlib import Path
from typing import Literal, Annotated

from pydantic import BaseModel, Field, ConfigDict
from app.core.research_strategy import Mode, Options


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Input):
    question: str = Field(min_length=1, max_length=3000)
    type: str = Field(default="research", max_length=50)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    key_points: list[Annotated[str, Field(max_length=500)]] = Field(default_factory=list, max_length=40)
    answer: str = Field(default="", max_length=8000)
    expected: Literal["", "simple", "research", "quick", "standard", "deep"] = ""
    web: bool = False
    citation: bool = False


class Dataset(Input):
    name: str = Field(min_length=1, max_length=100)
    questions: list[Question] = Field(min_length=1, max_length=100)
    version: int = 0


class Experiment(Input):
    dataset_id: int
    version: int
    name: str = Field(min_length=1, max_length=100)
    mode: Mode = "auto"
    options: Options = Field(default_factory=Options)
    judge: bool = True
    concurrency: int = Field(default=1, ge=1, le=4)
    repeats: int = Field(default=1, ge=1, le=5)


def fingerprint(*files):
    root = Path(__file__).resolve().parents[1]
    h = hashlib.sha256()
    for path in sorted([root / f for f in files] if files else root.rglob("*.py")):
        h.update(path.read_bytes())
    return h.hexdigest()[:12]
