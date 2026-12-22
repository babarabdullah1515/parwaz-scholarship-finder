
from database import get_active_sources
from collector import ScholarshipCollector


TEST_SOURCE_NAMES = (
    "NUST",
    "Punjab University",
    "Erasmus Mundus",
)


def test_collector():
    sources = get_active_sources()

    selected_sources = [
        source for source in sources
        if any(
            name.lower() in source["name"].lower()
            for name in TEST_SOURCE_NAMES
        )
    ][:3]

    collector = ScholarshipCollector()

    successful = 0
    failed = 0

    print("=" * 60)
    print("PARWAZ AI 2.0 - COLLECTOR TEST")
    print(f"Selected sources: {len(selected_sources)}")
    print("=" * 60)

    if not selected_sources:
        collector.close()
        raise RuntimeError("No matching test sources found.")

    try:
        for source in selected_sources:

            print(f"\nTesting: {source['name']}")

            try:
                result = collector.collect_source(source)

                if not result or not result["content"]:
                    failed += 1
                    print("[FAILED] No content collected")
                    continue

                successful += 1

                print("[SUCCESS] Content collected")
                print(f"Source: {result['source_name']}")
                print(f"URL: {result['source_url']}")
                print(f"Content length: {len(result['content'])}")
                print(f"Relevant links: {len(result['relevant_links'])}")

                print("\nCONTENT PREVIEW:")
                print(result["content"][:500])

                print("\nDISCOVERED LINKS:")

                for link in result["relevant_links"][:10]:
                    print(f"Title: {link['title']}")
                    print(f"URL: {link['url']}")
                    print(f"PDF: {link['is_pdf']}")
                    print("-" * 40)

            except Exception as error:
                failed += 1
                print(f"[ERROR] {type(error).__name__}")

    finally:
        collector.close()

    print("\n" + "=" * 60)
    print("COLLECTOR TEST SUMMARY")
    print(f"Total tested: {len(selected_sources)}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print("=" * 60)

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    test_collector()
