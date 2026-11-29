import os
import sys
import re
import json
import urllib.parse
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
import webbrowser

# ============================================================
# Universal Video Searcher & Downloader  v11.0 (EXE-ready)
# Uses yt-dlp Python API directly — no subprocess calls.
# Bundles ffmpeg inside the EXE for true standalone use.
# ============================================================

# -------- Resolve ffmpeg path (works both in dev & packaged EXE) --------
def get_base_dir():
    """When frozen by PyInstaller, resources live in sys._MEIPASS."""
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_dir()
FFMPEG_DIR = BASE_DIR  # ffmpeg.exe sits next to crawler.py / inside EXE

# Inject ffmpeg location into PATH so yt-dlp can find it
os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

import yt_dlp  # noqa: E402  (import after PATH is set)

# -------- Search URL patterns --------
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
    url = url.strip()
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


# -------- Native search via yt-dlp Python API --------
def ytdlp_native_search(site_domain, keyword, num=8):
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

    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'extract_flat': True,
        'skip_download': True,
        'nocheckcertificate': True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"{prefix}{num}:{keyword}", download=False)
        videos = []
        for entry in info.get('entries', []) or []:
            if not entry:
                continue
            vurl = entry.get('url') or entry.get('webpage_url') or ''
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


# -------- HTML scraping fallback --------
def fetch_search_results(site_url, keyword, max_results=10):
    kw_encoded = urllib.parse.quote(keyword)
    session = requests.Session()
    session.headers.update(HEADERS)

    found = []
    seen = set()

    for pat in SEARCH_PATTERNS:
        surl = site_url.rstrip('/') + pat.format(kw=kw_encoded)
        try:
            resp = session.get(surl, timeout=10, allow_redirects=True)
            if resp.status_code != 200:
                continue
            resp.encoding = resp.apparent_encoding or 'utf-8'
            soup = BeautifulSoup(resp.text, 'html.parser')

            for a in soup.find_all('a', href=True):
                href = a['href']
                text = a.get_text(strip=True)
                if not text or len(text) < 4:
                    continue
                full = urljoin(surl, href)
                if not any(p.search(full) for p in VIDEO_PATTERNS):
                    continue
                if urlparse(full).netloc != urlparse(site_url).netloc:
                    continue
                if full in seen:
                    continue
                seen.add(full)
                found.append({'title': text[:60], 'url': full})
                if len(found) >= max_results:
                    break
            if len(found) >= max_results:
                break
        except Exception:
            continue
    return found if found else None


# -------- Download via yt-dlp Python API --------
def download(url, save_dir):
    outtmpl = os.path.join(save_dir, '%(title)s.%(ext)s')
    ydl_opts = {
        'outtmpl': outtmpl,
        'merge_output_format': 'mp4',
        'ffmpeg_location': FFMPEG_DIR,
        'nocheckcertificate': True,
        'quiet': False,
        'no_warnings': False,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        print(f"\n[OK] Download complete! Saved to {save_dir}/ folder.")
    except Exception as e:
        print(f"\n[ERROR] Download failed: {e}")


# -------- Main loop --------
def main():
    save_dir = "downloads"
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)

    print("=" * 55)
    print("   Universal Video Searcher & Downloader  v11.0")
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

        site_input = input("\nEnter website URL (e.g. bilibili.com): ").strip()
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

        # Layer 1
        print(f"\n[1/3] Trying built-in search...")
        videos = ytdlp_native_search(site_domain, keyword, num=8)
        source = "built-in"

        # Layer 2
        if not videos:
            print(f"[2/3] Built-in not supported, trying page scraping...")
            videos = fetch_search_results(site_url, keyword, max_results=10)
            source = "web scrape"
        else:
            print(f"[2/3] Built-in search succeeded, skipping scraping.")

        # Layer 3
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
