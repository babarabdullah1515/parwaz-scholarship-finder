
import time
import socket
import ipaddress
import requests

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from config import (
    REQUEST_TIMEOUT,
    REQUEST_DELAY,
    USER_AGENT,
)


KEYWORDS = (
    "scholarship", "admission", "financial aid",
    "financial-aid", "funding", "fellowship",
    "undergraduate", "postgraduate", "apply now",
    "apply-now", "application", "prospectus",
    "mbbs", "bds", "nursing",
)

MAX_LINKS = 30
MAX_TEXT_LENGTH = 30000
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024


class ScholarshipCollector:

    def __init__(self):
        self.session = requests.Session()

        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/pdf,*/*",
        })

        self.allowed_hosts = set()
        self.robots_cache = {}
        self.last_request = {}

    def safe_target(self, url):
        try:
            parsed = urlparse(url)

            if (
                parsed.scheme != "https"
                or parsed.hostname not in self.allowed_hosts
                or parsed.username
                or parsed.password
                or parsed.port not in (None, 443)
                or "\\" in url
            ):
                return False

            addresses = socket.getaddrinfo(
                parsed.hostname, 443,
                type=socket.SOCK_STREAM,
            )

            return bool(addresses) and all(
                ipaddress.ip_address(
                    address[4][0]
                ).is_global
                for address in addresses
            )

        except (ValueError, OSError):
            return False

    def wait_for_request(self, host, delay):
        previous = self.last_request.get(host, 0)
        remaining = delay - (time.monotonic() - previous)

        if remaining > 0:
            time.sleep(remaining)

        self.last_request[host] = time.monotonic()

    def is_allowed(self, url):

        if not self.safe_target(url):
            return False

        parsed = urlparse(url)
        host = parsed.hostname
        base = f"https://{host}"

        if base not in self.robots_cache:

            try:
                self.wait_for_request(host, REQUEST_DELAY)

                with self.session.get(
                    base + "/robots.txt",
                    timeout=REQUEST_TIMEOUT,
                    allow_redirects=False,
                    stream=True,
                ) as response:

                    if response.status_code in (404, 410):
                        self.robots_cache[base] = True

                    elif response.status_code == 200:

                        content = bytearray()

                        for chunk in response.iter_content(8192):
                            content.extend(chunk)

                            if len(content) > MAX_ROBOTS_BYTES:
                                return False

                        if b"<html" in content[:500].lower():
                            return False

                        parser = RobotFileParser()
                        parser.set_url(base + "/robots.txt")
                        parser.parse(
                            content.decode(
                                "utf-8", errors="replace"
                            ).splitlines()
                        )

                        self.robots_cache[base] = parser

                    else:
                        return False

            except requests.RequestException:
                return False

        parser = self.robots_cache[base]
        delay = REQUEST_DELAY

        if parser is not True:

            if not parser.can_fetch(USER_AGENT, url):
                return False

            delay = max(
                delay,
                parser.crawl_delay(USER_AGENT) or 0,
            )

            rate = parser.request_rate(USER_AGENT)

            if rate and rate.requests:
                delay = max(
                    delay,
                    rate.seconds / rate.requests,
                )

        if delay > 60:
            return False

        self.wait_for_request(host, delay)
        return True

    def fetch_page(self, url):

        current_url = url

        for _ in range(6):

            if not self.is_allowed(current_url):
                print("[BLOCKED] URL or robots restriction")
                return None

            try:
                with self.session.get(
                    current_url,
                    timeout=REQUEST_TIMEOUT,
                    allow_redirects=False,
                    stream=True,
                ) as response:

                    if response.is_redirect:
                        location = response.headers.get("Location")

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

                    for chunk in response.iter_content(8192):

                        content.extend(chunk)

                        if len(content) > MAX_PAGE_BYTES:
                            return None

                    return {
                        "url": current_url,
                        "html": bytes(content),
                    }

            except requests.RequestException as error:
                print(f"[ERROR] {type(error).__name__}")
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

            title = anchor.get_text(" ", strip=True)

            url = urljoin(
                base_url, href
            ).split("#")[0]

            try:
                parsed = urlparse(url)
            except ValueError:
                continue

            if (
                parsed.scheme != "https"
                or parsed.hostname not in self.allowed_hosts
                or parsed.username
                or parsed.password
            ):
                continue

            if url in seen:
                continue

            searchable = (title + " " + url).lower()

            if not any(k in searchable for k in KEYWORDS):
                continue

            seen.add(url)

            links.append({
                "title": title,
                "url": url,
                "is_pdf": parsed.path.lower().endswith(".pdf"),
            })

            if len(links) >= MAX_LINKS:
                break

        return links

    def extract_text(self, html):

        soup = BeautifulSoup(html, "html.parser")

        for element in soup([
            "script", "style", "noscript", "nav", "footer",
        ]):
            element.decompose()

        text = soup.get_text(" ", strip=True)

        return " ".join(text.split())[:MAX_TEXT_LENGTH]

    def collect_source(self, source):

        host = urlparse(source["url"]).hostname

        if not host:
            return None

        self.allowed_hosts = {host}

        if host.startswith("www."):
            self.allowed_hosts.add(host[4:])
        else:
            self.allowed_hosts.add("www." + host)

        page = self.fetch_page(source["url"])

        if not page:
            return None

        return {
            "source_id": source["id"],
            "source_name": source["name"],
            "source_url": page["url"],
            "country": source.get("country"),
            "content": self.extract_text(page["html"]),
            "relevant_links": self.extract_links(
                page["html"], page["url"]
            ),
        }

    def close(self):
        self.session.close()
