import os
import re
import sys
import time
import urllib.request
from urllib.parse import urljoin, urlparse
import subprocess

ROOT_URL = 'https://physionet.org/files/mimic3wdb-matched/1.0/'
LOCAL_ROOT = 'mimic3wdb-matched'

HTML_LINK_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)


def fetch_html(url):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'python-urllib/3'
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', errors='ignore')


def parse_links(html):
    return [href for href in HTML_LINK_RE.findall(html)]


def download_file(url, dest_path):
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    print(f'DOWNLOAD {url} -> {dest_path}')
    cmd = [
        'curl.exe',
        '-C', '-',
        '-L',
        '-o', dest_path,
        url
    ]
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as exc:
        print(f'ERROR downloading {url}: {exc}')


def crawl_and_download(root_url, local_root, max_downloads=None, dry_run=False):
    visited = set()
    queue = [root_url]
    downloaded = 0

    while queue:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)

        print(f'CRAWL {url}')
        try:
            html = fetch_html(url)
        except Exception as exc:
            print(f'ERROR fetching {url}: {exc}')
            continue

        links = parse_links(html)
        for href in links:
            if href in ('../', '/'):
                continue
            target_url = urljoin(url, href)
            parsed = urlparse(target_url)
            if parsed.path.endswith('/'):
                if target_url not in visited:
                    queue.append(target_url)
                continue

            rel_path = os.path.relpath(parsed.path, '/protected/published-projects/mimic3wdb-matched/1.0')
            rel_path = rel_path.lstrip(os.sep)
            dest_path = os.path.join(local_root, rel_path.replace('/', os.sep))
            if os.path.exists(dest_path):
                print(f'SKIP exists {dest_path}')
                continue
            if dry_run:
                print(f'WILL DOWNLOAD {target_url} -> {dest_path}')
            else:
                download_file(target_url, dest_path)
            downloaded += 1
            if max_downloads is not None and downloaded >= max_downloads:
                print(f'REACHED MAX DOWNLOADS: {max_downloads}')
                return
            time.sleep(0.1)

    print('DONE crawling and downloading.')


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Download MIMIC-III matched subset from PhysioNet using curl.')
    parser.add_argument('--local-root', default=LOCAL_ROOT, help='Local download root folder.')
    parser.add_argument('--max-downloads', type=int, default=None, help='Maximum number of files to download.')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be downloaded without downloading.')
    args = parser.parse_args()

    if not os.path.exists(args.local_root):
        os.makedirs(args.local_root, exist_ok=True)
    crawl_and_download(ROOT_URL, args.local_root, max_downloads=args.max_downloads, dry_run=args.dry_run)
