"""Public list-price readers. No SDK or cloud credentials are needed."""
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse


def positive_rate(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("Invalid price") from error
    if not result.is_finite() or result <= 0:
        raise ValueError("Invalid or missing positive price")
    return float(result)


def parse_aws(document, region):
    rates = {}
    for sku, product in document["products"].items():
        attrs = product["attributes"]
        usage = attrs.get("usagetype", "")
        if attrs.get("regionCode") != region:
            continue
        factor = "cpu_hour" if usage.endswith("-Fargate-vCPU-Hours:perCPU") else "memory_gb_hour" if usage.endswith("-Fargate-GB-Hours") else None
        if not factor:
            continue
        dimensions = [d for term in document["terms"]["OnDemand"].get(sku, {}).values() for d in term["priceDimensions"].values()
                      if d.get("beginRange") == "0" and d.get("unit") in ("hours", "Hrs", "GB-Hrs")]
        if len(dimensions) != 1 or factor in rates:
            raise ValueError("Ambiguous Fargate price dimension")
        rates[factor] = positive_rate(dimensions[0]["pricePerUnit"]["USD"])
    if set(rates) != {"cpu_hour", "memory_gb_hour"}:
        raise ValueError("Required Linux x86 Fargate price meters were not found")
    return rates


def parse_azure(items, region):
    rates = {}
    for meter, factor, unit in [("Standard vCPU Active Usage", "cpu_hour", "1 Second"), ("Standard Memory Active Usage", "memory_gb_hour", "1 GiB Second")]:
        matched = [item for item in items if item.get("meterName") == meter and item.get("armRegionName") == region
                   and item.get("currencyCode") == "USD" and item.get("type") == "Consumption"
                   and item.get("unitOfMeasure") == unit and item.get("tierMinimumUnits") == 0
                   and item.get("isPrimaryMeterRegion") is True]
        if len(matched) != 1:
            raise ValueError("Missing or ambiguous Azure active consumption meter")
        rates[factor] = positive_rate(Decimal(str(matched[0]["retailPrice"])) * 3600)
    return rates


def fetch_price(client, provider, region, settings=None):
    if provider == "ibm":
        deployments = {"us-south": "us-south85303", "eu-de": "eu-de94291", "jp-tok": "jp-tok71298"}
        if region not in deployments:
            raise ValueError("Unsupported IBM Code Engine pricing region")
        url = "https://globalcatalog.cloud.ibm.com/api/v1/814fb158-af9c-4d3c-a06b-c7da42392845:" + deployments[region] + "/pricing"
        response = client.get(url)
        response.raise_for_status()
        return parse_ibm(response.json(), region), url
    if provider == "gcp":
        key = settings.gcp_api_key.get_secret_value() if settings else ""
        meters = settings.gcp_price_meters.get(region, {}) if settings else {}
        if not key or not all(meters.get(k) for k in ("service", "cpu_sku", "memory_sku")):
            raise ValueError("GCP catalog key and regional meter IDs are required")
        import re
        if any(not re.fullmatch(r"[A-Z0-9-]+", meters[k]) for k in ("service", "cpu_sku", "memory_sku")):
            raise ValueError("Invalid GCP catalog identifiers")
        url = f"https://cloudbilling.googleapis.com/v1/services/{meters['service']}/skus"
        skus, token = [], None
        for _ in range(20):
            response = client.get(url, headers={"X-Goog-Api-Key": key}, params={"currencyCode": "USD", "pageSize": 5000, **({"pageToken": token} if token else {})})
            response.raise_for_status()
            page = response.json()
            skus.extend(page.get("skus", []))
            token = page.get("nextPageToken")
            if not token:
                return parse_gcp(skus, region, meters), url
        raise ValueError("GCP catalog pagination limit exceeded")
    if provider == "aws":
        url = f"https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECS/current/{region}/index.json"
        response = client.get(url)
        response.raise_for_status()
        return parse_aws(response.json(), region), url
    if provider == "azure":
        url = "https://prices.azure.com/api/retail/prices"
        params = {"$filter": f"serviceName eq 'Azure Container Apps' and armRegionName eq '{region}'", "currencyCode": "'USD'"}
        items = []
        for _ in range(10):
            response = client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            items.extend(data["Items"])
            next_url = data.get("NextPageLink")
            if not next_url:
                return parse_azure(items, region), "https://prices.azure.com/api/retail/prices"
            parsed = urlparse(next_url)
            if parsed.scheme != "https" or parsed.hostname != "prices.azure.com":
                raise ValueError("Untrusted pricing pagination URL")
            url, params = next_url, None
        raise ValueError("Pricing pagination limit exceeded")
    raise ValueError("Unsupported provider pricing")


def parse_ibm(document, region):
    from datetime import datetime, timezone
    current = datetime.now(timezone.utc)
    def effective(value):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    # Catalog type "free" can include paid usage meters; validate the actual unit prices below.
    if (document.get("deployment_region") != region
            or not effective(document["effective_from"]) <= current < effective(document["effective_until"])):
        raise ValueError("IBM prices must be currently effective in the requested region")
    rates = {}
    for meter, factor, unit, scale in [
        ("multi-tenant-vCPU-hour", "cpu_hour", "VIRTUAL-PROCESSOR-CORE-HOUR", Decimal(1)),
        ("multi-tenant-GB-hour", "memory_gb_hour", "GIGABYTE-HOUR", Decimal(2 ** 30) / (10 ** 9)),
    ]:
        matches = [m for m in document["metrics"] if m.get("metric_id") == meter and m.get("scope") == "DEFAULT"
                   and effective(m["effective_from"]) <= current < effective(m["effective_until"])]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous IBM job price meter")
        metric = matches[0]
        amounts = [a for a in metric["amounts"] if a.get("country") == "USA" and a.get("currency") == "USD"]
        if (metric.get("charge_unit") != unit or metric.get("charge_unit_quantity") != 1 or metric.get("tier_model") != "Linear Tier"
                or len(amounts) != 1 or len(amounts[0]["prices"]) != 1 or amounts[0]["prices"][0].get("quantity_tier") != 1):
            raise ValueError("Unsupported IBM billing currency, unit or price tiers")
        rates[factor] = positive_rate(Decimal(str(amounts[0]["prices"][0]["price"])) * scale)
    return rates


def parse_gcp(skus, region, meters):
    from datetime import datetime, timezone
    rates = {}
    for factor, meter_key, unit in [("cpu_hour", "cpu_sku", "s"), ("memory_gb_hour", "memory_sku", "GiBy.s")]:
        matches = [s for s in skus if s.get("skuId") == meters[meter_key] and region in s.get("serviceRegions", [])]
        if len(matches) != 1 or matches[0].get("category", {}).get("usageType") != "OnDemand":
            raise ValueError("Missing or ambiguous regional on-demand GCP meter")
        prices = [p for p in matches[0].get("pricingInfo", []) if datetime.fromisoformat(p["effectiveTime"].replace("Z", "+00:00")) <= datetime.now(timezone.utc)]
        if not prices:
            raise ValueError("No currently effective GCP price")
        expression = max(prices, key=lambda p: p["effectiveTime"])["pricingExpression"]
        tiers = expression["tieredRates"]
        # Tiered/free allocations need account usage information to estimate correctly.
        if expression["usageUnit"] != unit or len(tiers) != 1 or tiers[0]["startUsageAmount"] != 0:
            raise ValueError("Unsupported GCP billing unit or tier structure")
        price = tiers[0]["unitPrice"]
        if price["currencyCode"] != "USD":
            raise ValueError("GCP price must use USD")
        rates[factor] = positive_rate((Decimal(price.get("units", "0")) + Decimal(price.get("nanos", 0)) / 1000000000) * 3600)
    return rates
