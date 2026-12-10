from pydantic import BaseModel, Field
from typing import Annotated, Literal
from tmdb_client import get_genre_map, get_recommendations, discover_movies
from itertools import zip_longest

Year = Annotated[int, Field(ge=1900, le=2100)]

class Candidate(BaseModel):
    id: int
    title: str
    original_title: str
    year: Year | None
    overview: str = ""
    rating: float
    vote_count: int
    genres: list[str]
    original_language: str
    source: Literal["recommendations", "discover"]

def from_tmdb(raw, source, id_to_name):
    date = raw["release_date"]
    year = int(date[:4]) if date else None
    movie = Candidate(id=raw["id"]
                        , title=raw["title"]
                        , original_title=raw["original_title"]
                        , year=year
                        , overview=raw["overview"]
                        , rating=raw["vote_average"]
                        , vote_count=raw["vote_count"]
                        , genres=[id_to_name[i] for i in raw["genre_ids"]]
                        , original_language=raw["original_language"]
                        , source=source)

    return movie
    
def dedupe(candidates: list[Candidate]) -> list[Candidate]:
    seen = set()
    unique = []
    for c in candidates:
        if c.id not in seen:
            seen.add(c.id)
            unique.append(c)
    return unique

def filter_candidates(candidates, exclude_ids, min_votes=150, min_rating=6.0) -> list[Candidate]:
    results = []
    for c in candidates:
        if c.id in exclude_ids:
            continue
        if c.original_language == "en" and (c.rating < min_rating or c.vote_count < min_votes):
            continue
        results.append(c)
    return results

def build_candidates(liked_ids, discover_filters, exclude_ids, min_votes=150, min_rating=6.5) -> list[Candidate]:
    id_to_name = {v: k for k, v in get_genre_map().items()}
    rec_lists = []
    attempts = 0
    failures = 0

    for movie_id in liked_ids:
        attempts += 1
        try:
            raw = get_recommendations(movie_id)
        except RuntimeError:
            failures += 1
            continue
        rec_lists.append([from_tmdb(entry, "recommendations", id_to_name) for entry in raw])

    attempts += 1
    try:
        raw = discover_movies(pages=2, **discover_filters)
    except RuntimeError:
        failures += 1
        raw = []
    discover_list = [from_tmdb(entry, "discover", id_to_name) for entry in raw]

    if failures == attempts:
        raise RuntimeError("All TMDB requests failed")

    # one recommendation from each seed in turn, so every liked movie is represented
    recs = [m for group in zip_longest(*rec_lists) for m in group if m is not None]

    unique_movies = dedupe(recs + discover_list)
    filtered = filter_candidates(unique_movies, exclude_ids, min_votes=min_votes, min_rating=min_rating)

    recs_kept = [c for c in filtered if c.source == "recommendations"][:10]
    discover_kept = [c for c in filtered if c.source == "discover"][:10]
    return recs_kept + discover_kept