
import time
import requests

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import (
    REQUEST_TIMEOUT,
    REQUEST_DELAY,
    MAX_RETRIES,
    USER_AGENT,
)


KEYWORDS = (
    "scholarship",
    "scholarships",
    "admission",
    "admissions",
    "financial aid",
    "financial-aid",
    "funding",
    "fellowship",
    "undergraduate",
    "postgraduate",
    "apply now",
    "apply-now",
    "application",
    "prospectus",
)

MAX_LINKS = 30
MAX_TEXT_LENGTH = 30000
MAX_PAGE_BYTES = 5 * 1024 * 1024


class ScholarshipCollector:

    def __init__(self):
        self.session = requests.Session()

        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/pdf,*/*",
        })

        retry = Retry(
            total=MAX_RETRIES,
            backoff_factor=2,
            status_forcelist=[
                429, 500, 502, 503, 504
            ],
            allowed_methods=["GET"],
            raise_on_status=False,
        )

        self.session.mount(
            "https://",
            HTTPAdapter(max_retries=retry)
        )

        self.robots_cache = {}

    def is_allowed(self, url):
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False

        base_url = f"{parsed.scheme}://{parsed.netloc}"

        if base_url not in self.robots_cache:
            robots_url = urljoin(base_url, "/robots.txt")

            try:
                response = self.session.get(
                    robots_url,
                    timeout=REQUEST_TIMEOUT,
                )

                if response.status_code == 200:
                    parser = RobotFileParser()
                    parser.set_url(robots_url)
                    parser.parse(
                        response.text.splitlines()
                    )
                    self.robots_cache[base_url] = parser

                elif response.status_code in (404, 410):
                    self.robots_cache[base_url] = True

                else:
                    return False

            except requests.RequestException:
                return False

        parser = self.robots_cache[base_url]

        if parser is True:
            return True

        return parser.can_fetch(USER_AGENT, url)

    def fetch_page(self, url):
        current_url = url

        for _ in range(6):

            if not self.is_allowed(current_url):
                print(f"[BLOCKED] {current_url}")
                return None

            try:
                time.sleep(REQUEST_DELAY)

                with self.session.get(
                    current_url,
                    timeout=REQUEST_TIMEOUT,
                    allow_redirects=False,
                    stream=True,
                ) as response:

                    if response.is_redirect:
                        location = response.headers.get(
                            "Location"
                        )

                        if not location:
                            return None

                        current_url = urljoin(
                            current_url, location
                        )
                        continue

                    response.raise_for_status()

                    content_type = response.headers.get(
                        "Content-Type", ""
                    ).lower()

                    if "html" not in content_type:
                        return None

                    content = bytearray()

                    for chunk in response.iter_content(
                        chunk_size=8192
                    ):
                        content.extend(chunk)

                        if len(content) > MAX_PAGE_BYTES:
                            print("[SKIPPED] Page too large")
                            return None

                    return {
                        "url": current_url,
                        "html": bytes(content),
                    }

            except requests.RequestException as error:
                print(
                    f"[ERROR] {current_url} - "
                    f"{type(error).__name__}"
                )
                return None

        return None

    def extract_links(self, html, base_url):
        soup = BeautifulSoup(html, "html.parser")
        links = []
        seen = set()

        for anchor in soup.find_all("a", href=True):

            href = anchor["href"].strip()

            if not href or href.startswith("#"):
                continue

            text = anchor.get_text(
                " ", strip=True
            )

            full_url = urljoin(base_url, href)
            full_url = full_url.split("#")[0]

            parsed = urlparse(full_url)

            if parsed.scheme not in ("http", "https"):
                continue

            if parsed.netloc != urlparse(base_url).netloc:
                continue

            searchable = (
                text + " " + full_url
            ).lower()

            relevant = any(
                keyword in searchable
                for keyword in KEYWORDS
            )

            if not relevant:
                continue

            if full_url in seen:
                continue

            seen.add(full_url)

            links.append({
                "title": text,
                "url": full_url,
                "is_pdf": parsed.path.lower().endswith(
                    ".pdf"
                ),
            })

            if len(links) >= MAX_LINKS:
                break

        return links

    def extract_text(self, html):
        soup = BeautifulSoup(html, "html.parser")

        for element in soup([
            "script",
            "style",
            "noscript",
            "nav",
            "footer",
        ]):
            element.decompose()

        text = soup.get_text(" ", strip=True)
        text = " ".join(text.split())

        return text[:MAX_TEXT_LENGTH]

    def collect_source(self, source):
        name = source["name"]
        url = source["url"]

        print(f"[COLLECTING] {name}")

        page = self.fetch_page(url)

        if not page:
            return None

        links = self.extract_links(
            page["html"],
            page["url"],
        )

        text = self.extract_text(page["html"])

        return {
            "source_id": source["id"],
            "source_name": name,
            "source_url": page["url"],
            "country": source.get("country"),
            "content": text,
            "relevant_links": links,
        }

    def close(self):
        self.session.close()
