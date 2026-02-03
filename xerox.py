from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from difflib import SequenceMatcher

import requests
from bs4 import BeautifulSoup

@dataclass
class ContentItem:
    content_id: str
    title: str
    content_url: str
    download_url: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "content_id": self.content_id,
            "title": self.title,
            "content_url": self.content_url,
            "download_url": self.download_url,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ContentItem:
        return cls(
            content_id=data["content_id"],
            title=data["title"],
            content_url=data.get("content_url") or data.get("url", ""),
            download_url=data.get("download_url"),
        )


@dataclass
class Product:
    name: str
    slug: str
    product_url: str
    drivers_url: str
    documentation_url: str

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "slug": self.slug,
            "product_url": self.product_url,
            "drivers_url": self.drivers_url,
            "documentation_url": self.documentation_url,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Product:
        return cls(
            name=data["name"],
            slug=data["slug"],
            product_url=data["product_url"],
            drivers_url=data["drivers_url"],
            documentation_url=data["documentation_url"],
        )


@dataclass
class ProductDetails:
    product: Product
    drivers: list[ContentItem] = field(default_factory=list)
    manuals: list[ContentItem] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            **self.product.to_dict(),
            "drivers": [d.to_dict() for d in self.drivers],
            "manuals": [m.to_dict() for m in self.manuals],
        }


class XeroxSupport:
    BASE_URL = "https://www.support.xerox.com"
    DOWNLOAD_BASE = "https://download.support.xerox.com"

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = data_dir or Path(__file__).parent
        self.products_file = self.data_dir / "xerox_products.json"
        self.cache_file = self.data_dir / "xerox_content_cache.json"
        self._products: Optional[list[Product]] = None
        self._cache: Optional[dict] = None

    def search(self, query: str, limit: int = 10) -> list[Product]:
        products = self._get_products()
        return self._search_products(query, products, limit)

    def get_details(
        self,
        product: Product,
        max_drivers: int = 4,
        max_manuals: int = 4,
        english_only: bool = True,
        fetch_download_urls: bool = True,
    ) -> ProductDetails:
        cache = self._get_cache()
        slug = product.slug

        # Check cache
        if slug in cache:
            cached = cache[slug]
            drivers = [ContentItem.from_dict(d) for d in cached.get("drivers", [])]
            manuals = [ContentItem.from_dict(m) for m in cached.get("manuals", [])]
        else:
            # Fetch fresh
            drivers, manuals = self._fetch_product_content(product)

            # Update cache
            cache[slug] = {
                **product.to_dict(),
                "drivers": [d.to_dict() for d in drivers],
                "manuals": [m.to_dict() for m in manuals],
            }
            self._save_cache(cache)

        # Filter manuals
        if english_only:
            manuals = self._filter_english(manuals)

        # Limit results
        drivers = drivers[:max_drivers]
        manuals = manuals[:max_manuals]

        # Fetch download URLs if requested
        if fetch_download_urls:
            drivers = [self._fetch_download_url(d, prefer_exe=True) for d in drivers]
            manuals = [self._fetch_download_url(m, prefer_exe=False) for m in manuals]

        return ProductDetails(product=product, drivers=drivers, manuals=manuals)

    def get_download_url(self, item: ContentItem) -> str:
        return self._fetch_download_url(item).download_url or item.content_url

    def refresh_products(self) -> list[Product]:
        products = self._scrape_products()
        self._save_products(products)
        self._products = products
        return products

    def clear_cache(self) -> None:
        self._cache = {}
        if self.cache_file.exists():
            self.cache_file.unlink()

    def _get_products(self) -> list[Product]:
        if self._products is None:
            if self.products_file.exists():
                with open(self.products_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._products = [Product.from_dict(p) for p in data]
            else:
                self._products = self.refresh_products()
        return self._products

    def _get_cache(self) -> dict:
        if self._cache is None:
            if self.cache_file.exists():
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    self._cache = json.load(f)
            else:
                self._cache = {}
        return self._cache

    def _save_cache(self, cache: dict) -> None:
        self._cache = cache
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)

    def _save_products(self, products: list[Product]) -> None:
        with open(self.products_file, "w", encoding="utf-8") as f:
            json.dump([p.to_dict() for p in products], f, indent=2, ensure_ascii=False)

    def _fetch_page(self, url: str) -> Optional[BeautifulSoup]:
        try:
            response = requests.get(url, headers=self.HEADERS, timeout=30)
            response.raise_for_status()
            return BeautifulSoup(response.text, "html.parser")
        except requests.RequestException:
            return None

    def _scrape_products(self) -> list[Product]:
        soup = self._fetch_page(f"{self.BASE_URL}/en-us")
        if not soup:
            return []

        products = []
        pattern = re.compile(r"/en-us/product/([a-z0-9\-]+)$", re.IGNORECASE)

        for link in soup.find_all("a", href=True):
            href = link.get("href", "")
            match = pattern.search(href)
            if match:
                slug = match.group(1)
                name = link.get_text(strip=True)
                if name and len(name) >= 2:
                    product = Product(
                        name=name,
                        slug=slug,
                        product_url=f"{self.BASE_URL}/en-us/product/{slug}",
                        drivers_url=f"{self.BASE_URL}/en-us/product/{slug}/downloads",
                        documentation_url=f"{self.BASE_URL}/en-us/product/{slug}/documentation",
                    )
                    if not any(p.slug == slug for p in products):
                        products.append(product)

        products.sort(key=lambda x: x.name.lower())
        return products

    def _fetch_product_content(self, product: Product) -> tuple[list[ContentItem], list[ContentItem]]:
        drivers = []
        manuals = []

        # Fetch drivers
        soup = self._fetch_page(product.drivers_url)
        if soup:
            drivers = self._extract_content_items(soup, product.slug)

        # Fetch documentation
        soup = self._fetch_page(product.documentation_url)
        if soup:
            manuals = self._extract_content_items(soup, product.slug)

        return drivers, manuals

    def _extract_content_items(self, soup: BeautifulSoup, slug: str) -> list[ContentItem]:
        items = []
        pattern = re.compile(rf"/en-us/product/{re.escape(slug)}/content/(\d+)")

        for link in soup.find_all("a", href=True):
            href = link.get("href", "")
            match = pattern.search(href)
            if match:
                content_id = match.group(1)
                title = self._extract_title(link)

                if not any(i.content_id == content_id for i in items):
                    items.append(ContentItem(
                        content_id=content_id,
                        title=title[:200] if title else f"Content #{content_id}",
                        content_url=f"{self.BASE_URL}/en-us/product/{slug}/content/{content_id}",
                    ))

        return items

    def _extract_title(self, link) -> str:
        # Try heading in parent container
        parent = link.find_parent(["div", "li", "article", "section"])
        if parent:
            heading = parent.find(["h3", "h4", "h2"])
            if heading:
                title = heading.get_text(strip=True)
                if title and title != "More details...":
                    return title

        # Try previous sibling heading
        for sibling in link.find_all_previous(["h3", "h4", "h2"], limit=3):
            text = sibling.get_text(strip=True)
            if text and text != "More details...":
                return text

        return link.get_text(strip=True) or ""

    def _fetch_download_url(self, item: ContentItem, prefer_exe: bool = False) -> ContentItem:
        if item.download_url:
            return item

        soup = self._fetch_page(item.content_url)
        if not soup:
            return item

        # Collect all potential download URLs
        candidates = []

        # Look for download links in anchor tags
        for link in soup.find_all("a", href=True):
            href = link.get("href", "")
            if "download.support.xerox.com" in href:
                candidates.append(href)

        # Look in script tags for download URLs
        for script in soup.find_all("script"):
            text = script.get_text()
            for match in re.findall(r'(https?://download\.support\.xerox\.com[^\s"\'<>]+)', text):
                candidates.append(match)

        if not candidates:
            return item

        # Prioritize by file extension
        if prefer_exe:
            # For drivers, prefer .exe > .zip > .dmg > .ppd > other
            priority = [".exe", ".zip", ".dmg", ".ppd", ".gz"]
        else:
            # For manuals, prefer .pdf
            priority = [".pdf"]

        for ext in priority:
            for url in candidates:
                if url.lower().endswith(ext):
                    item.download_url = url
                    return item

        # Fallback to first candidate
        item.download_url = candidates[0]
        return item

    def _search_products(self, query: str, products: list[Product], limit: int) -> list[Product]:
        query_norm = self._normalize(query)
        query_words = set(query_norm.split())
        results = []

        for product in products:
            name_norm = self._normalize(product.name)
            name_words = set(name_norm.split())
            score = 0

            if query.lower() in product.name.lower():
                score += 100
            if query_norm in name_norm:
                score += 80
            if query_words and query_words.issubset(name_words):
                score += 60

            word_matches = len(query_words & name_words)
            if word_matches > 0:
                score += word_matches * 20

            score += SequenceMatcher(None, query_norm, name_norm).ratio() * 30

            if query_norm in product.slug.replace("-", " "):
                score += 50

            if score > 10:
                results.append((score, product))

        results.sort(key=lambda x: x[0], reverse=True)
        return [r[1] for r in results[:limit]]

    def _normalize(self, text: str) -> str:
        text = text.lower()
        text = re.sub(r"[^\w\s]", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    def _filter_english(self, items: list[ContentItem]) -> list[ContentItem]:
        english_words = {
            "guide", "user", "administrator", "admin", "installation", "setup",
            "quick", "start", "reference", "configuration", "security", "manual",
            "instructions", "overview", "specifications", "datasheet",
            "printer", "printing", "scan", "scanning", "fax", "copy",
            "network", "driver", "software", "firmware", "release", "notes",
            "troubleshooting", "maintenance", "safety", "warranty", "support",
        }
        non_english_words = {
            "guía", "guia", "leitfaden", "handleiding", "manuale", "podręcznik",
            "příručka", "käyttöopas", "brugervejledning", "brukerhåndbok", "ghid",
            "användarhandbok", "kılavuz", "útmutató", "vodič", "gids", "voor",
            "een", "het", "zur", "für", "das", "die", "para", "por", "los",
            "une", "pour", "les", "des", "dell", "della", "delle", "dei",
            "przez", "jak", "til", "och", "att", "skicka", "via",
            "trimiterea", "verzenden", "envío", "envoi", "invio", "versenden",
            "analoge", "analoges", "analogiche", "klienttips", "kundentipp",
        }

        result = []
        for item in items:
            title = item.title
            non_ascii = sum(1 for c in title if ord(c) > 127)
            if non_ascii > 3:
                continue

            words = set(re.findall(r'[a-z]+', title.lower()))
            if words & non_english_words:
                continue
            if len(words & english_words) >= 2:
                result.append(item)

        return result


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Search Xerox drivers and manuals")
    parser.add_argument("query", nargs="*", help="Search query")
    parser.add_argument("-d", "--details", action="store_true", help="Fetch full details")
    parser.add_argument("-s", "--select", type=int, default=1, help="Which result to show details for (default: 1)")
    parser.add_argument("--refresh", action="store_true", help="Refresh product list from website")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--limit", type=int, default=5, help="Max search results")
    args = parser.parse_args()

    xerox = XeroxSupport()

    if args.refresh:
        print("Refreshing product list...")
        products = xerox.refresh_products()
        print(f"Found {len(products)} products")
        return

    if not args.query:
        parser.print_help()
        return

    query = " ".join(args.query)
    results = xerox.search(query, limit=args.limit)

    if not results:
        print(f"No results for: {query}")
        sys.exit(1)

    # Validate selection
    idx = args.select - 1
    if idx < 0 or idx >= len(results):
        idx = 0

    if args.json:
        if args.details:
            details = xerox.get_details(results[idx])
            print(json.dumps(details.to_dict(), indent=2))
        else:
            print(json.dumps([p.to_dict() for p in results], indent=2))
        return

    # Text output
    print(f"Results for '{query}':\n")
    for i, p in enumerate(results, 1):
        marker = ">" if i == args.select else " "
        print(f"{marker}[{i}] {p.name} ({p.slug})")

    if args.details or len(results) == 1:
        details = xerox.get_details(results[idx])
        print(f"\n{'='*70}")
        print(f"  {details.product.name}")
        print(f"{'='*70}")
        print(f"\nProduct: {details.product.product_url}")

        if details.drivers:
            print(f"\nDRIVERS ({len(details.drivers)}):")
            for d in details.drivers:
                print(f"  - {d.title}")
                print(f"    {d.download_url or d.content_url}")

        if details.manuals:
            print(f"\nMANUALS ({len(details.manuals)}):")
            for m in details.manuals:
                print(f"    {m.title}")
                print(f"    {m.download_url or m.content_url}")
    else:
        print("\nAdd -d for driver/manual download links")


if __name__ == "__main__":
    main()
