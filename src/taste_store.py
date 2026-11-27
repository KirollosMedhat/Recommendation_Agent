from pydantic import BaseModel, Field
from typing import Literal, Annotated

Year = Annotated[int, Field(ge=1900, le=2100)]

class MovieEntry(BaseModel):
    movie_name: str
    year: Year | None = None
    signal: Literal["liked", "disliked"]
    reason: str | None = None

class UserTaste(BaseModel):
    movies: list[MovieEntry] = Field(default_factory=list)
    year_from: Year | None = None
    year_to: Year | None = None

def fetch_user_taste(user_id) -> UserTaste:   # returns liked/disliked movies, profile, constraints
    return UserTaste()

def save_user_taste(user_id, movie: MovieEntry) -> bool:
    return True

#Check how much info i got.
def missing_info(taste: UserTaste) -> list[str]:
    return []