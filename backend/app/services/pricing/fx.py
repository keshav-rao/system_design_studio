"""European Central Bank daily reference rates, for showing rupees beside dollars."""

from __future__ import annotations

import re

import httpx

from app.services.pricing.base import Job, Quote, SourceError, decimal

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
REGION = "global"


def parse(xml: str) -> list[Quote]:
    rates = dict(re.findall(r"currency=['\"]([A-Z]{3})['\"]\s+rate=['\"]([\d.]+)", xml))
    day = re.search(r"time=['\"]([\d-]+)", xml)
    usd, inr = decimal(rates.get("USD")), decimal(rates.get("INR"))
    if not usd or not inr or not day:
        raise SourceError("The European Central Bank file was incomplete")
    return [Quote(
        service="ECB", resource="fx.INR", sku="EURUSD/EURINR", unit="INR per USD",
        price=inr / usd, description=f"ECB reference rate of {day[1]}", source=URL,
    )]


def _fetch(_etag: str | None) -> tuple[list[Quote], str | None]:
    try:
        res = httpx.get(URL, timeout=30)
        res.raise_for_status()
    except httpx.HTTPError as e:
        raise SourceError("The European Central Bank could not be reached") from e
    return parse(res.text), None


def jobs() -> list[Job]:
    return [Job("ecb", "ECB", REGION, frozenset({"fx.INR"}), _fetch)]
