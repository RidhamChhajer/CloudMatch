from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from cloudmatch.database import Base
from cloudmatch.pricing import parse_aws, parse_azure, parse_gcp, fetch_price
from cloudmatch.schemas import WorkloadInput
from cloudmatch.signals import SignalService

CONFIG = Path(__file__).resolve().parents[2] / "config"


def aws_document():
    return {"products": {"cpu": {"attributes": {"regionCode": "ap-south-1", "usagetype": "APS3-Fargate-vCPU-Hours:perCPU"}}, "memory": {"attributes": {"regionCode": "ap-south-1", "usagetype": "APS3-Fargate-GB-Hours"}}},
            "terms": {"OnDemand": {key: {"term": {"priceDimensions": {"dimension": {"beginRange": "0", "unit": "hours", "pricePerUnit": {"USD": value}}}}} for key, value in [("cpu", "0.04"), ("memory", "0.005")]}}}


def test_aws_selects_exact_region_and_dimensions():
    document = aws_document()
    assert parse_aws(document, "ap-south-1") == {"cpu_hour": 0.04, "memory_gb_hour": 0.005}
    with pytest.raises(ValueError):
        parse_aws(document, "us-east-1")
    document["terms"]["OnDemand"]["cpu"]["term"]["priceDimensions"]["dimension"]["pricePerUnit"]["USD"] = "NaN"
    with pytest.raises(ValueError):
        parse_aws(document, "ap-south-1")


def test_azure_active_meters_and_seconds_conversion():
    base = dict(armRegionName="centralindia", currencyCode="USD", type="Consumption", tierMinimumUnits=0, isPrimaryMeterRegion=True)
    items = [{**base, "meterName": "Standard vCPU Active Usage", "unitOfMeasure": "1 Second", "retailPrice": 0.000024}, {**base, "meterName": "Standard Memory Active Usage", "unitOfMeasure": "1 GiB Second", "retailPrice": 0.000003}, {**base, "meterName": "Standard vCPU Idle Usage", "unitOfMeasure": "1 Second", "retailPrice": 0.000003}]
    assert parse_azure(items, "centralindia") == {"cpu_hour": 0.0864, "memory_gb_hour": 0.0108}
    with pytest.raises(ValueError):
        parse_azure(items + [items[0]], "centralindia")


def test_cache_survives_restart_and_failed_refresh(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'signals.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    settings = SimpleNamespace(signal_cache_seconds=900, signal_timeout_seconds=1)
    service = SignalService(CONFIG, sessions, settings)
    monkeypatch.setattr("cloudmatch.signals.fetch_price", lambda *args: ({"cpu_hour": .1, "memory_gb_hour": .01}, "https://example.com/prices"))
    service.refresh()
    reloaded = SignalService(CONFIG, sessions, settings)
    reloaded.load()
    job = WorkloadInput(name="cache", container_image="python:3.12-slim", estimated_minutes=60)
    before = reloaded.candidates(job)[0]
    assert before["cost"] == pytest.approx(.12)
    monkeypatch.setattr("cloudmatch.signals.fetch_price", lambda *args: (_ for _ in ()).throw(ValueError("failure")))
    reloaded.refresh()
    after = reloaded.candidates(job)[0]
    assert after["cost"] == before["cost"]
    assert after["provenance"]["cost"]["refresh_error"]
    reloaded.cache[after["id"]]["price"]["observed_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert reloaded.candidates(job)[0]["provenance"]["cost"]["stale"]
    reloaded.cache = {}
    missing = reloaded.candidates(job)[0]
    assert missing["signal_source"] == "unavailable" and missing["cost"] is None
    assert missing["provenance"]["cost"]["stale"]
    engine.dispose()


def test_gcp_meter_selection_units_and_region():
    meters = {"cpu_sku": "CPU", "memory_sku": "MEM"}
    def sku(identifier, unit, nanos):
        return {"skuId": identifier, "serviceRegions": ["asia-south1"], "category": {"usageType": "OnDemand"}, "pricingInfo": [{"effectiveTime": "2020-01-01T00:00:00Z", "pricingExpression": {"usageUnit": unit, "tieredRates": [{"startUsageAmount": 0, "unitPrice": {"currencyCode": "USD", "units": "0", "nanos": nanos}}]}}]}
    skus = [sku("CPU", "s", 24000), sku("MEM", "GiBy.s", 2500)]
    assert parse_gcp(skus, "asia-south1", meters) == {"cpu_hour": .0864, "memory_gb_hour": .009}
    with pytest.raises(ValueError):
        parse_gcp(skus, "us-central1", meters)
    skus[0]["pricingInfo"][0]["pricingExpression"]["usageUnit"] = "h"
    with pytest.raises(ValueError):
        parse_gcp(skus, "asia-south1", meters)


def test_gcp_missing_configuration_makes_no_network_request():
    def unexpected(request):
        raise AssertionError("No network request should occur without configuration")
    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        with pytest.raises(ValueError, match="required"):
            fetch_price(client, "gcp", "asia-south1")
