"""The one place that builds points, because PostGIS wants longitude first."""

from typing import Any

from geoalchemy2 import WKTElement

SRID = 4326


def make_point(lat: float, lng: float) -> Any:
    """A WGS84 point for a GEOGRAPHY column. Arguments are (lat, lng), as people say them."""
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError(f"coordinates out of range: lat={lat}, lng={lng}")
    return WKTElement(f"POINT({lng} {lat})", srid=SRID)
