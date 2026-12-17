"""Abstract protocol for Satellite EO providers."""
from __future__ import annotations

from typing import Optional, Protocol


class SatelliteProvider(Protocol):
    mode: str

    def analyze_city(self, city_info: dict) -> dict:
        ...

    def get_historical_trend(self, city_info: dict, years: list[int] | None = None) -> dict:
        ...

    def get_seasonal_data(self, city_info: dict, year: int = 2024) -> dict:
        ...

    def inspect_point(
        self,
        city_info: dict,
        lat: float,
        lng: float,
        context: Optional[dict] = None,
    ) -> dict:
        ...
