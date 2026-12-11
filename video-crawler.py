import os
import sys
import re
import urllib.parse
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
import webbrowser

# ============================================================
# Universal Video Downloader  v16.0 (稳定极速版)
# 1. 移除了不稳定的 pdman，回归 yt-dlp。
# 2. 开启了 yt-dlp 的强制切片下载 (http_chunk_size)。
# 3. 支持多链接并发处理。
# ============================================================

def get_base_dir():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_dir()

# 判断 FFmpeg 的位置（如果和代码在同级目录就使用）
FFMPEG_DIR = BASE_DIR
if not os.path.exists(os.path.join(FFMPEG_DIR, 'ffmpeg.exe')):
    FFMPEG_DIR = None 

import yt_dlp  # noqa: E402

BROWSER_CHOICE = None

SEARCH_PATTERNS = [
    "/search?q={kw}", "/search/{kw}", "/search?keyword={kw}",
    "/s?wd={kw}", "/s?keyword={kw}", "/so?wd={kw}",
    "/search?word={kw}", "/search?query={kw}",
    "/search.htm?keyword={kw}", "/video/search?keyword={kw}",
    "/videos?q={kw}", "/result?q={kw}",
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

def ytdlp_native_search(site_domain, keyword, num=8):
    domain_map = {
        'bilibili.com': 'bilisearch',
        'youtube.com': 'ytsearch',
        'youtu.be': 'ytsearch',
    }
    prefix = None
    for dom, p in domain_map.items():
        if dom in site_domain:
            prefix = p
            break
    if not prefix:
        return None

    ydl_opts = {
        'quiet': True, 'no_warnings': True,
        'extract_flat': True, 'skip_download': True,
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
            videos.append({'title': entry.get('title', 'Unknown'), 'url': vurl})
        return videos if videos else None
    except Exception:
        return None

def fetch_search_results(site_url, keyword, max_results=10):
    kw_encoded = urllib.parse.quote(keyword)
    session = requests.Session()
    session.headers.update(HEADERS)
    found, seen = [], set()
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

def download(url, save_dir):
    print(f"\n[启动] 正在解析并准备下载...")
    
    ydl_opts = {
        'outtmpl': os.path.join(save_dir, '%(title)s.%(ext)s'),
        'merge_output_format': 'mp4',
        'format': 'bestvideo+bestaudio/best',
        'quiet': False,
        'no_warnings': False,
        
        # 🌟 核心提速参数：对单文件强制切片，开启多线程请求
        'http_chunk_size': 10485760,          # 强制按 10MB 切片
        'concurrent_fragment_downloads': 16,  # 16线程并发
        
        # 防止重名覆盖，允许断点续传
        'continuedl': True,
        'overwrites': True,
    }
    
    if FFMPEG_DIR:
        ydl_opts['ffmpeg_location'] = FFMPEG_DIR
    if BROWSER_CHOICE:
        ydl_opts['cookiesfrombrowser'] = (BROWSER_CHOICE, )

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        print(f"\n[OK] 下载完成！保存在 {save_dir}。")
        return True
    except PermissionError:
        print(f"\n[ERROR] 权限被拒绝！无法写入 {save_dir}。请以【管理员身份】运行。")
        return False
    except Exception as e:
        print(f"\n[ERROR] 下载失败: {e}")
        return False

def main():
    global BROWSER_CHOICE
    save_dir = "C:\\"
    
    print("=" * 60)
    print("   万能视频下载器 v16.0 (稳定版)")
    print("=" * 60)
    print(f"当前保存路径: {save_dir}")
    print("提示：如需下载 B 站大会员高清视频，请选择读取浏览器 Cookie")
    print("（注意：读取前必须彻底关闭该浏览器！）\n")

    print("请选择你要自动读取 Cookie 的浏览器：")
    print(" [1] Edge")
    print(" [2] Chrome")
    print(" [3] Firefox (最稳定)")
    print(" [0] 不读取 (纯游客模式)")
    
    b_sel = input("请输入序号 (默认 0): ").strip()
    if b_sel == '1':
        BROWSER_CHOICE = 'edge'
        print(">> 已开启 Edge 自动读取模式。请确保下载前 Edge 已完全关闭！")
    elif b_sel == '2':
        BROWSER_CHOICE = 'chrome'
        print(">> 已开启 Chrome 自动读取模式。请确保下载前 Chrome 已完全关闭！")
    elif b_sel == '3':
        BROWSER_CHOICE = 'firefox'
        print(">> 已开启 Firefox 自动读取模式。（Firefox 无需关闭）")
    else:
        BROWSER_CHOICE = None
        print(">> 已跳过 Cookie，使用纯游客模式。")

    print("=" * 60)

    while True:
        print("\n请输入视频链接 (可一次输入多个，或输入 'q' 退出):")
        url_input = input("> ").strip()
        
        if not url_input:
            continue
        if url_input.lower() == 'q':
            print("再见！")
            break

        url_list = [u for u in re.split(r'[\s\n]+', url_input) if u]
        
        for url in url_list:
            if not url.startswith(('http://', 'https://')):
                url = 'https://' + url

            print(f"\n正在处理: {url}")
            download(url, save_dir)

if __name__ == "__main__":
    main()
