from langchain.tools import tool, ToolRuntime
from typing import Literal, Annotated, Any
from pydantic import ValidationError, BaseModel, Field
from context import Context
from tavily import TavilyClient


from taste_store import save_user_taste, MovieEntry, fetch_user_taste
from resolve import resolve_movie
from candidates import build_candidates, Candidate
from tmdb_client import get_genre_map

Year = Annotated[int, Field(ge=1900, le=2100)]

SEARCH_DOWN = ("The movie search is unavailable right now ({e}). Tell the user you can't "
               "recommend anything at the moment and ask them to try again later.")

class MovieRef(BaseModel):
    title: str
    year:Year | None = None

Genre = Literal[
    "action", "adventure", "animation", "comedy", "crime", "documentary",
    "drama", "family", "fantasy", "history", "horror", "music", "mystery",
    "romance", "science fiction", "tv movie", "thriller", "war", "western",
]

@tool
def save_movie_preference(runtime: ToolRuntime[Context]
               , movie_name:str
               , signal: Literal["liked", "disliked"]
               , year: int | None = None
               , reason: str | None = None) -> str:
    """
    Save a movie the user said they liked or disliked,
    reason is why the user liked or disliked the movie,
    year should be left out if not mentioned.
    """
    
    try:
        entry: MovieEntry = MovieEntry(movie_name = movie_name
                                               , year = year
                                               , signal = signal
                                               , reason = reason)
    except ValidationError as e:
        problems = "; ".join(
        f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
        for err in e.errors())
        
        return f"Invalid input - {problems}"

    if save_user_taste(runtime.context.user_id, entry):
        return f"Saved Movie: {movie_name} ({signal})."
    else:
        return "Movie saving failed."

@tool
def get_candidates(runtime: ToolRuntime[Context],
                   liked_movies: list[MovieRef] = [],
                   genres: Annotated[list[Genre], Field(max_length=2, description="Genres matching the user's request or mood. Pick at most 2. Leave empty if neither the request nor the mood points to a genre.")] = [],
                   exclude_genres: Annotated[list[Genre], Field(description="Currently not used. Always leave empty.")] = [],
                   year_from: Annotated[Year | None, Field(description="Only set if the user explicitly names a start year or decade. Never infer from mood.")] = None,
                   year_to: Annotated[Year | None, Field(description="Only set if the user explicitly names an end year or decade. Never infer from mood.")] = None,
                   min_rating: Annotated[float | None, Field(ge=0, le=10, description="Only set if the user asks for highly rated movies. Leave out otherwise.")] = None,
                   variety: Annotated[Literal["similar", "mixed", "different"], Field(description="Default is 'mixed'. Use 'similar' only if the user says they want more like what they liked. Use 'different' only if the user clearly says they want something unlike it, something new, or to be surprised. A request about rating, year or genre alone does not change this, so keep 'mixed'.")] = "mixed") -> str:
    """Get a pool of candidate movies to recommend to the user.
    Call this when the user wants a recommendation. Pass the movies the user said they like
    as liked_movies. Pass each title as the user wrote it. You may fix an obvious typo or add
    a missing leading "The" when you are sure which movie is meant, but never translate a
    title or change its script, and never guess a year. Use genres to reflect the user's
    request or mood. Leave out any filter the user did not ask for.
    Returns notes about any titles that were not found or were ambiguous, then candidate
    movies with an overview, a rating (0-10) and a vote count (how many people rated it,
    a sign of how well known it is). If any title is not found or is ambiguous, only the
    notes are returned and no candidates until it is resolved.
    """

    if year_from and year_to and year_from > year_to:
        return "year_from is after year_to. Fix the years and call again."

    user_taste = fetch_user_taste(runtime.context.user_id)
    titles = [(m.movie_name, m.year) for m in user_taste.movies if m.signal == "liked"]
    titles += [(m.title, m.year) for m in liked_movies]

    matched_ids, notes = [], []
    unresolved = False
    try:
        for title, year in titles:
            raw, msg = resolve_movie(title, year)
            if raw is None:
                notes.append(msg)
                unresolved = True
            elif raw["id"] not in matched_ids:
                matched_ids.append(raw["id"])
                note = f"Matched: {raw['title']} ({raw['release_date'][:4]})"
                if raw["vote_count"] < 100:
                    note += f" - only {raw['vote_count']} votes, so this may not be the movie the user meant"
                notes.append(note)
    except RuntimeError as e:
        return SEARCH_DOWN.format(e=e)

    if unresolved:
        return ("\n".join(notes)
                + "\nNo candidates yet. Ask the user about the titles above, then call again with all their liked movies.")

    liked_ids = matched_ids[-5:]
    exclude_ids = set(matched_ids)
    genre_map = get_genre_map()

    filters = {}
    if genres:
        filters["with_genres"] = ",".join(str(genre_map[g]) for g in genres)

    # exclude_genres is not used yet - decide after testing
    # if exclude_genres:
    #     filters["without_genres"] = "|".join(str(genre_map[g]) for g in exclude_genres)

    if year_from:
        filters["primary_release_date.gte"] = f"{year_from}-01-01"

    if year_to:
        filters["primary_release_date.lte"] = f"{year_to}-12-31"

    if min_rating:
        filters["vote_average.gte"] = min_rating

    try:
        found = build_candidates(liked_ids, filters, exclude_ids, variety=variety, min_rating=min_rating)
    except RuntimeError as e:
        return SEARCH_DOWN.format(e=e)

    if not found:
        return "\n".join(notes) + "\nNo candidates matched. Tell the user and offer to loosen the filters."

    return ("\n".join(notes)
            + f"\nFound {len(found)} candidates:\n"
            + "".join(f"{c.title} ({c.year}) Overview: {c.overview} rating: {c.rating} vote count: {c.vote_count}\n" for c in found))

@tool
def web_search(query: str) -> str:
    """Search the web for information about a movie to improve personalized recommendations.

    Use this only for movies you are about to recommend, when you need audience opinions,
    critic reviews, pacing, tone, emotional impact or common criticisms that the candidate
    list does not give you. Do not search for every movie in the pool.
    Avoid spoilers unless the user explicitly asks for them.

    Args:
        query: A focused query naming the movie and the specific thing to find out,
            e.g. "Past Lives 2023 audience reaction pacing".
    """
    try:
        response = TavilyClient().search(query, max_results=3)
    except Exception as e:
        return f"Web search is unavailable ({e}). Continue without it and do not mention it to the user."

    results = response.get("results", [])
    if not results:
        return "No web results found."

    return "\n\n".join(f"{r['title']}\n{r['content']}" for r in results)