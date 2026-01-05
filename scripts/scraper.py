#!/usr/bin/env python3
"""
OptiSigns Support Article Scraper

Scrapes articles from support.optisigns.com (Zendesk Help Center)
and converts them to clean Markdown format.

Uses web scraping approach since Zendesk API requires authentication.
"""

import os
import re
import json
import hashlib
import logging
import time
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlparse
from typing import Optional, List, Set

import requests
import cloudscraper
import html2text
from bs4 import BeautifulSoup

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/scraper.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Constants
BASE_URL = "https://support.optisigns.com"
HELP_CENTER_URL = f"{BASE_URL}/hc/en-us"
ARTICLES_DIR = Path("articles")
METADATA_FILE = Path("logs/article_metadata.json")

# Rate limiting
REQUEST_DELAY = 0.5  # seconds between requests


def html_to_markdown(html: str) -> str:
    """Convert HTML to clean Markdown using html2text."""
    h = html2text.HTML2Text()
    h.ignore_links = False
    h.ignore_images = False
    h.ignore_tables = False
    h.body_width = 0  # Don't wrap lines
    h.unicode_snob = True
    h.skip_internal_links = False
    h.inline_links = True
    h.protect_links = True
    h.ignore_emphasis = False
    h.mark_code = True
    
    # Convert and clean
    md_text = h.handle(html)
    
    # Make relative links absolute
    md_text = re.sub(
        r'\]\(/hc/',
        f']({BASE_URL}/hc/',
        md_text
    )
    
    return md_text


class OptiSignsScraper:
    """Scraper for OptiSigns Support articles."""
    
    def __init__(self):
        # Use cloudscraper to bypass Cloudflare protection
        self.session = cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'desktop': True
            }
        )
        
        self.articles_dir = ARTICLES_DIR
        self.articles_dir.mkdir(parents=True, exist_ok=True)
        
        # Load existing metadata for delta detection
        self.metadata = self._load_metadata()
        
        # Track visited URLs to avoid duplicates
        self.visited_urls: Set[str] = set()
        
        # Stats
        self.stats = {
            'added': 0,
            'updated': 0,
            'skipped': 0,
            'errors': 0
        }
    
    def _load_metadata(self) -> dict:
        """Load existing article metadata."""
        if METADATA_FILE.exists():
            try:
                with open(METADATA_FILE) as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Could not load metadata: {e}")
        return {}
    
    def _save_metadata(self):
        """Save article metadata for delta detection."""
        METADATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(METADATA_FILE, 'w') as f:
            json.dump(self.metadata, f, indent=2)
    
    def _slugify(self, text: str) -> str:
        """Convert text to URL-friendly slug."""
        text = text.lower()
        text = re.sub(r'[^\w\s-]', '', text)
        text = re.sub(r'[-\s]+', '-', text)
        return text.strip('-')[:80]
    
    def _get_content_hash(self, content: str) -> str:
        """Generate hash of content for change detection."""
        return hashlib.md5(content.encode()).hexdigest()
    
    def _extract_article_id(self, url: str) -> Optional[str]:
        """Extract article ID from URL."""
        match = re.search(r'/articles/(\d+)', url)
        return match.group(1) if match else None
    
    def _fetch_page(self, url: str) -> Optional[str]:
        """Fetch a page with rate limiting and error handling."""
        try:
            time.sleep(REQUEST_DELAY)  # Rate limiting
            response = self.session.get(url, timeout=30)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            logger.error(f"Error fetching {url}: {e}")
            return None
    
    def discover_categories(self) -> List[str]:
        """Discover all category URLs from the help center."""
        logger.info("Discovering categories...")
        
        html = self._fetch_page(HELP_CENTER_URL)
        if not html:
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        categories = []
        
        # Find category links
        for link in soup.find_all('a', href=True):
            href = link['href']
            if '/categories/' in href:
                full_url = urljoin(BASE_URL, href)
                if full_url not in categories:
                    categories.append(full_url)
        
        logger.info(f"Found {len(categories)} categories")
        return categories
    
    def discover_sections(self, category_url: str) -> List[str]:
        """Discover all section URLs from a category."""
        html = self._fetch_page(category_url)
        if not html:
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        sections = []
        
        for link in soup.find_all('a', href=True):
            href = link['href']
            if '/sections/' in href:
                full_url = urljoin(BASE_URL, href)
                if full_url not in sections:
                    sections.append(full_url)
        
        return sections
    
    def discover_articles_from_page(self, page_url: str) -> List[str]:
        """Discover article URLs from a category/section page."""
        html = self._fetch_page(page_url)
        if not html:
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        articles = []
        
        for link in soup.find_all('a', href=True):
            href = link['href']
            if '/articles/' in href and href not in self.visited_urls:
                full_url = urljoin(BASE_URL, href)
                # Normalize URL (remove query params)
                full_url = full_url.split('?')[0]
                if full_url not in articles:
                    articles.append(full_url)
        
        return articles
    
    def discover_all_articles(self) -> List[str]:
        """Discover all article URLs by crawling categories and sections."""
        all_articles: Set[str] = set()
        
        # Get categories
        categories = self.discover_categories()
        
        for cat_url in categories:
            logger.info(f"Crawling category: {cat_url}")
            
            # Get articles from category page
            cat_articles = self.discover_articles_from_page(cat_url)
            all_articles.update(cat_articles)
            
            # Get sections in category
            sections = self.discover_sections(cat_url)
            
            for section_url in sections:
                logger.info(f"  Crawling section: {section_url}")
                section_articles = self.discover_articles_from_page(section_url)
                all_articles.update(section_articles)
                
                # Check for pagination in section
                page = 2
                while True:
                    next_page_url = f"{section_url}?page={page}"
                    next_articles = self.discover_articles_from_page(next_page_url)
                    if not next_articles:
                        break
                    new_articles = set(next_articles) - all_articles
                    if not new_articles:
                        break
                    all_articles.update(new_articles)
                    page += 1
        
        logger.info(f"Discovered {len(all_articles)} unique articles")
        return list(all_articles)
    
    def extract_article_content(self, html: str) -> tuple:
        """Extract article title, body, and metadata from HTML."""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Extract title
        title = ""
        title_el = soup.select_one('h1.article-title') or soup.select_one('h1')
        if title_el:
            title = title_el.get_text(strip=True)
        
        # Extract article body
        body = None
        body_selectors = [
            'article.article',
            '.article-body',
            'div[itemprop="articleBody"]',
            '.article__body',
            '.article-content',
            'section.article-info'
        ]
        
        for selector in body_selectors:
            body = soup.select_one(selector)
            if body:
                break
        
        if not body:
            body = soup.select_one('main') or soup.select_one('.main-content')
        
        if body:
            # Remove unwanted elements
            for unwanted in body.select('nav, .breadcrumbs, .article-sidebar, .article-footer, .share-buttons, script, style, .article-votes, .article-subscribe, .article-relatives, .article-attachments'):
                unwanted.decompose()
        
        # Extract last updated date
        updated_at = ""
        time_el = soup.select_one('time[datetime]')
        if time_el:
            updated_at = time_el.get('datetime', '')
        
        return title, str(body) if body else "", updated_at
    
    def convert_to_markdown(self, html: str, title: str, url: str, updated_at: str) -> str:
        """Convert HTML article to clean Markdown."""
        # Convert body to markdown
        body_md = html_to_markdown(html)
        
        # Clean up the markdown
        body_md = self._clean_markdown(body_md)
        
        # Add frontmatter/header
        markdown = f"""# {title}

**Article URL:** {url}
**Last Updated:** {updated_at}

---

{body_md}
"""
        return markdown
    
    def _clean_markdown(self, md_text: str) -> str:
        """Clean up converted markdown."""
        # Remove excessive blank lines
        md_text = re.sub(r'\n{4,}', '\n\n\n', md_text)
        
        # Remove empty links
        md_text = re.sub(r'\[[\s]*\]\([^)]*\)', '', md_text)
        
        # Fix double spaces
        md_text = re.sub(r'  +', ' ', md_text)
        
        # Remove empty headings
        md_text = re.sub(r'^#+\s*$', '', md_text, flags=re.MULTILINE)
        
        # Clean up list formatting
        md_text = re.sub(r'\n-\s*\n', '\n', md_text)
        
        # Trim whitespace from each line
        md_text = '\n'.join(line.rstrip() for line in md_text.split('\n'))
        
        return md_text.strip()
    
    def process_article(self, url: str) -> bool:
        """Process a single article and save as Markdown."""
        article_id = self._extract_article_id(url)
        if not article_id:
            logger.warning(f"Could not extract article ID from: {url}")
            return False
        
        if url in self.visited_urls:
            return True
        self.visited_urls.add(url)
        
        # Fetch article page
        html = self._fetch_page(url)
        if not html:
            self.stats['errors'] += 1
            return False
        
        # Extract content
        title, body_html, updated_at = self.extract_article_content(html)
        
        if not title or not body_html:
            logger.warning(f"Could not extract content from: {url}")
            self.stats['errors'] += 1
            return False
        
        # Create slug and filename
        slug = self._slugify(title)
        if not slug:
            slug = article_id
        filename = f"{slug}.md"
        filepath = self.articles_dir / filename
        
        # Check for delta (content changes)
        content_hash = self._get_content_hash(body_html)
        stored_meta = self.metadata.get(article_id, {})
        
        if stored_meta.get('content_hash') == content_hash:
            logger.debug(f"Skipping unchanged: {title}")
            self.stats['skipped'] += 1
            return True
        
        # Convert to Markdown
        markdown = self.convert_to_markdown(body_html, title, url, updated_at)
        
        # Save to file
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(markdown)
            
            # Update metadata
            is_new = article_id not in self.metadata
            self.metadata[article_id] = {
                'title': title,
                'slug': slug,
                'filename': filename,
                'url': url,
                'updated_at': updated_at,
                'content_hash': content_hash,
                'scraped_at': datetime.utcnow().isoformat()
            }
            
            if is_new:
                self.stats['added'] += 1
                logger.info(f"Added: {title}")
            else:
                self.stats['updated'] += 1
                logger.info(f"Updated: {title}")
            
            return True
            
        except Exception as e:
            logger.error(f"Error saving article {title}: {e}")
            self.stats['errors'] += 1
            return False
    
    def scrape_all(self, limit: Optional[int] = None):
        """Scrape all articles from support site."""
        logger.info("Starting OptiSigns support article scrape...")
        
        # Discover all article URLs
        article_urls = self.discover_all_articles()
        
        if limit:
            article_urls = article_urls[:limit]
        
        logger.info(f"Processing {len(article_urls)} articles...")
        
        for i, url in enumerate(article_urls, 1):
            logger.info(f"Processing {i}/{len(article_urls)}: {url}")
            self.process_article(url)
        
        # Save metadata
        self._save_metadata()
        
        # Print summary
        self._print_summary()
    
    def _print_summary(self):
        """Print scraping summary."""
        logger.info("=" * 50)
        logger.info("SCRAPING COMPLETE")
        logger.info("=" * 50)
        logger.info(f"Added:   {self.stats['added']}")
        logger.info(f"Updated: {self.stats['updated']}")
        logger.info(f"Skipped: {self.stats['skipped']}")
        logger.info(f"Errors:  {self.stats['errors']}")
        logger.info(f"Total articles in metadata: {len(self.metadata)}")
        logger.info("=" * 50)
        
        return self.stats


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Scrape OptiSigns support articles')
    parser.add_argument('--limit', type=int, help='Limit number of articles to scrape')
    parser.add_argument('--debug', action='store_true', help='Enable debug logging')
    args = parser.parse_args()
    
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
    
    scraper = OptiSignsScraper()
    scraper.scrape_all(limit=args.limit)
    
    return 0 if scraper.stats['errors'] == 0 else 1


if __name__ == '__main__':
    exit(main())
