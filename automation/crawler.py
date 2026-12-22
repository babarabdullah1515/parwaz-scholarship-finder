
import heapq
import itertools

from datetime import date
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

from collector import ScholarshipCollector
from pdf_extractor import extract_pdf


MAX_DOCUMENTS = 9
MAX_FETCHES = 12
MAX_DEPTH = 2

HIGH_PRIORITY = (
    "admission notice",
    "admission-notice",
    "admission_notice",
    "announcement",
    "advertisement",
    "admissions open",
    "applications invited",
    "scholarship",
    "deadline",
    "apply",
)

LOW_PRIORITY = (
    "curriculum",
    "study guide",
    "studyguides",
    "faq",
    "regulations",
    "academic-calendar",
    "faculty",
    "e-learning",
)


class OpportunityCrawler:

    def __init__(self):
        self.collector = ScholarshipCollector()

    def priority(self, link):

        text = (
            link.get("title", "") + " "
            + link.get("url", "")
        ).lower()

        score = 0

        for keyword in HIGH_PRIORITY:
            if keyword in text:
                score += 10

        for keyword in LOW_PRIORITY:
            if keyword in text:
                score -= 15

        if str(date.today().year) in text:
            score += 8

        if str(date.today().year + 1) in text:
            score += 8

        if link.get("is_pdf"):
            score += 5

        return score

    def discover_notice_links(self, html, base_url):

        links = self.collector.extract_links(
            html, base_url
        )

        soup = BeautifulSoup(html, "html.parser")

        for anchor in soup.find_all("a", href=True):

            title = anchor.get_text(" ", strip=True)

            url = urljoin(
                base_url, anchor["href"]
            ).split("#")[0]

            try:
                parsed = urlparse(url)
            except ValueError:
                continue

            if (
                parsed.scheme != "https"
                or parsed.hostname
                not in self.collector.allowed_hosts
            ):
                continue

            text = (title + " " + url).lower()

            is_pdf = parsed.path.lower().endswith(".pdf")

            if is_pdf or any(
                word in text for word in HIGH_PRIORITY
            ):

                links.append({
                    "title": title,
                    "url": url,
                    "is_pdf": is_pdf,
                })

        return links

    def crawl_source(self, source):

        documents = []
        visited = set()
        queued = set()
        queue = []
        counter = itertools.count()
        fetches = 0

        print(f"\n[CRAWLING] {source['name']}")

        root = self.collector.collect_source(source)

        if not root:
            return documents

        visited.add(root["source_url"].rstrip("/"))

        def add_document(url, title, content, kind):

            if not content:
                return

            documents.append({
                "source_id": source["id"],
                "source_name": source["name"],
                "country": source.get("country"),
                "url": url,
                "title": title,
                "content": content,
                "content_type": kind,
            })

        def enqueue(links, depth):

            if depth > MAX_DEPTH:
                return

            for link in links:

                url = link["url"]

                try:
                    parsed = urlparse(url)
                except ValueError:
                    continue

                if (
                    parsed.scheme != "https"
                    or parsed.hostname
                    not in self.collector.allowed_hosts
                    or parsed.username
                    or parsed.password
                ):
                    continue

                key = url.rstrip("/")

                if key in visited or key in queued:
                    continue

                path = parsed.path.lower()

                if path.endswith((
                    ".doc", ".docx", ".zip",
                    ".jpg", ".png", ".xlsx"
                )):
                    continue

                queued.add(key)

                heapq.heappush(
                    queue,
                    (
                        -self.priority(link),
                        depth,
                        next(counter),
                        link,
                    )
                )

        add_document(
            root["source_url"],
            source["name"],
            root["content"],
            "html",
        )

        enqueue(root["relevant_links"], 1)

        while (
            queue
            and len(documents) < MAX_DOCUMENTS
            and fetches < MAX_FETCHES
        ):

            _, depth, _, link = heapq.heappop(queue)

            url = link["url"]
            key = url.rstrip("/")

            if key in visited:
                continue

            visited.add(key)
            fetches += 1

            try:

                if link["is_pdf"]:

                    print(f"[PDF] {url}")

                    pdf = extract_pdf(
                        url, self.collector
                    )

                    if not pdf:
                        continue

                    add_document(
                        pdf["url"],
                        link["title"],
                        pdf["content"],
                        "pdf",
                    )

                else:

                    print(f"[NOTICE PAGE] {url}")

                    page = self.collector.fetch_page(url)

                    if not page:
                        continue

                    final_key = page["url"].rstrip("/")

                    if (
                        final_key != key
                        and final_key in visited
                    ):
                        continue

                    visited.add(final_key)

                    content = self.collector.extract_text(
                        page["html"]
                    )

                    add_document(
                        page["url"],
                        link["title"],
                        content,
                        "html",
                    )

                    if depth < MAX_DEPTH:

                        child_links = (
                            self.discover_notice_links(
                                page["html"],
                                page["url"],
                            )
                        )

                        enqueue(child_links, depth + 1)

            except Exception as error:

                print(
                    f"[CRAWLER ERROR] "
                    f"{type(error).__name__}"
                )

        print(
            f"[COMPLETE] {len(documents)} "
            "documents collected"
        )

        return documents

    def close(self):
        self.collector.close()
