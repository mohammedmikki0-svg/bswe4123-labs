"""Check the three services every two seconds."""

import time

import httpx

services = {
    "8001": "http://localhost:8001/health",
    "8002": "http://localhost:8002/health",
    "8003": "http://localhost:8003/health",
}

interval = 2                 # Seconds between rounds
request_timeout = 1.2       # Seconds to wait for one response
slow_after_ms = 500         # More than 500 ms means SLOW
max_failures = 3            # Three missed checks mean DOWN

failed_checks = {port: 0 for port in services}


def check_service(client, port, url):
    start = time.perf_counter()
    try:
        response = client.get(url)
        response.raise_for_status()
        if response.json().get("status") != "ok":
            raise ValueError("Unexpected health result")
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError):
        failed_checks[port] += 1
        count = failed_checks[port]
        if count >= max_failures:
            return f"{port}: DOWN ({count} failed)"
        return f"{port}: SUSPECT ({count}/{max_failures} failed)"

    failed_checks[port] = 0
    response_ms = (time.perf_counter() - start) * 1000
    status = "SLOW" if response_ms > slow_after_ms else "UP"
    return f"{port}: {status} ({response_ms:.1f} ms)"


def main():
    next_round = time.monotonic()

    with httpx.Client(timeout=request_timeout) as client:
        try:
            while True:
                results = [
                    check_service(client, port, url)
                    for port, url in services.items()
                ]
                print(" | ".join(results), flush=True)
                next_round += interval
                time.sleep(max(0, next_round - time.monotonic()))
        except KeyboardInterrupt:
            print("Monitor stopped.")


if __name__ == "__main__":
    main()
