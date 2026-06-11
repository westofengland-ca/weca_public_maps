import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd

CONFIG_KEYS = (
    "MAP_PROVIDER",
    "MAPBOX_STYLE_URL",
    "MAPBOX_ACCESS_TOKEN",
    "OS_VTS_API_ENDPOINT",
    "OS_VTS_STYLE_URL",
)

MAP_DIR = Path(__file__).resolve().parents[1]  # maps/investments/
ROOT = MAP_DIR.parents[1]  # repo root
ENV_PATH = ROOT / ".env"
CSV_PATH = MAP_DIR / "data" / "locations.csv"
GEOJSON_PATH = ROOT / "shared_data" / "mca_uas_4326.geojson"
BOUNDARIES_OUTPUT_PATH = MAP_DIR / "data" / "ua_boundaries.geojson"
HTML_PATH = MAP_DIR / "index.html"
CONFIG_LOCAL_PATH = MAP_DIR / "config.local.js"
OS_VTS_BASE = "https://api.os.uk/maps/vector/v1/vts"
COORDINATE_DECIMALS = 5

LOCATIONS_START = "    // >>> GENERATED_LOCATIONS"
LOCATIONS_END = "    // <<< GENERATED_LOCATIONS"
LOCATIONS_PATTERN = re.compile(
    re.escape(LOCATIONS_START) + r".*?" + re.escape(LOCATIONS_END),
    re.DOTALL,
)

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
    provider = env.get("MAP_PROVIDER", "mapbox").lower()
    if provider not in {"mapbox", "os"}:
        raise ValueError("MAP_PROVIDER must be 'mapbox' or 'os'")

    return {
        "provider": provider,
        "mapbox": {
            "styleUrl": env.get("MAPBOX_STYLE_URL", ""),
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
        features.append(
            {
                "type": "Feature",
                "properties": feature.get("properties", {}),
                "geometry": {
                    "type": feature["geometry"]["type"],
                    "coordinates": round_coordinates(
                        feature["geometry"]["coordinates"], COORDINATE_DECIMALS
                    ),
                },
            }
        )

    return {"type": "FeatureCollection", "features": features}


def write_boundaries_geojson(path: Path, geojson: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(geojson, separators=(",", ":")),
        encoding="utf-8",
    )


def locations_block(df: pd.DataFrame) -> str:
    rows = ",\n".join(
        f"      {json.dumps(record)}"
        for record in df.to_dict(orient="records")
    )
    return (
        f"{LOCATIONS_START}\n"
        f"    const LOCATIONS = [\n{rows}\n"
        f"    ];\n"
        f"{LOCATIONS_END}"
    )


def map_config_block(config: dict) -> str:
    config_json = json.dumps(config, indent=2).replace("\n", "\n    ")
    return f"{CONFIG_START}\n    const MAP_CONFIG = {config_json}\n{CONFIG_END}"


def main() -> None:
    env = load_config()
    df = pd.read_csv(CSV_PATH)
    config = build_map_config(env)
    boundaries = simplify_boundaries_geojson(GEOJSON_PATH)
    write_boundaries_geojson(BOUNDARIES_OUTPUT_PATH, boundaries)
    write_config_local(env)
    html = HTML_PATH.read_text(encoding="utf-8")

    if not LOCATIONS_PATTERN.search(html):
        raise ValueError(f"Location markers not found in {HTML_PATH}")
    if not CONFIG_PATTERN.search(html):
        raise ValueError(f"Map config markers not found in {HTML_PATH}")

    html = LOCATIONS_PATTERN.sub(locations_block(df), html, count=1)
    html = CONFIG_PATTERN.sub(map_config_block(config), html, count=1)
    HTML_PATH.write_text(html, encoding="utf-8")

    output_kb = BOUNDARIES_OUTPUT_PATH.stat().st_size / 1024
    html_kb = HTML_PATH.stat().st_size / 1024
    print(f"Updated {len(df)} locations in {HTML_PATH}")
    print(
        f"Wrote {len(boundaries['features'])} boundaries to "
        f"{BOUNDARIES_OUTPUT_PATH} ({output_kb:.1f} KB)"
    )
    print(f"Wrote secrets to {CONFIG_LOCAL_PATH} (gitignored)")
    print(f"HTML size: {html_kb:.1f} KB")
    print(f"Basemap provider: {config['provider']}")


if __name__ == "__main__":
    main()
