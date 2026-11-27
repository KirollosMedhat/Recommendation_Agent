from rapidfuzz import fuzz
from tmdb_client import search_movie

MIN_REAL_VOTES = 100    # separates real movies from junk entries
MIN_SIMILARITY = 70     # 0-100, how close the typed title must be to the match


def _year_of(raw):
    return raw["release_date"][:4] or "unknown year"


def _similarity(typed, raw):
    typed = typed.lower().strip()
    return max(fuzz.ratio(typed, raw["title"].lower()),
               fuzz.ratio(typed, raw["original_title"].lower()))


def resolve_movie(title, year=None):
    """Returns (raw_movie, None) on success, or (None, message) when the agent must handle it."""
    results = search_movie(title, year)
    if not results:
        return None, f"No movie found for '{title}'. Check the spelling and try once more, or ask the user."

    typed = title.lower().strip()
    real = [r for r in results if r["vote_count"] >= MIN_REAL_VOTES]
    real_same = [r for r in real
                 if typed in (r["title"].lower(), r["original_title"].lower())]

    if len(real_same) > 1 and year is None:
        options = ", ".join(f"{r['title']} ({_year_of(r)})" for r in real_same)
        return None, f"'{title}' matches several movies: {options}. Ask the user which one, then call again with the year."
    if real_same:
        return real_same[0], None

    close = [r for r in real if _similarity(title, r) >= MIN_SIMILARITY]
    if close:
        return max(close, key=lambda r: r["vote_count"]), None

    same_name = [r for r in results
                 if typed in (r["title"].lower(), r["original_title"].lower())]
    if same_name:
        return max(same_name, key=lambda r: r["vote_count"]), None

    top = results[0]
    if _similarity(title, top) < MIN_SIMILARITY:
        return None, f"Unsure about '{title}' (closest: {top['title']} ({_year_of(top)})). Ask the user to confirm the title."
    return top, None