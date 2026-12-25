
import heapq
import itertools
import re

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
    "admissions open",
    "admission open",
    "admissions-open",
    "admission-open",
    "applications invited",
    "call for applications",
    "scholarship",
    "advertisement",
    "announcement",
    "deadline",
    "apply",
    "date extended",
    "date-extended",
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
    "prospectus",
    "fee structure",
    "student affairs",
    "student_affairs",
)

IRRELEVANT = (
    "merit list",
    "merit-list",
    "merit_list",
    "selected candidates",
    "selected-candidates",
    "test result",
    "test-result",
    "research topic",
    "research-topic",
    "research-title",
    "research_title",
    "research-batch",
    "organizational-chart",
    "history-book",
    "history book",
    "call-letter",
    "call letter",
    "date sheet",
    "date-sheet",
)


class OpportunityCrawler:

    def __init__(self):
        self.collector = ScholarshipCollector()

    def link_text(self, link):

        return (
            (link.get("title") or "") + " "
            + (link.get("url") or "")
        ).lower()

    def is_irrelevant(self, link):

        text = self.link_text(link)

        return any(
            keyword in text
            for keyword in IRRELEVANT
        )

    def priority(self, link):

        text = self.link_text(link)
        score = 0

        for keyword in HIGH_PRIORITY:
            if keyword in text:
                score += 20

        for keyword in LOW_PRIORITY:
            if keyword in text:
                score -= 15

        if self.is_irrelevant(link):
            score -= 100

        current_year = date.today().year

        years = {
            int(year)
            for year in re.findall(
                r"(?<!\d)20\d{2}(?!\d)", text
            )
        }

        if current_year in years:
            score += 20

        if current_year + 1 in years:
            score += 25

        if years and max(years) < current_year:
            score -= 35

        if link.get("is_pdf"):
            score += 5

        return score

    def discover_notice_links(self, html, base_url):

        links = list(
            self.collector.extract_links(
                html, base_url
            ) or []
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
                or parsed.username
                or parsed.password
            ):
                continue

            text = (title + " " + url).lower()

            is_pdf = parsed.path.lower().endswith(".pdf")

            link = {
                "title": title,
                "url": url,
                "is_pdf": is_pdf,
            }

            if self.is_irrelevant(link):
                continue

            if is_pdf or any(
                word in text for word in HIGH_PRIORITY
            ):
                links.append(link)

        return links

    def crawl_source(self, source):

        documents = []
        visited = set()
        queued = set()
        queue = []
        counter = itertools.count()
        fetches = 0

        print(f"\n[CRAWLING] {source['name']}")

        registered_url = (
            source.get("url")
            or source.get("source_url")
            or source.get("website_url")
        )

        if registered_url:
            print(f"[REGISTERED SOURCE] {registered_url}")

        root = self.collector.collect_source(source)

        if not root:
            return documents

        root_url = root["source_url"]

        print(f"[ROOT DOCUMENT] {root_url}")

        visited.add(root_url.rstrip("/"))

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

            print(
                f"[DOCUMENT COLLECTED] "
                f"{kind.upper()} | {url}"
            )

        def enqueue(links, depth):

            if depth > MAX_DEPTH:
                return

            for link in links:

                url = link.get("url")

                if not url:
                    continue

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
                    ".jpg", ".jpeg", ".png",
                    ".xlsx", ".mp4", ".webp"
                )):
                    continue

                if self.is_irrelevant(link):
                    print(f"[FILTERED LINK] {url}")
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

        # Registered root document remains first.
        add_document(
            root_url,
            source["name"],
            root["content"],
            "html",
        )

        enqueue(root.get("relevant_links") or [], 1)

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

                if link.get("is_pdf"):

                    print(f"[PDF] {url}")

                    pdf = extract_pdf(
                        url, self.collector
                    )

                    if not pdf:
                        continue

                    add_document(
                        pdf["url"],
                        link.get("title") or source["name"],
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
                        link.get("title") or source["name"],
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
                    f"{type(error).__name__} | {url}"
                )

        print(
            f"[COMPLETE] {len(documents)} "
            "documents collected"
        )

        return documents

    def close(self):
        self.collector.close()

