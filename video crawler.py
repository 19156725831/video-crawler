import os
import sys
import re
import subprocess
import json
import urllib.parse
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
import webbrowser

# ============================================================
# Universal Video Search & Downloader v10.0
# Usage: Enter any website URL -> enter keyword -> pick video -> download
# Search fallback: native yt-dlp search -> HTML scraping -> browser fallback
# ============================================================

# Common search URL patterns to try auto-detecting
SEARCH_PATTERNS = [
    "/search?q={kw}",
    "/search/{kw}",
    "/search?keyword={kw}",
    "/s?wd={kw}",
    "/s?keyword={kw}",
    "/so?wd={kw}",
    "/search?word={kw}",
    "/search?query={kw}",
    "/search.htm?keyword={kw}",
    "/video/search?keyword={kw}",
    "/videos?q={kw}",
    "/result?q={kw}",
]

# Regex patterns to identify video links on search result pages
VIDEO_PATTERNS = [
    re.compile(r'/video/[A-Za-z0-9]+'),
    re.compile(r'/watch\?v=[A-Za-z0-9_-]+'),
    re.compile(r'/v/[A-Za-z0-9]+'),
    re.compile(r'/video/[0-9]+'),
    re.compile(r'/show/[A-Za-z0-9]+'),
    re.compile(r'/play/[A-Za-z0-9]+'),
    re.compile(r'\.mp4(\?|$)'),
    re.compile(r'/detail/[A-Za-z0-9]+'),
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}


def normalize_site(url):
    """Normalize user input to https://domain.com format."""
    url = url.strip()
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def ytdlp_native_search(site_domain, keyword, num=8):
    """Attempt to use yt-dlp built-in search for known platforms."""
    domain_map = {
        'bilibili.com': 'bilisearch',
        'youtube.com':  'ytsearch',
        'youtu.be':     'ytsearch',
    }
    prefix = None
    for dom, p in domain_map.items():
        if dom in site_domain:
            prefix = p
            break
    if not prefix:
        return None

    try:
        cmd = [
            sys.executable, "-m", "yt_dlp",
            f"{prefix}{num}:{keyword}",
            "--flat-playlist", "-J",
            "--quiet", "--no-warnings",
            "--encoding", "utf-8",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True,
                                encoding='utf-8', timeout=30)
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
        videos = []
        for entry in data.get('entries', []):
            if entry:
                vurl = entry.get('url', '') or entry.get('webpage_url', '')
                if prefix == 'bilisearch' and vurl and not vurl.startswith('http'):
                    vurl = 'https://www.bilibili.com/video/' + vurl
                elif prefix == 'ytsearch' and vurl and not vurl.startswith('http'):
                    vurl = 'https://www.youtube.com/watch?v=' + vurl
                videos.append({
                    'title': entry.get('title', 'Unknown'),
                    'url': vurl,
                })
        return videos if videos else None
    except Exception:
        return None


def fetch_search_results(site_url, keyword, max_results=10):
    """Auto-guess search URL and scrape video links from result page."""
    kw_encoded = urllib.parse.quote(keyword)
    session = requests.Session()
    session.headers.update(HEADERS)

    found_videos = []
    seen_urls = set()

    for pattern in SEARCH_PATTERNS:
        search_url = site_url.rstrip('/') + pattern.format(kw=kw_encoded)
        try:
            resp = session.get(search_url, timeout=10, allow_redirects=True)
            if resp.status_code != 200:
                continue
            resp.encoding = resp.apparent_encoding or 'utf-8'
            soup = BeautifulSoup(resp.text, 'html.parser')

            for a in soup.find_all('a', href=True):
                href = a['href']
                text = a.get_text(strip=True)
                if not text or len(text) < 4:
                    continue

                full_url = urljoin(search_url, href)

                is_video = any(p.search(full_url) for p in VIDEO_PATTERNS)
                if not is_video:
                    continue

                if urlparse(full_url).netloc != urlparse(site_url).netloc:
                    continue

                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)

                found_videos.append({
                    'title': text[:60],
                    'url': full_url,
                })

                if len(found_videos) >= max_results:
                    break
            if len(found_videos) >= max_results:
                break
        except Exception:
            continue

    return found_videos if found_videos else None


def download(url, save_dir):
    """Invoke yt-dlp to download video."""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "-o", os.path.join(save_dir, "%(title)s.%(ext)s"),
        "--merge-output-format", "mp4",
        url
    ]
    try:
        subprocess.run(cmd, check=True)
        print(f"\n[OK] Download complete! Saved to {save_dir}/ folder.")
    except subprocess.CalledProcessError:
        print("\n[ERROR] Download failed: invalid link, member-only, or restricted.")
    except Exception as e:
        print(f"\n[ERROR] {e}")


def main():
    save_dir = "downloads"
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)

    print("=" * 55)
    print("   Universal Video Searcher & Downloader  v10.0")
    print("=" * 55)
    print("Enter any website URL -> enter keyword -> pick & download")
    print("Supports English and Chinese keywords.")
    print("=" * 55)

    while True:
        print("\n[1] Search & download from a website")
        print("[2] Paste link directly to download")
        print("[q] Quit")
        mode = input("\nChoose: ").strip().lower()

        if mode == 'q':
            print("Goodbye!")
            break

        if mode == '2':
            url = input("Paste video URL: ").strip()
            if url:
                download(url, save_dir)
            continue

        if mode != '1':
            print("Invalid option.")
            continue

        site_input = input("\nEnter website URL (e.g. bilibili.com or https://v.qq.com): ").strip()
        if not site_input:
            print("URL cannot be empty.")
            continue
        site_url = normalize_site(site_input)
        site_domain = urlparse(site_url).netloc
        print(f"Target site: {site_url}")

        keyword = input("Enter video keyword (English/Chinese): ").strip()
        if not keyword:
            print("Keyword cannot be empty.")
            continue

        # Layer 1: yt-dlp native search
        print(f"\n[1/3] Trying built-in search...")
        videos = ytdlp_native_search(site_domain, keyword, num=8)
        source = "built-in"

        # Layer 2: HTML scraping fallback
        if not videos:
            print(f"[2/3] Built-in not supported, trying page scraping...")
            videos = fetch_search_results(site_url, keyword, max_results=10)
            source = "web scrape"
        else:
            print(f"[2/3] Built-in search succeeded, skipping scraping.")

        # Layer 3: open browser as last resort
        if not videos:
            print(f"[3/3] Auto search failed, opening browser...")
            search_url = site_url.rstrip('/') + f'/search?q={urllib.parse.quote(keyword)}'
            webbrowser.open(search_url)
            print("\n>> Browser opened with search results.")
            print(">> Find your video, copy the URL, paste it back here.\n")
            url = input("Paste video URL (Enter to skip): ").strip()
            if url:
                download(url, save_dir)
            continue

        # Show results and let user pick
        print(f"\n[3/3] {source} found {len(videos)} videos:")
        print("-" * 55)
        for i, v in enumerate(videos):
            print(f"  {i+1:2d}. {v['title']}")
        print("-" * 55)

        sel = input("Enter number to download (Enter=skip, o=open browser): ").strip().lower()
        if sel == 'o':
            search_url = site_url.rstrip('/') + f'/search?q={urllib.parse.quote(keyword)}'
            webbrowser.open(search_url)
            url = input("Paste video URL from browser: ").strip()
            if url:
                download(url, save_dir)
        elif sel.isdigit():
            idx = int(sel) - 1
            if 0 <= idx < len(videos):
                print(f"\nDownloading: {videos[idx]['title']}")
                download(videos[idx]['url'], save_dir)
            else:
                print("Invalid number.")


if __name__ == "__main__":
    main()
