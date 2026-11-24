from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Disaster Risk Intelligence backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Disaster Risk Intelligence"
    app_version: str = "0.1.0"
    environment: str = "local"
    debug: bool = False

    api_prefix: str = "/api/v1"
    allowed_origins: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    postgis_url: str = (
        "postgresql+psycopg://disaster:disaster@localhost:5432/disaster_risk"
    )
    building_exposure_backend: Literal["postgis", "file", "disabled"] = "postgis"
    road_exposure_enabled: bool = False
    road_exposure_table: str = "mumbai_suburban_roads"
    redis_url: str = "redis://localhost:6379/0"

    default_hazard: str = "flood"
    risk_engine_version: str = "0.1.0"
    flood_elevation_risk: float = 0.0
    flood_rainfall_risk: float = 0.0
    flood_extent_risk: float = 0.0
    flood_river_proximity_risk: float = 0.0
    flood_historical_risk: float = 0.0
    flood_affected_area_sq_km: float | None = None

    # Dataset paths — override via environment variables for other cities
    dem_path: str = "data/dem/mumbai/srtm/srtm_mumbai.tif"
    rainfall_total_path: str = "data/rainfall/mumbai_imerg_total_rainfall_jul_aug_2024.tif"
    rainfall_max_daily_path: str = "data/rainfall/mumbai_imerg_max_daily_rainfall_jul_aug_2024.tif"
    flood_extent_path: str = "data/flood_extent/mumbai_s1_flood_extent.tif"
    river_network_path: str = "data/rivers/mumbai_hydrosheds_river_network.geojson"
    historical_flood_dir: str = "data/historical_flood"
    population_path: str = "data/population/ind_pop_2024_UC_100m_R2024A_v1.tif"
    building_footprints_path: str = "data/buildings/mumbai_building_footprints.geojson"
    building_table: str = "mumbai_building_footprints"
    flood_table: str = "mumbai_s1_flood_extent"
    railway_table: str = "mumbai_suburban_railway"
    poi_table: str = "mumbai_suburban_poi"
    district_name: str = "Mumbai Suburban"

    json_logs: bool = True
    log_level: str = "INFO"

    llm_provider: str = "grok"
    llm_fallbacks: str = "gemini,ollama"

    rag_base_url: str = "http://127.0.0.1:8001"
    rag_api_token: str = ""
    enable_rag_document_admin_api: bool = False
    rag_document_upload_max_bytes: int = 20 * 1024 * 1024

    @property
    def origins(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]

    @property
    def fallback_providers(self) -> list[str]:
        return [item.strip() for item in self.llm_fallbacks.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
