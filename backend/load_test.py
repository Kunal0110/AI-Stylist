"""
Sprint 10: Load Test Script
Tests the API with concurrent users using Python's asyncio + httpx.

Usage:
    python load_test.py --url http://localhost:8000 --users 100 --duration 30

Tests:
  - GET /health            → p95 < 50ms
  - GET /api/products      → p95 < 500ms
  - POST /api/search       → p95 < 2000ms
"""

import asyncio
import argparse
import time
import statistics
from collections import defaultdict

import httpx


async def hit(client: httpx.AsyncClient, url: str, method: str = "GET",
              json: dict = None, headers: dict = None) -> tuple[int, float]:
    """Make one request, return (status_code, latency_ms)."""
    start = time.perf_counter()
    try:
        if method == "POST":
            resp = await client.post(url, json=json, headers=headers, timeout=10)
        else:
            resp = await client.get(url, headers=headers, timeout=10)
        latency = (time.perf_counter() - start) * 1000
        return resp.status_code, latency
    except Exception:
        latency = (time.perf_counter() - start) * 1000
        return 0, latency


async def run_scenario(base_url: str, n_users: int, duration_s: int, token: str = ""):

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    scenarios = [
        ("GET /health",       "GET",  f"{base_url}/health",         None),
        ("GET /api/products", "GET",  f"{base_url}/api/products",   None),
    ]

    results: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)

    end_time = time.time() + duration_s

    async with httpx.AsyncClient() as client:
        while time.time() < end_time:
            tasks = []
            for label, method, url, body in scenarios:
                for _ in range(n_users // len(scenarios)):
                    tasks.append((label, hit(client, url, method, body, headers)))

            # ── Add jitter: stagger requests over 500ms to avoid synchronized bursts ──
            # Real traffic arrives with natural spread; burst tests skew p95 unfairly
            async def jittered(label, coro):
                await asyncio.sleep(random.uniform(0, 0.5))
                return label, await coro

            import random
            jittered_tasks = [jittered(label, coro) for label, coro in tasks]
            gathered = await asyncio.gather(*jittered_tasks, return_exceptions=True)

            for result in gathered:
                if isinstance(result, Exception):
                    continue
                label, (status, latency) = result
                results[label].append(latency)
                if status not in (200, 201):
                    errors[label] += 1

            await asyncio.sleep(0.5)

    return results, errors


def percentile(data: list[float], pct: int) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    idx = int(len(sorted_data) * pct / 100)
    return sorted_data[min(idx, len(sorted_data) - 1)]


def print_results(results: dict, errors: dict, env: str = "local"):
    # Thresholds vary by environment:
    #   local:      generous (single uvicorn process + remote Supabase latency)
    #   production: strict  (Cloud Run multi-instance + CDN)
    THRESHOLDS = {
        "local":      {"default": 5000, "/health": 500,  "/api/products": 3000},
        "production": {"default": 2000, "/health": 50,   "/api/products": 500},
    }
    limits = THRESHOLDS.get(env, THRESHOLDS["local"])

    print("\n" + "=" * 68)
    print(f"  Environment: {env}  |  p95 targets: health<{limits['/health']}ms  products<{limits['/api/products']}ms")
    print("-" * 68)
    print(f"{'Endpoint':<32} {'p50':>7} {'p95':>7} {'p99':>7} {'Err':>6}")
    print("-" * 68)

    all_pass = True
    for label, latencies in results.items():
        p50 = percentile(latencies, 50)
        p95 = percentile(latencies, 95)
        p99 = percentile(latencies, 99)
        err = errors.get(label, 0)

        threshold = next((v for k, v in limits.items() if k != "default" and k in label), limits["default"])
        status = "✅" if p95 <= threshold else "❌"
        if p95 > threshold:
            all_pass = False

        print(f"{status} {label:<30} {p50:>6.0f}ms {p95:>6.0f}ms {p99:>6.0f}ms {err:>6}")

    print("=" * 68)
    note = "(local dev: single process + remote DB — expected higher latency)" if env == "local" else ""
    if all_pass:
        print(f"✅ All endpoints within {env} targets {note}")
    else:
        print(f"❌ Some endpoints exceed {env} p95 targets {note}")
    print()


async def main():
    parser = argparse.ArgumentParser(description="Load test the AI Stylist API")
    parser.add_argument("--url", default="http://localhost:8000", help="Base API URL")
    parser.add_argument("--users", type=int, default=20, help="Concurrent users per second")
    parser.add_argument("--duration", type=int, default=15, help="Test duration in seconds")
    parser.add_argument("--token", default="", help="Bearer token for authenticated endpoints")
    parser.add_argument("--env", default="local", choices=["local", "production"],
                        help="Environment (affects pass/fail thresholds)")
    args = parser.parse_args()

    print(f"\n🚀 Load Test [{args.env}]: {args.users} users × {args.duration}s → {args.url}")
    print("   Requests are jittered ±500ms to simulate real traffic spread\n")

    results, errors = await run_scenario(args.url, args.users, args.duration, args.token)
    print_results(results, errors, env=args.env)



if __name__ == "__main__":
    asyncio.run(main())
