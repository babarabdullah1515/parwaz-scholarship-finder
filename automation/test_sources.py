
import time
import requests

from database import get_active_sources
from config import (
    REQUEST_TIMEOUT,
    REQUEST_DELAY,
    USER_AGENT,
)


def test_sources():
    sources = get_active_sources()

    successful = 0
    failed = 0

    print("=" * 50)
    print("PARWAZ AI 2.0 - SOURCE TESTING")
    print(f"Total active sources: {len(sources)}")
    print("=" * 50)

    headers = {"User-Agent": USER_AGENT}

    for source in sources:
        name = source["name"]
        url = source["url"]

        try:
            with requests.get(
                url,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
                stream=True,
            ) as response:

                if response.status_code == 200:
                    print(f"[OK] {name}")
                    successful += 1
                else:
                    print(
                        f"[FAILED] {name} - "
                        f"HTTP {response.status_code}"
                    )
                    failed += 1

        except requests.RequestException as error:
            print(
                f"[ERROR] {name} - "
                f"{type(error).__name__}"
            )
            failed += 1

        time.sleep(REQUEST_DELAY)

    print("=" * 50)
    print(f"Total sources: {len(sources)}")
    print(f"Accessible: {successful}")
    print(f"Failed: {failed}")
    print("=" * 50)


if __name__ == "__main__":
    test_sources()
