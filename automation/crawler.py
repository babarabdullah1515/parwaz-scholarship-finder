
from urllib.parse import urlparse

from collector import ScholarshipCollector
from pdf_extractor import extract_pdf


MAX_LINKS_PER_SOURCE = 5
MAX_DOCUMENTS_PER_SOURCE = 6


class OpportunityCrawler:

    def __init__(self):
        self.collector = ScholarshipCollector()

    def crawl_source(self, source):

        documents = []
        visited = set()

        print(f"\n[CRAWLING] {source['name']}")

        result = self.collector.collect_source(source)

        if not result:
            print("[FAILED] Source unavailable")
            return documents

        source_url = result["source_url"]
        source_host = urlparse(source_url).hostname

        visited.add(source_url)

        if result["content"]:
            documents.append({
                "source_id": source["id"],
                "source_name": source["name"],
                "country": source.get("country"),
                "url": source_url,
                "title": source["name"],
                "content": result["content"],
                "content_type": "html",
            })

        links = result["relevant_links"]

        print(f"[FOUND] {len(links)} relevant links")

        for link in links[:MAX_LINKS_PER_SOURCE]:

            if len(documents) >= MAX_DOCUMENTS_PER_SOURCE:
                break

            url = link["url"]

            if url in visited:
                continue

            visited.add(url)

            parsed = urlparse(url)

            if parsed.scheme != "https":
                print("[SKIPPED] Insecure URL")
                continue

            if parsed.hostname != source_host:
                print("[SKIPPED] External domain")
                continue

            try:

                if link["is_pdf"]:

                    print(f"[PDF] {url}")

                    pdf = extract_pdf(
                        url,
                        self.collector,
                    )

                    if not pdf:
                        continue

                    final_url = pdf["url"]
                    content = pdf["content"]
                    content_type = "pdf"

                else:

                    print(f"[PAGE] {url}")

                    page = self.collector.fetch_page(url)

                    if not page:
                        continue

                    final_url = page["url"]

                    content = self.collector.extract_text(
                        page["html"]
                    )

                    content_type = "html"

                final_parsed = urlparse(final_url)

                if (
                    final_parsed.scheme != "https"
                    or final_parsed.hostname != source_host
                ):
                    print("[SKIPPED] External redirect")
                    continue

                if not content:
                    continue

                if any(
                    doc["url"] == final_url
                    for doc in documents
                ):
                    continue

                visited.add(final_url)

                documents.append({
                    "source_id": source["id"],
                    "source_name": source["name"],
                    "country": source.get("country"),
                    "url": final_url,
                    "title": link["title"],
                    "content": content,
                    "content_type": content_type,
                })

                print("[SUCCESS] Document collected")

            except Exception as error:
                print(
                    f"[CRAWLER ERROR] "
                    f"{type(error).__name__}"
                )

        print(
            f"[COMPLETE] {source['name']} - "
            f"{len(documents)} documents collected"
        )

        return documents

    def close(self):
        self.collector.close()
