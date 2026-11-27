import os
import httpx
from httpx import HTTPStatusError, RequestError 
from dotenv import load_dotenv
from functools import lru_cache


load_dotenv()
HEADERS = {"Authorization": f"Bearer {os.environ['TMDB_API_KEY']}"}
BASE = "https://api.themoviedb.org/3"

def _get(path, **params):
    
    try:
        response = httpx.get(f"{BASE}{path}", params=params, headers=HEADERS, timeout=10.0)
        response.raise_for_status() 
    except HTTPStatusError as e:
        raise RuntimeError(f"TMDB returned {e.response.status_code} for {path}") from e
    except RequestError as e:
        raise RuntimeError(f"Could not reach TMDB for {path}: {e}") from e
    
    return response.json()

def get_recommendations(movie_id, pages=1):
    movies = []
    for page in range(1, pages + 1):
        data = _get(f"/movie/{movie_id}/recommendations", page = page)
        movies += data["results"]
        if page >= data["total_pages"]:
            break
    return movies

def discover_movies(pages=1, **filters):
    movies = []
    params = {"include_adult": "false", "include_video": "false", **filters}
    for page in range(1, pages + 1):
        data = _get("/discover/movie", page = page, **params)
        movies += data["results"]
        if page >= data["total_pages"]:
            break
    return movies

@lru_cache(maxsize=1)
def get_genre_map():
    genres = _get("/genre/movie/list")["genres"]
    return {g["name"].lower(): g["id"] for g in genres}

def search_movie(title, year = None):
    params = {"query": title, "include_adult": "false"}
    if year is not None:
        params["year"] = year
    return _get("/search/movie", **params)["results"]
