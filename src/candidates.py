from pydantic import BaseModel, Field
from typing import Annotated, Literal
from tmdb_client import get_genre_map, get_recommendations, discover_movies
from itertools import zip_longest

Year = Annotated[int, Field(ge=1900, le=2100)]

POOL_SIZE = 20
SOURCE_SPLIT = {"similar": (20, 0), "mixed": (10, 10), "different": (0, 20)}  # (recommendations, discover)
DISCOVER_PAGE_STEPS = (2, 5)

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

def filter_candidates(candidates, exclude_ids,
                      min_votes=150, min_rating=6.0,
                      min_votes_other=5, min_rating_other=4.0,
                      user_min_rating=None) -> list[Candidate]:
    if user_min_rating:
        min_rating = max(min_rating, user_min_rating)
        min_rating_other = max(min_rating_other, user_min_rating)

    results = []
    for c in candidates:
        if c.id in exclude_ids:
            continue
        if c.original_language == "en":
            if c.vote_count < min_votes or c.rating < min_rating:
                continue
        else:
            if c.vote_count < min_votes_other or c.rating < min_rating_other:
                continue
        results.append(c)
    return results

def build_candidates(liked_ids, discover_filters, exclude_ids, variety="mixed", min_rating=None) -> list[Candidate]:
    id_to_name = {v: k for k, v in get_genre_map().items()}
    rec_target, _ = SOURCE_SPLIT[variety]
    if not liked_ids:
        rec_target = 0

    attempts = 0
    failures = 0

    # recommendations: only fetched if we want any
    recs = []
    if rec_target > 0:
        rec_lists = []
        for movie_id in liked_ids:
            attempts += 1
            try:
                raw = get_recommendations(movie_id)
            except RuntimeError:
                failures += 1
                continue
            rec_lists.append([from_tmdb(entry, "recommendations", id_to_name) for entry in raw])

        # one recommendation from each seed in turn, so every liked movie is represented
        interleaved = [m for group in zip_longest(*rec_lists) for m in group if m is not None]
        recs = filter_candidates(dedupe(interleaved), exclude_ids, user_min_rating=min_rating)

    recs_take = recs[:rec_target]
    recs_leftover = recs[rec_target:]
    rec_ids = {c.id for c in recs_take}

    # discover covers everything the recommendations did not
    disc_need = POOL_SIZE - len(recs_take)
    disc = []
    if disc_need > 0:
        for pages in DISCOVER_PAGE_STEPS:
            attempts += 1
            try:
                raw = discover_movies(pages=pages, **discover_filters)
            except RuntimeError:
                failures += 1
                break
            found = [from_tmdb(entry, "discover", id_to_name) for entry in raw]
            disc = [c for c in filter_candidates(dedupe(found), exclude_ids, user_min_rating=min_rating)
                    if c.id not in rec_ids]
            if len(disc) >= disc_need:
                break

    if attempts > 0 and failures == attempts:
        raise RuntimeError("All TMDB requests failed")

    # recommendations first, then discover, then leftover recommendations to fill any gap
    pool = dedupe(recs_take + disc[:disc_need] + recs_leftover)
    return pool[:POOL_SIZE]