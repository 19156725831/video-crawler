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

# ========= 常见搜索URL模板（自动猜测） =========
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

# ========= 视频链接特征（用于从搜索页提取视频URL） =========
VIDEO_PATTERNS = [
    re.compile(r'/video/[A-Za-z0-9]+'),           # B站
    re.compile(r'/watch\?v=[A-Za-z0-9_-]+'),      # YouTube
    re.compile(r'/v/[A-Za-z0-9]+'),               # 通用
    re.compile(r'/video/[0-9]+'),                 # 腾讯/西瓜等
    re.compile(r'/show/[A-Za-z0-9]+'),            # 优酷等
    re.compile(r'/play/[A-Za-z0-9]+'),            # 通用播放页
    re.compile(r'\.mp4(\?|$)'),                   # 直链mp4
    re.compile(r'/detail/[A-Za-z0-9]+'),          # 通用详情页
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}


def normalize_site(url):
    """把用户输入的网址规范化为 https://xxx.com 形式"""
    url = url.strip()
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def ytdlp_native_search(site_domain, keyword, num=8):
    """尝试用 yt-dlp 内置搜索（如果支持该平台）"""
    # 识别常见平台，映射到 yt-dlp 的搜索前缀
    domain_map = {
        'bilibili.com':   'bilisearch',
        'youtube.com':    'ytsearch',
        'youtu.be':       'ytsearch',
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
                    'title': entry.get('title', '未知标题'),
                    'url': vurl,
                })
        return videos if videos else None
    except Exception:
        return None


def fetch_search_results(site_url, keyword, max_results=10):
    """尝试自动拼接搜索URL，抓取搜索结果页里的视频链接"""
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
            # 尝试解码
            resp.encoding = resp.apparent_encoding or 'utf-8'
            soup = BeautifulSoup(resp.text, 'html.parser')

            # 提取所有 a 标签
            for a in soup.find_all('a', href=True):
                href = a['href']
                text = a.get_text(strip=True)
                if not text or len(text) < 4:
                    continue

                # 转绝对链接
                full_url = urljoin(search_url, href)

                # 检查是否像视频链接
                is_video = False
                for pat in VIDEO_PATTERNS:
                    if pat.search(full_url):
                        is_video = True
                        break
                if not is_video:
                    continue

                # 必须是目标站点内的链接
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
    """调用 yt-dlp 下载"""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "-o", os.path.join(save_dir, "%(title)s.%(ext)s"),
        "--merge-output-format", "mp4",
        url
    ]
    try:
        subprocess.run(cmd, check=True)
        print(f"\n✅ 下载完成！保存到 {save_dir} 文件夹。")
    except subprocess.CalledProcessError:
        print("\n❌ 下载失败：链接无效 / 需会员 / 平台限制。")
    except Exception as e:
        print(f"\n❌ 出错：{e}")


def main():
    save_dir = "downloads"
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)

    print("="*55)
    print("        自定义站点视频搜索下载器 v10.0")
    print("="*55)
    print("用法：输入任意网站网址 → 输入关键词 → 选视频下载")
    print("程序会自动搜索该网站，搜不到会打开浏览器兜底")
    print("="*55)

    while True:
        print("\n【1】输入网站搜索下载")
        print("【2】直接粘贴链接下载")
        print("【q】退出")
        mode = input("\n请选择：").strip().lower()

        if mode == 'q':
            print("再见！")
            break

        if mode == '2':
            url = input("请粘贴视频链接：").strip()
            if url:
                download(url, save_dir)
            continue

        if mode != '1':
            print("无效选项。")
            continue

        # ===== 输入网站 =====
        site_input = input("\n请输入网站网址（例如 bilibili.com 或 https://v.qq.com）：").strip()
        if not site_input:
            print("网址不能为空。")
            continue
        site_url = normalize_site(site_input)
        site_domain = urlparse(site_url).netloc
        print(f"目标网站：{site_url}")

        # ===== 输入关键词 =====
        keyword = input("请输入视频名称/关键词（中英文均可）：").strip()
        if not keyword:
            print("关键词不能为空。")
            continue

        # ===== 第一层：yt-dlp 内置搜索（B站/YouTube 等） =====
        print(f"\n[1/3] 正在尝试内置搜索...")
        videos = ytdlp_native_search(site_domain, keyword, num=8)
        source = "内置搜索"

        # ===== 第二层：自动爬取搜索结果页 =====
        if not videos:
            print(f"[2/3] 内置搜索不支持，尝试自动抓取搜索页...")
            videos = fetch_search_results(site_url, keyword, max_results=10)
            source = "网页抓取"
        else:
            print(f"[2/3] 内置搜索命中，跳过网页抓取。")

        # ===== 第三层：兜底，打开浏览器 =====
        if not videos:
            print(f"[3/3] 自动抓取失败，正在打开浏览器...")
            # 用最通用的搜索模板
            search_url = site_url.rstrip('/') + f'/search?q={urllib.parse.quote(keyword)}'
            webbrowser.open(search_url)
            print("\n👉 浏览器已打开该网站搜索页")
            print("👉 找到想要的视频后，复制地址栏链接回来粘贴\n")
            url = input("请粘贴视频链接（回车跳过）：").strip()
            if url:
                download(url, save_dir)
            continue

        # ===== 展示结果，选序号下载 =====
        print(f"\n[3/3] {source}找到 {len(videos)} 个视频：")
        print("-"*55)
        for i, v in enumerate(videos):
            print(f"  {i+1:2d}. {v['title']}")
        print("-"*55)

        sel = input("输入序号下载（回车跳过，输入 o 打开浏览器自己找）：").strip().lower()
        if sel == 'o':
            search_url = site_url.rstrip('/') + f'/search?q={urllib.parse.quote(keyword)}'
            webbrowser.open(search_url)
            url = input("找到视频后粘贴链接：").strip()
            if url:
                download(url, save_dir)
        elif sel.isdigit():
            idx = int(sel) - 1
            if 0 <= idx < len(videos):
                print(f"\n即将下载：{videos[idx]['title']}")
                download(videos[idx]['url'], save_dir)
            else:
                print("序号无效。")


if __name__ == "__main__":
    main()
