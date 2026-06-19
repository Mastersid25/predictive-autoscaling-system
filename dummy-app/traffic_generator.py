import requests
import threading
import random
import time

# Kubernetes service DNS
BASE_URL = "http://autoscaling-app"

URLS = [
    f"{BASE_URL}/home",
    f"{BASE_URL}/video",
    f"{BASE_URL}/quiz",
    f"{BASE_URL}/"
]

THREADS = 80


def hit():
    while True:
        try:
            r = requests.get(random.choice(URLS), timeout=2)

            if r.status_code != 200:
                print("Bad status:", r.status_code)

        except Exception as e:
            print("Error:", e)


def main():
    print("🚀 Traffic Generator Started")
    print("Target:", BASE_URL)
    print("Threads:", THREADS)
    print("Press CTRL+C to stop\n")

    for _ in range(THREADS):
        t = threading.Thread(target=hit, daemon=True)
        t.start()

    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
