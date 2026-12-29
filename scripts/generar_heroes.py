#!/usr/bin/env python3
"""
Generador automático de heroes (1920x1080 WebP) desde TMDB para tv-hub.
Estilo: collage inclinado de pósters con bordes redondeados y viñeta oscura.
Uso:
  TMDB_API_KEY=... python3 scripts/generar_heroes.py
  TMDB_API_KEY=... python3 scripts/generar_heroes.py --only streaming/netflix,generos/biografias
"""
import argparse
import concurrent.futures
import io
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEROES_DIR = os.path.join(REPO_DIR, "collections", "assets", "heroes")
TMDB_KEY = os.environ.get("TMDB_API_KEY", "").strip()

# Fallback: read .env in repo root if present (never committed)
if not TMDB_KEY:
    env_path = os.path.join(REPO_DIR, ".env")
    if os.path.exists(env_path):
        for line in open(env_path, encoding="utf-8"):
            if line.strip().startswith("TMDB_API_KEY="):
                TMDB_KEY = line.strip().split("=", 1)[1].strip().strip('"').strip("'")
                break

if TMDB_KEY.startswith("TMDB_API_KEY="):
    TMDB_KEY = TMDB_KEY.split("=", 1)[1].strip().strip('"').strip("'")
if TMDB_KEY.lower().startswith("bearer "):
    TMDB_KEY = TMDB_KEY[7:].strip()

HEADERS = {"User-Agent": "Mozilla/5.0"}

# Mapping of (collection_slug, folder_slug) -> TMDB query spec
# Types:
#   ("discover_movie", {params})
#   ("discover_tv", {params})
#   ("discover_both", {movie_params}, {tv_params})
#   ("collection", [collection_ids...])
#   ("director", "Person Name")
#   ("search_multi", "query")
SPECS = {
    # ── 📺 Streaming (7) ──
    ("streaming", "netflix"): ("discover_both", {"with_watch_providers": "8", "watch_region": "AR"}, {"with_networks": "213"}),
    ("streaming", "hbo_max"): ("discover_both", {"with_watch_providers": "1899", "watch_region": "AR"}, {"with_networks": "49|3186"}),
    ("streaming", "disney"): ("discover_both", {"with_watch_providers": "337", "watch_region": "AR"}, {"with_networks": "2739"}),
    ("streaming", "prime_video"): ("discover_both", {"with_watch_providers": "119", "watch_region": "AR"}, {"with_networks": "1024"}),
    ("streaming", "crunchyroll"): ("discover_tv", {"with_genres": "16", "with_original_language": "ja", "sort_by": "popularity.desc"}),
    ("streaming", "paramount"): ("discover_both", {"with_watch_providers": "531", "watch_region": "AR"}, {"with_networks": "4330"}),
    ("streaming", "apple_tv"): ("discover_both", {"with_watch_providers": "350", "watch_region": "AR"}, {"with_networks": "2552"}),

    # ── 🎭 Géneros (31) ──
    ("generos", "accion"): ("discover_movie", {"with_genres": "28", "sort_by": "popularity.desc"}),
    ("generos", "adult_swim"): ("discover_tv", {"with_networks": "80", "sort_by": "popularity.desc"}),
    ("generos", "animacion_familiar"): ("discover_movie", {"with_genres": "16,10751", "sort_by": "popularity.desc"}),
    ("generos", "apocalipsis_y_desastres"): ("discover_movie", {"with_keywords": "12332|4458|10596", "sort_by": "popularity.desc"}),
    ("generos", "artes_marciales"): ("discover_movie", {"with_keywords": "779", "sort_by": "popularity.desc"}),
    ("generos", "aventura"): ("discover_movie", {"with_genres": "12", "sort_by": "popularity.desc"}),
    ("generos", "biografias"): ("discover_movie", {"with_keywords": "5565", "sort_by": "popularity.desc"}),
    ("generos", "bollywood"): ("discover_movie", {"with_original_language": "hi", "sort_by": "popularity.desc"}),
    ("generos", "ciencia_ficcion"): ("discover_movie", {"with_genres": "878", "sort_by": "popularity.desc"}),
    ("generos", "comedia"): ("discover_movie", {"with_genres": "35", "sort_by": "popularity.desc"}),
    ("generos", "comedia_romantica"): ("discover_movie", {"with_genres": "35,10749", "sort_by": "popularity.desc"}),
    ("generos", "crimen"): ("discover_movie", {"with_genres": "80", "sort_by": "popularity.desc"}),
    ("generos", "deportes"): ("discover_movie", {"with_keywords": "6075", "sort_by": "popularity.desc"}),
    ("generos", "documental"): ("discover_movie", {"with_genres": "99", "sort_by": "popularity.desc"}),
    ("generos", "drama"): ("discover_movie", {"with_genres": "18", "sort_by": "popularity.desc"}),
    ("generos", "epicas"): ("discover_movie", {"with_genres": "36,12", "sort_by": "vote_count.desc"}),
    ("generos", "espias"): ("discover_movie", {"with_keywords": "470", "sort_by": "popularity.desc"}),
    ("generos", "familiar"): ("discover_movie", {"with_genres": "10751", "sort_by": "popularity.desc"}),
    ("generos", "fantasia"): ("discover_movie", {"with_genres": "14", "sort_by": "popularity.desc"}),
    ("generos", "guerras"): ("discover_movie", {"with_genres": "10752", "sort_by": "popularity.desc"}),
    ("generos", "historia"): ("discover_movie", {"with_genres": "36", "sort_by": "popularity.desc"}),
    ("generos", "k_drama"): ("discover_tv", {"with_original_language": "ko", "with_genres": "18", "sort_by": "popularity.desc"}),
    ("generos", "misterio"): ("discover_movie", {"with_genres": "9648", "sort_by": "popularity.desc"}),
    ("generos", "musical"): ("discover_movie", {"with_genres": "10402", "sort_by": "popularity.desc"}),
    ("generos", "romance"): ("discover_movie", {"with_genres": "10749", "sort_by": "popularity.desc"}),
    ("generos", "superheroes"): ("discover_movie", {"with_keywords": "9715", "sort_by": "popularity.desc"}),
    ("generos", "terror"): ("discover_movie", {"with_genres": "27", "sort_by": "popularity.desc"}),
    ("generos", "thriller"): ("discover_movie", {"with_genres": "53", "sort_by": "popularity.desc"}),
    ("generos", "viajes_en_el_tiempo"): ("discover_movie", {"with_keywords": "4379", "sort_by": "popularity.desc"}),
    ("generos", "westerns"): ("discover_movie", {"with_genres": "37", "sort_by": "popularity.desc"}),
    ("generos", "zombies"): ("discover_movie", {"with_keywords": "12377", "sort_by": "popularity.desc"}),

    # ── 🌸 Anime (8) ──
    ("anime", "en_emision"): ("discover_tv", {"with_genres": "16", "with_original_language": "ja", "air_date.gte": "2026-08-01", "sort_by": "popularity.desc"}),
    ("anime", "tendencia"): ("discover_tv", {"with_genres": "16", "with_original_language": "ja", "sort_by": "popularity.desc", "page": "1"}),
    ("anime", "popular"): ("discover_tv", {"with_genres": "16", "with_original_language": "ja", "sort_by": "vote_count.desc"}),
    ("anime", "lo_mejor_calificado"): ("discover_tv", {"with_genres": "16", "with_original_language": "ja", "vote_count.gte": "300", "sort_by": "vote_average.desc"}),
    ("anime", "ultimos_estrenos"): ("discover_movie", {"with_genres": "16", "with_original_language": "ja", "primary_release_date.gte": "2024-01-01", "sort_by": "popularity.desc"}),
    ("anime", "proximos_estrenos"): ("discover_tv", {"with_genres": "16", "with_original_language": "ja", "first_air_date.gte": "2026-01-01", "sort_by": "popularity.desc"}),
    ("anime", "generos"): ("discover_tv", {"with_genres": "16,10759", "with_original_language": "ja", "sort_by": "popularity.desc"}),
    ("anime", "estudios"): ("discover_movie", {"with_genres": "16", "with_original_language": "ja", "sort_by": "vote_count.desc"}),

    # ── 🎞️ Franquicias (34) ──
    ("franquicias", "marvel_cinematic_universe"): ("discover_movie", {"with_companies": "420", "sort_by": "popularity.desc"}),
    ("franquicias", "dc_universe"): ("discover_movie", {"with_companies": "128064|9993", "sort_by": "popularity.desc"}),
    ("franquicias", "harry_potter"): ("collection", [1241, 435259]),
    ("franquicias", "the_conjuring"): ("collection", [313086, 402074, 968052]),
    ("franquicias", "alien"): ("collection", [8091, 135416]),
    ("franquicias", "avatar"): ("collection", [87096]),
    ("franquicias", "batman"): ("collection", [263, 120794, 948485]),
    ("franquicias", "die_hard"): ("collection", [1570]),
    ("franquicias", "dune"): ("collection", [726871]),
    ("franquicias", "fast_furious"): ("collection", [9485]),
    ("franquicias", "halloween"): ("collection", [91361]),
    ("franquicias", "hunger_games"): ("collection", [131635]),
    ("franquicias", "indiana_jones"): ("collection", [84]),
    ("franquicias", "james_bond"): ("collection", [645]),
    ("franquicias", "john_wick"): ("collection", [404609]),
    ("franquicias", "jurassic_park"): ("collection", [328]),
    ("franquicias", "lord_of_the_rings"): ("collection", [119, 121938]),
    ("franquicias", "mad_max"): ("collection", [8945]),
    ("franquicias", "mission_impossible"): ("collection", [87359]),
    ("franquicias", "nightmare_on_elm_street"): ("collection", [8581]),
    ("franquicias", "pirates_of_the_caribbean"): ("collection", [295]),
    ("franquicias", "planet_of_the_apes"): ("collection", [173710, 1709]),
    ("franquicias", "predator"): ("collection", [399]),
    ("franquicias", "rambo"): ("collection", [5039]),
    ("franquicias", "saw"): ("collection", [656]),
    ("franquicias", "scary_movie"): ("collection", [4246]),
    ("franquicias", "scream"): ("collection", [2602]),
    ("franquicias", "spider_man"): ("collection", [531241, 556, 125574, 573436]),
    ("franquicias", "star_trek"): ("collection", [115575, 151]),
    ("franquicias", "star_wars"): ("collection", [10]),
    ("franquicias", "superman"): ("collection", [8537, 209131]),
    ("franquicias", "terminator"): ("collection", [528]),
    ("franquicias", "transformers"): ("collection", [8650]),
    ("franquicias", "x_men"): ("collection", [748, 448150, 453993]),

    # ── 🏰 Estudios (23) ──
    ("estudios", "20th_century"): ("discover_movie", {"with_companies": "25|127928", "sort_by": "popularity.desc"}),
    ("estudios", "a24"): ("discover_movie", {"with_companies": "41077", "sort_by": "popularity.desc"}),
    ("estudios", "amc"): ("discover_tv", {"with_networks": "174", "sort_by": "popularity.desc"}),
    ("estudios", "blumhouse"): ("discover_movie", {"with_companies": "3172", "sort_by": "popularity.desc"}),
    ("estudios", "cartoon_network_studios"): ("discover_tv", {"with_networks": "56", "sort_by": "popularity.desc"}),
    ("estudios", "dc"): ("discover_movie", {"with_companies": "9993|128064", "sort_by": "vote_count.desc"}),
    ("estudios", "disney_animated"): ("discover_movie", {"with_companies": "6125", "sort_by": "popularity.desc"}),
    ("estudios", "dreamworks"): ("discover_movie", {"with_companies": "521", "sort_by": "popularity.desc"}),
    ("estudios", "fx"): ("discover_tv", {"with_networks": "88", "sort_by": "popularity.desc"}),
    ("estudios", "hbo"): ("discover_tv", {"with_networks": "49", "sort_by": "popularity.desc"}),
    ("estudios", "illumination"): ("discover_movie", {"with_companies": "6704", "sort_by": "popularity.desc"}),
    ("estudios", "legendary"): ("discover_movie", {"with_companies": "923", "sort_by": "popularity.desc"}),
    ("estudios", "lionsgate"): ("discover_movie", {"with_companies": "1632", "sort_by": "popularity.desc"}),
    ("estudios", "lucasfilm"): ("discover_movie", {"with_companies": "1", "sort_by": "popularity.desc"}),
    ("estudios", "marvel"): ("discover_movie", {"with_companies": "420|7505", "sort_by": "vote_count.desc"}),
    ("estudios", "new_line_cinema"): ("discover_movie", {"with_companies": "12", "sort_by": "popularity.desc"}),
    ("estudios", "nickelodeon_animation"): ("discover_tv", {"with_networks": "13", "with_genres": "16", "sort_by": "popularity.desc"}),
    ("estudios", "paramount_pictures"): ("discover_movie", {"with_companies": "4", "sort_by": "popularity.desc"}),
    ("estudios", "pixar"): ("discover_movie", {"with_companies": "3", "sort_by": "popularity.desc"}),
    ("estudios", "sony_pictures"): ("discover_movie", {"with_companies": "5|34", "sort_by": "popularity.desc"}),
    ("estudios", "studio_ghibli"): ("discover_movie", {"with_companies": "10342", "sort_by": "popularity.desc"}),
    ("estudios", "universal_pictures"): ("discover_movie", {"with_companies": "33", "sort_by": "popularity.desc"}),
    ("estudios", "warner_bros"): ("discover_movie", {"with_companies": "174", "sort_by": "popularity.desc"}),

    # ── ⏳ Décadas (8) ──
    ("decadas", "2020s"): ("discover_movie", {"primary_release_date.gte": "2020-01-01", "primary_release_date.lte": "2029-12-31", "sort_by": "popularity.desc"}),
    ("decadas", "2010s"): ("discover_movie", {"primary_release_date.gte": "2010-01-01", "primary_release_date.lte": "2019-12-31", "sort_by": "vote_count.desc"}),
    ("decadas", "2000s"): ("discover_movie", {"primary_release_date.gte": "2000-01-01", "primary_release_date.lte": "2009-12-31", "sort_by": "vote_count.desc"}),
    ("decadas", "1990s"): ("discover_movie", {"primary_release_date.gte": "1990-01-01", "primary_release_date.lte": "1999-12-31", "sort_by": "vote_count.desc"}),
    ("decadas", "1980s"): ("discover_movie", {"primary_release_date.gte": "1980-01-01", "primary_release_date.lte": "1989-12-31", "sort_by": "vote_count.desc"}),
    ("decadas", "1970s"): ("discover_movie", {"primary_release_date.gte": "1970-01-01", "primary_release_date.lte": "1979-12-31", "sort_by": "vote_count.desc"}),
    ("decadas", "1960s"): ("discover_movie", {"primary_release_date.gte": "1960-01-01", "primary_release_date.lte": "1969-12-31", "sort_by": "vote_count.desc"}),
    ("decadas", "1950s"): ("discover_movie", {"primary_release_date.lte": "1959-12-31", "sort_by": "vote_count.desc"}),

    # ── 🎬 Directores (33) ──
    ("directores", "quentin_tarantino"): ("director", "Quentin Tarantino"),
    ("directores", "christopher_nolan"): ("director", "Christopher Nolan"),
    ("directores", "steven_spielberg"): ("director", "Steven Spielberg"),
    ("directores", "martin_scorsese"): ("director", "Martin Scorsese"),
    ("directores", "david_fincher"): ("director", "David Fincher"),
    ("directores", "denis_villeneuve"): ("director", "Denis Villeneuve"),
    ("directores", "stanley_kubrick"): ("director", "Stanley Kubrick"),
    ("directores", "alfred_hitchcock"): ("director", "Alfred Hitchcock"),
    ("directores", "wes_anderson"): ("director", "Wes Anderson"),
    ("directores", "tim_burton"): ("director", "Tim Burton"),
    ("directores", "john_hughes"): ("director", "John Hughes"),
    ("directores", "paul_thomas_anderson"): ("director", "Paul Thomas Anderson"),
    ("directores", "david_lynch"): ("director", "David Lynch"),
    ("directores", "coen_brothers"): ("director", "Joel Coen"),
    ("directores", "bong_joon_ho"): ("director", "Bong Joon-ho"),
    ("directores", "alfonso_cuaron"): ("director", "Alfonso Cuarón"),
    ("directores", "james_cameron"): ("director", "James Cameron"),
    ("directores", "michael_bay"): ("director", "Michael Bay"),
    ("directores", "s_s_rajamouli"): ("director", "S. S. Rajamouli"),
    ("directores", "francis_ford_coppola"): ("director", "Francis Ford Coppola"),
    ("directores", "gaspar_noe"): ("director", "Gaspar Noé"),
    ("directores", "guillermo_del_toro"): ("director", "Guillermo del Toro"),
    ("directores", "edgar_wright"): ("director", "Edgar Wright"),
    ("directores", "robert_eggers"): ("director", "Robert Eggers"),
    ("directores", "peter_jackson"): ("director", "Peter Jackson"),
    ("directores", "jordan_peele"): ("director", "Jordan Peele"),
    ("directores", "lars_von_trier"): ("director", "Lars von Trier"),
    ("directores", "ridley_scott"): ("director", "Ridley Scott"),
    ("directores", "zack_snyder"): ("director", "Zack Snyder"),
    ("directores", "spike_lee"): ("director", "Spike Lee"),
    ("directores", "brian_de_palma"): ("director", "Brian De Palma"),
    ("directores", "john_carpenter"): ("director", "John Carpenter"),
    ("directores", "greta_gerwig"): ("director", "Greta Gerwig"),
}


def tmdb_get(endpoint, params=None):
    q = {"include_adult": "false", "language": "es-MX"}
    headers = dict(HEADERS)
    # Soporta tanto API Read Access Token (JWT v4 con puntos) como API Key v3 (hex corto)
    if "." in TMDB_KEY or len(TMDB_KEY) > 40:
        headers["Authorization"] = f"Bearer {TMDB_KEY}"
    else:
        q["api_key"] = TMDB_KEY
    if params:
        q.update(params)
    url = f"https://api.themoviedb.org/3/{endpoint}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read())


def get_posters(spec, needed=15):
    kind = spec[0]
    paths = []

    def add_items(items):
        for it in items:
            if it.get("adult"):
                continue
            p = it.get("poster_path")
            if p and p not in paths:
                paths.append(p)

    if kind == "discover_movie":
        add_items(tmdb_get("discover/movie", spec[1]).get("results", []))
    elif kind == "discover_tv":
        add_items(tmdb_get("discover/tv", spec[1]).get("results", []))
    elif kind == "discover_both":
        m = tmdb_get("discover/movie", spec[1]).get("results", [])
        t = tmdb_get("discover/tv", spec[2]).get("results", [])
        # Interleave movies and TV
        for i in range(max(len(m), len(t))):
            if i < len(t):
                add_items([t[i]])
            if i < len(m):
                add_items([m[i]])
    elif kind == "collection":
        for cid in spec[1]:
            try:
                parts = tmdb_get(f"collection/{cid}").get("parts", [])
                parts.sort(key=lambda x: x.get("popularity", 0), reverse=True)
                add_items(parts)
            except Exception:
                pass
    elif kind == "director":
        res = tmdb_get("search/person", {"query": spec[1]}).get("results", [])
        if res:
            pid = res[0]["id"]
            crew = tmdb_get(f"person/{pid}/movie_credits").get("crew", [])
            directed = [c for c in crew if c.get("job") == "Director" and c.get("poster_path")]
            directed.sort(key=lambda x: (x.get("vote_count", 0), x.get("popularity", 0)), reverse=True)
            add_items(directed)

    if not paths:
        return []
    # Repeat gracefully if a franchise has < 15 movies (e.g. Dune, Avatar)
    out = []
    while len(out) < needed:
        out.extend(paths)
    return out[:needed]


def fetch_poster(path):
    url = f"https://image.tmdb.org/t/p/w500{path}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=12) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGBA")


def round_corners(im, radius=24):
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width, im.height), radius=radius, fill=255)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


def build_hero_wall(poster_imgs, out_path):
    # Render a larger canvas, place 5x3 grid of rounded posters, tilt -5.5 deg, crop to 1920x1080, add vignette
    W, H = 1920, 1080
    CW, CH = 2400, 1650
    canvas = Image.new("RGBA", (CW, CH), (8, 8, 12, 255))

    cols, rows = 5, 3
    pw, ph = 390, 585
    gx, gy = 38, 38
    grid_w = cols * pw + (cols - 1) * gx
    grid_h = rows * ph + (rows - 1) * gy
    ox = (CW - grid_w) // 2 + 80  # slight shift right so left side is cleaner for logo
    oy = (CH - grid_h) // 2

    idx = 0
    for r in range(rows):
        row_shift = 45 if r % 2 == 1 else 0
        for c in range(cols):
            im = poster_imgs[idx % len(poster_imgs)]
            idx += 1
            # Aspect-fill to pw x ph
            iw, ih = im.size
            tr = pw / ph
            if iw / ih > tr:
                nw = int(ih * tr)
                im = im.crop(((iw - nw) // 2, 0, (iw + nw) // 2, ih))
            else:
                nh = int(iw / tr)
                im = im.crop((0, (ih - nh) // 2, iw, (ih + nh) // 2))
            im = im.resize((pw, ph), Image.Resampling.LANCZOS)
            im = round_corners(im, radius=24)
            x = ox + c * (pw + gx) + row_shift
            y = oy + r * (ph + gy)
            canvas.alpha_composite(im, (x, y))

    # Slight cinematic tilt
    canvas = canvas.rotate(5.5, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(8, 8, 12, 255))
    # Center crop to 1920x1080
    cx = (CW - W) // 2
    cy = (CH - H) // 2
    hero = canvas.crop((cx, cy, cx + W, cy + H))

    # Smooth left-to-right + bottom-up dark vignette so Nuvio titleLogoUrl pops cleanly
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = grad.load()
    for x in range(W):
        # Left side dark (alpha ~220 at x=0 -> 25 at x=60%)
        lx = max(0.0, 1.0 - x / (W * 0.62))
        a_left = int(225 * (lx ** 1.55))
        # Subtle right-edge vignette
        rx = max(0.0, (x - W * 0.82) / (W * 0.18))
        a_right = int(85 * (rx ** 1.6))
        a_x = min(235, a_left + a_right)
        for y in range(H):
            by = max(0.0, (y - H * 0.58) / (H * 0.42))
            a_bot = int(175 * (by ** 1.5))
            a = min(240, max(a_x, a_bot) + int(min(a_x, a_bot) * 0.25))
            px[x, y] = (8, 9, 13, a)

    hero = Image.alpha_composite(hero, grad).convert("RGB")
    hero = ImageEnhance.Contrast(hero).enhance(1.06)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    hero.save(out_path, "WEBP", quality=84, method=5)


def process_one(item):
    (cslug, fslug), spec = item
    out_path = os.path.join(HEROES_DIR, cslug, f"{fslug}.webp")
    try:
        paths = get_posters(spec, needed=15)
        if not paths:
            return (f"{cslug}/{fslug}", False, "no posters")
        # Fetch unique poster images first
        uniq = list(dict.fromkeys(paths))
        cache = {}
        for p in uniq:
            try:
                cache[p] = fetch_poster(p)
            except Exception:
                pass
        imgs = [cache[p] for p in paths if p in cache]
        if not imgs:
            return (f"{cslug}/{fslug}", False, "download failed")
        build_hero_wall(imgs, out_path)
        # Remove old non-webp hero if any (e.g. .png/.jpg/.jpeg)
        for old_ext in (".png", ".jpg", ".jpeg"):
            old_p = os.path.join(HEROES_DIR, cslug, f"{fslug}{old_ext}")
            if os.path.exists(old_p):
                os.remove(old_p)
        return (f"{cslug}/{fslug}", True, f"{os.path.getsize(out_path)//1024} KB")
    except Exception as e:
        return (f"{cslug}/{fslug}", False, str(e))


def main():
    if not TMDB_KEY:
        print("ERROR: Falta TMDB_API_KEY en el entorno o en .env", file=sys.stderr)
        sys.exit(1)

    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="Lista separada por comas, ej: streaming/netflix,generos/biografias")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    items = list(SPECS.items())
    if args.only:
        want = {x.strip() for x in args.only.split(",") if x.strip()}
        items = [it for it in items if f"{it[0][0]}/{it[0][1]}" in want]

    print(f"Generando {len(items)} heroes con {args.workers} hilos...")
    ok, fail = 0, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for key, success, msg in ex.map(process_one, items):
            if success:
                ok += 1
                print(f"  OK   {key} ({msg})")
            else:
                fail.append((key, msg))
                print(f"  FAIL {key}: {msg}")

    print(f"\nResumen: {ok}/{len(items)} OK, {len(fail)} fallos.")
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
