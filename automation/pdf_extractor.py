
import time

from io import BytesIO
from urllib.parse import urljoin, urlparse

import requests
from pypdf import PdfReader

from config import REQUEST_TIMEOUT, REQUEST_DELAY


MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 30
MAX_TEXT_LENGTH = 30000


def extract_pdf(url, collector):

    current_url = url

    try:
        for _ in range(6):

            if urlparse(current_url).scheme != "https":
                print("[SKIPPED] Insecure PDF URL")
                return None

            if not collector.is_allowed(current_url):
                print("[BLOCKED] PDF access restricted")
                return None

            time.sleep(REQUEST_DELAY)

            with collector.session.get(
                current_url,
                timeout=REQUEST_TIMEOUT,
                stream=True,
                allow_redirects=False,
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

                content = bytearray()

                for chunk in response.iter_content(
                    chunk_size=8192
                ):
                    content.extend(chunk)

                    if len(content) > MAX_PDF_BYTES:
                        print("[SKIPPED] PDF too large")
                        return None

                if not content.startswith(b"%PDF-"):
                    print("[SKIPPED] Invalid PDF file")
                    return None

                reader = PdfReader(BytesIO(content))

                if reader.is_encrypted:
                    print("[SKIPPED] Encrypted PDF")
                    return None

                pages = []

                for page in reader.pages[:MAX_PDF_PAGES]:
                    text = page.extract_text() or ""
                    pages.append(text)

                full_text = " ".join(pages)
                full_text = " ".join(full_text.split())
                full_text = full_text[:MAX_TEXT_LENGTH]

                if not full_text:
                    print("[SKIPPED] No readable PDF text")
                    return None

                print("[SUCCESS] PDF text extracted")

                return {
                    "url": current_url,
                    "content": full_text,
                    "content_type": "pdf",
                    "total_pages": len(reader.pages),
                    "processed_pages": min(
                        len(reader.pages),
                        MAX_PDF_PAGES,
                    ),
                }

        print("[SKIPPED] Too many redirects")
        return None

    except requests.RequestException as error:
        print(f"[PDF ERROR] {type(error).__name__}")
        return None

    except Exception as error:
        print(f"[PDF PARSING ERROR] {type(error).__name__}")
        return None
