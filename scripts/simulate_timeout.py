"""
Phase 6, Scenario 9: API timeout.

This deliberately doesn't add a new chaos toggle -- a timeout isn't
something the SERVER does, it's a CLIENT-side decision to give up
waiting. So instead this script demonstrates the client side of the
story: call the app while /chaos/slow-query is active, using an httpx
client with a short timeout, and show that the client (correctly) gives
up rather than hanging forever.

Usage (with the app running, e.g. via docker-compose or uvicorn):
    python scripts/simulate_timeout.py
"""
import httpx

BASE_URL = "http://localhost:8000"


def main():
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as setup_client:
        # Make the server artificially slow (3s per query)
        setup_client.post("/chaos/slow-query", json={"milliseconds": 3000})
        order = setup_client.post("/orders").json()
        order_id = order["id"]

    print(f"Created order {order_id}. Server will take ~3s to respond to GET.")
    print("Calling with a 1s client-side timeout (should fail)...")

    try:
        with httpx.Client(base_url=BASE_URL, timeout=1.0) as client:
            client.get(f"/orders/{order_id}")
        print("UNEXPECTED: request did not time out")
    except httpx.TimeoutException:
        print("Got httpx.TimeoutException as expected -- this is what a real")
        print("caller sees during a slow-dependency incident: not an error")
        print("response, but no response at all within its patience budget.")

    # Clean up so this script can be re-run
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as cleanup_client:
        cleanup_client.post("/chaos/slow-query", json={"milliseconds": 0})
    print("\nReset slow-query chaos mode.")


if __name__ == "__main__":
    main()
