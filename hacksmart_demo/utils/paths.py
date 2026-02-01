import os
from pathlib import Path

# Project Root (one level up from utils/)
# __file__ is project_root/utils/paths.py
ROOT_DIR = Path(__file__).parent.parent.absolute()

# Directories
ASSETS_DIR = ROOT_DIR / "assets"
DATA_DIR = ROOT_DIR / "data"
CORE_DIR = ROOT_DIR / "core"

# Asset Files
LOGO_PATH = ASSETS_DIR / "greenswap_logo.png"
LOGO_HD_PATH = ASSETS_DIR / "greenswap_logo_hd.png"
LOGO_PIXEL_PATH = ASSETS_DIR / "greenswap_logo_pixel.png"

# Data Files
STATIONS_FILE = DATA_DIR / "stations.json"
HACKSMART_FRONTEND_XLSX = DATA_DIR / "hacksmart_frontend.xlsx"
FULL_DATASET_CSV = DATA_DIR / "full_dataset.csv"
DELHI_BOUNDARY = DATA_DIR / "delhi_boundary.geojson"
DELHI_POIS = DATA_DIR / "delhi_pois.geojson"
DEMAND_CSV = DATA_DIR / "demand.csv"
TOPOLOGY_CSV = DATA_DIR / "topology.csv"

def get_asset_path(filename: str) -> Path:
    return ASSETS_DIR / filename

def get_data_path(filename: str) -> Path:
    return DATA_DIR / filename
