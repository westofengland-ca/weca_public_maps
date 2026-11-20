import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

MAP_PROVIDER = "mapbox"
MAPBOX_STYLE_URL_KEY = "MAPBOX_STYLE_URL_LIGHT"

CONFIG_KEYS = (
    MAPBOX_STYLE_URL_KEY,
    "MAPBOX_ACCESS_TOKEN",
    "OS_VTS_API_ENDPOINT",
    "OS_VTS_STYLE_URL",
)

MAP_DIR = Path(__file__).resolve().parents[1]  # maps/bandl_fund/
ROOT = MAP_DIR.parents[1]  # repo root
ENV_PATH = ROOT / ".env"
STOPS_SOURCE_PATH = MAP_DIR / "data" / "bandl_proposed_stops_no_nsc_4326.geojson"
STOPS_OUTPUT_PATH = MAP_DIR / "data" / "proposed_stops.geojson"
GEOJSON_PATH = ROOT / "shared_data" / "mca_uas_4326.geojson"
BOUNDARIES_OUTPUT_PATH = MAP_DIR / "data" / "ua_boundaries.geojson"
HTML_PATH = MAP_DIR / "index.html"
CONFIG_LOCAL_PATH = MAP_DIR / "config.local.js"
OS_VTS_BASE = "https://api.os.uk/maps/vector/v1/vts"
COORDINATE_DECIMALS = 5
EXCLUDED_UA_NAMES = frozenset({"North Somerset"})

CONFIG_START = "    // >>> GENERATED_MAP_CONFIG"
CONFIG_END = "    // <<< GENERATED_MAP_CONFIG"
CONFIG_PATTERN = re.compile(
    re.escape(CONFIG_START) + r".*?" + re.escape(CONFIG_END),
    re.DOTALL,
)


def load_env_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip()
    return env


def load_config() -> dict[str, str]:
    config = load_env_file(ENV_PATH)
    for key in CONFIG_KEYS:
        if os.environ.get(key):
            config[key] = os.environ[key]

    if not config.get("MAPBOX_ACCESS_TOKEN") and not config.get("OS_VTS_API_ENDPOINT"):
        raise FileNotFoundError(
            f"API keys not found. Copy .env.example to {ENV_PATH} for local builds, "
            "or set MAPBOX_ACCESS_TOKEN / OS_VTS_API_ENDPOINT in the environment."
        )
    return config


def parse_os_api_key(endpoint: str) -> str:
    if not endpoint:
        return ""
    return parse_qs(urlparse(endpoint).query).get("key", [""])[0]


def build_map_config(env: dict[str, str]) -> dict:
    return {
        "provider": MAP_PROVIDER,
        "mapbox": {
            "styleUrl": env.get(MAPBOX_STYLE_URL_KEY, ""),
        },
        "os": {
            "styleUrl": env.get("OS_VTS_STYLE_URL", ""),
            "vtsBase": OS_VTS_BASE,
        },
    }


def write_config_local(env: dict[str, str]) -> None:
    secrets = {
        "mapboxAccessToken": env.get("MAPBOX_ACCESS_TOKEN", ""),
        "osApiKey": parse_os_api_key(env.get("OS_VTS_API_ENDPOINT", "")),
    }
    CONFIG_LOCAL_PATH.write_text(
        "window.MAP_SECRETS = "
        + json.dumps(secrets, indent=2)
        + ";\n",
        encoding="utf-8",
    )


def round_coordinates(coordinates, decimals: int):
    if isinstance(coordinates[0], (int, float)):
        return [
            round(coordinates[0], decimals),
            round(coordinates[1], decimals),
        ]
    return [round_coordinates(part, decimals) for part in coordinates]


def simplify_boundaries_geojson(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    features = []
    for feature in data["features"]:
        name = feature.get("properties", {}).get("name", "")
        if name in EXCLUDED_UA_NAMES:
            continue
        features.append({
            "type": "Feature",
            "properties": feature.get("properties", {}),
            "geometry": {
                "type": feature["geometry"]["type"],
                "coordinates": round_coordinates(
                    feature["geometry"]["coordinates"], COORDINATE_DECIMALS
                ),
            },
        })
    return {"type": "FeatureCollection", "features": features}


def wrap_label(text: str, width: int = 20) -> str:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= width:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines)


def ring_area(ring: list) -> float:
    area = 0.0
    for i in range(len(ring) - 1):
        x0, y0 = ring[i]
        x1, y1 = ring[i + 1]
        area += x0 * y1 - x1 * y0
    return abs(area) * 0.5


def ring_centroid(ring: list) -> list[float]:
    signed_area = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(ring) - 1):
        x0, y0 = ring[i]
        x1, y1 = ring[i + 1]
        cross = x0 * y1 - x1 * y0
        signed_area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if signed_area == 0:
        return [ring[0][0], ring[0][1]]
    signed_area *= 0.5
    return [cx / (6 * signed_area), cy / (6 * signed_area)]


def feature_centroid(geometry: dict) -> list[float]:
    geom_type = geometry["type"]
    coords = geometry["coordinates"]
    if geom_type == "Polygon":
        return ring_centroid(coords[0])
    if geom_type == "MultiPolygon":
        largest = max(coords, key=lambda poly: ring_area(poly[0]))
        return ring_centroid(largest[0])
    raise ValueError(f"Unsupported geometry type for centroid: {geom_type}")


def enrich_boundaries(boundaries: dict) -> dict:
    features = []
    for feature in boundaries["features"]:
        name = feature["properties"].get("name", "")
        centroid = feature_centroid(feature["geometry"])
        properties = {
            **feature["properties"],
            "label": wrap_label(name),
            "centroid_lon": round(centroid[0], COORDINATE_DECIMALS),
            "centroid_lat": round(centroid[1], COORDINATE_DECIMALS),
        }
        features.append({
            "type": "Feature",
            "properties": properties,
            "geometry": feature["geometry"],
        })
    return {"type": "FeatureCollection", "features": features}


def write_geojson(path: Path, geojson: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(geojson, separators=(",", ":")),
        encoding="utf-8",
    )


def prepare_stops(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    features = []

    for index, feature in enumerate(data.get("features", []), start=1):
        geometry = feature.get("geometry", {})
        if geometry.get("type") != "Point":
            continue
        features.append({
            "type": "Feature",
            "properties": {
                **feature.get("properties", {}),
                "stop_uid": index,
            },
            "geometry": {
                "type": "Point",
                "coordinates": round_coordinates(
                    geometry["coordinates"][:2], COORDINATE_DECIMALS
                ),
            },
        })

    return {"type": "FeatureCollection", "features": features}


def map_config_block(config: dict) -> str:
    config_json = json.dumps(config, indent=2).replace("\n", "\n    ")
    return f"{CONFIG_START}\n    const MAP_CONFIG = {config_json}\n{CONFIG_END}"


def main() -> None:
    env = load_config()
    config = build_map_config(env)
    boundaries = enrich_boundaries(simplify_boundaries_geojson(GEOJSON_PATH))
    if not STOPS_SOURCE_PATH.exists():
        raise FileNotFoundError(f"Stops source not found: {STOPS_SOURCE_PATH}")
    stops = prepare_stops(STOPS_SOURCE_PATH)

    write_geojson(BOUNDARIES_OUTPUT_PATH, boundaries)
    write_geojson(STOPS_OUTPUT_PATH, stops)
    write_config_local(env)

    html = HTML_PATH.read_text(encoding="utf-8")
    if not CONFIG_PATTERN.search(html):
        raise ValueError(f"Map config marker not found in {HTML_PATH}")
    html = CONFIG_PATTERN.sub(map_config_block(config), html, count=1)
    HTML_PATH.write_text(html, encoding="utf-8")

    print(f"Wrote {len(boundaries['features'])} boundaries to {BOUNDARIES_OUTPUT_PATH}")
    print(f"Wrote {len(stops['features'])} stops to {STOPS_OUTPUT_PATH}")
    print(f"Wrote secrets to {CONFIG_LOCAL_PATH} (gitignored)")
    print(f"Basemap provider: {config['provider']}, style: {MAPBOX_STYLE_URL_KEY}")


if __name__ == "__main__":
    main()
