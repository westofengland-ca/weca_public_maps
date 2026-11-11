# weca_public_maps
A repository to hold all public web maps, for hosting as iframes across our websites.

## rules

* slick, quick, crisp maps
* non-sensitive data
* opensource mapping libraries (MapLibre prefered)
* Vector tile basemaps preferred (utilise free MapBox, or OS Vector Tile API basemaps)
* hosted on GitHub Pages
* folder per map project, in `maps/`
* project data in `maps/*project name*/data`
* project scripts in `maps/*project name*/scripts`
* common shared data in root `shared_data` (boundaries, POIs etc) to be used across projects
* use `uv` for python `.venv` management
* all data should be EPSG:4326 where possible to avoid re-projection overhead, and use lat lon coordinates


## local server can be run with:
* `cd maps/<project name>`
* `uv run python -m http.server 8000`

## branding

### G.S. colours
* Yellow. HEX: #FFF200
* Purple. HEX: #590075
* Charcoal. HEX: #58595b


### G.S. font
font-family: 'Avenir';
font-style: normal;
font-weight: 500;
