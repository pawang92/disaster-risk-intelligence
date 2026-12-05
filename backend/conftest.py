"""Optional PROJ configuration for geospatial backend tests.

The RAG test environment does not install pyproj, but pytest discovers this
parent conftest when collecting tests under backend/rag. Keep pyproj optional
here and only override PROJ data when a valid directory is configured.
"""

import os
from pathlib import Path

try:
    import pyproj
except ImportError:
    pyproj = None

if pyproj is not None:
    configured_proj_data = os.environ.get("PROJ_DATA") or os.environ.get("PROJ_LIB")

    # Do not force a Windows-only path on Linux CI runners. Developers may
    # provide their own PROJ data directory through the environment.
    if configured_proj_data and Path(configured_proj_data).is_dir():
        os.environ["PROJ_DATA"] = configured_proj_data
        os.environ["PROJ_LIB"] = configured_proj_data
        pyproj.datadir.set_data_dir(configured_proj_data)
