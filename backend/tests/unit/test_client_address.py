"""Which address the per-address limits are kept against."""

import pytest
from starlette.requests import Request

from app.ratelimit import client_address

HEADER = "CloudFront-Viewer-Address"


def request(headers: dict[str, str], peer: str = "10.0.1.7") -> Request:
    return Request(
        {
            "type": "http",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": (peer, 40000),
        }
    )


def test_the_peer_is_used_when_no_header_is_named() -> None:
    assert client_address(request({HEADER: "203.0.113.9:5555"})) == "10.0.1.7"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("203.0.113.9:46532", "203.0.113.9"),
        ("[2001:db8::1]:46532", "2001:db8::1"),
        ("2001:db8::1:46532", "2001:db8::1"),
    ],
)
def test_the_named_header_gives_the_visitors_address(value: str, expected: str) -> None:
    assert client_address(request({HEADER: value}), HEADER) == expected


@pytest.mark.parametrize("value", ["", "garbage", "999.1.1.1:80", "not-an-ip:80", ":"])
def test_a_header_that_is_not_an_address_falls_back_to_the_peer(value: str) -> None:
    assert client_address(request({HEADER: value}), HEADER) == "10.0.1.7"


def test_a_missing_header_falls_back_to_the_peer() -> None:
    assert client_address(request({}), HEADER) == "10.0.1.7"


def test_another_header_a_visitor_can_send_is_ignored() -> None:
    forged = request({"X-Forwarded-For": "198.51.100.1", HEADER: "203.0.113.9:1"})
    assert client_address(forged, HEADER) == "203.0.113.9"
