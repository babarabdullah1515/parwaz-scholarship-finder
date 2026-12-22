
import time
import requests
from database import get_active_sources
from config import REQUEST_DELAY, USER_AGENT
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def test_sources():
    sources = get_active_sources()
    successful = 0
    failed = []

    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/pdf,*/*",
    })

    retry = Retry(
        total=2,
        connect=2,
        read=2,
        status=2,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
        raise_on_status=False,
    )

    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.mount("http://", HTTPAdapter(max_retries=retry))

    print("PARWAZ AI 2.0 - SOURCE TESTING", flush=True)
    print(f"Total active sources: {len(sources)}", flush=True)

    for source in sources:
        name = source["name"]
        url = source["url"]

        try:
            with session.get(
                url,
                timeout=(15, 30),
                allow_redirects=True,
                stream=True,
            ) as response:

                if response.status_code == 200:
                    successful += 1
                    print(f"[OK] {name}", flush=True)
                else:
                    reason = f"HTTP {response.status_code}"
                    failed.append((name, reason))
                    print(f"[FAILED] {name} - {reason}", flush=True)

        except requests.RequestException as error:
            reason = type(error).__name__
            failed.append((name, reason))
            print(f"[ERROR] {name} - {reason}", flush=True)

        time.sleep(REQUEST_DELAY)

    session.close()

    print("=" * 50)
    print(f"Total sources: {len(sources)}")
    print(f"Accessible: {successful}")
    print(f"Failed: {len(failed)}")

    print("\nFAILED SOURCES SUMMARY")
    for name, reason in failed:
        print(f"{name} - {reason}")

    print("=" * 50)


if __name__ == "__main__":
    test_sources()
