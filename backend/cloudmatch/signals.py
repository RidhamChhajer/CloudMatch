"""Persisted CPU/memory prices; no invented throughput or cloud performance scores."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from threading import Lock
import httpx
import yaml
from sqlalchemy import select
from .database import SignalCache, now
from .pricing import fetch_price
from .cloud_jobs import resource_profile


def read_yaml(path):
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def age_seconds(timestamp):
    return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(timestamp.replace("Z", "+00:00"))).total_seconds())


class SignalService:
    def __init__(self, directory, sessions=None, settings=None):
        self.catalog = read_yaml(directory / "provider_catalog.yaml")
        self.sessions, self.settings = sessions, settings
        self.cache = {}
        self.lock, self.refresh_lock = Lock(), Lock()

    def load(self):
        if self.sessions:
            with self.sessions() as session:
                self.cache = {r.candidate_id: r.snapshot for r in session.scalars(select(SignalCache))}

    def refresh(self):
        if not self.refresh_lock.acquire(blocking=False):
            return
        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(self._refresh_candidate, self.catalog))
        finally:
            self.refresh_lock.release()

    def _refresh_candidate(self, candidate):
        identifier = candidate["id"]
        with self.lock:
            saved = deepcopy(self.cache.get(identifier, {}))
        with httpx.Client(timeout=self.settings.signal_timeout_seconds, follow_redirects=False) as client:
            try:
                rates, source = fetch_price(client, candidate["provider"], candidate["region"], self.settings)
                saved["price"] = {"rates": rates, "source_url": source, "observed_at": now()}
                saved.pop("price_error", None)
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                saved["price_error"] = "Price refresh failed. Check catalog configuration/connectivity; old or sample rates cannot enable a paid plan."
        saved["attempted_at"] = now()
        if self.sessions:
            with self.sessions() as session:
                session.merge(SignalCache(candidate_id=identifier, snapshot=saved))
                session.commit()
        with self.lock:
            self.cache[identifier] = saved

    def candidates(self, workload):
        with self.lock:
            cache = deepcopy(self.cache)
        result = []
        for entry in self.catalog:
            allocated, rejection = None, None
            try:
                allocated = resource_profile(entry["provider"], workload.cpu_cores, workload.memory_gb)
            except ValueError as error:
                rejection = str(error)
            cached = cache.get(entry["id"], {})
            price = cached.get("price")
            cost = None
            if price and allocated:
                rates = price["rates"]
                rate = Decimal(str(allocated["cpu_cores"])) * Decimal(str(rates["cpu_hour"])) + Decimal(str(allocated["memory_gb"])) * Decimal(str(rates["memory_gb_hour"]))
                cost = float(rate * Decimal(workload.estimated_minutes) / 60)
            result.append({**entry, "cost": cost, "allocated_resources": allocated, "rejection_reason": rejection,
                "signal_source": "public_price_api" if price else "unavailable", "provenance": {"cost": {
                    "source": "public_price_api" if price else "unavailable",
                    "observed_at": price["observed_at"] if price else None,
                    "source_url": price["source_url"] if price else None,
                    "stale": age_seconds(price["observed_at"]) > self.settings.signal_cache_seconds if price and self.settings else True,
                    "refresh_error": cached.get("price_error")}}})
        return result
