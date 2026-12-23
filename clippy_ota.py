# -*- coding: utf-8 -*-
"""GitHub Release OTA 纯逻辑：版本比较 / asset 选择 / 下载 / 校验 / 错误分类。

与 Tk 界面解耦，可独立单元测试；clippy_pet.py 重新导出这些名称以保持兼容。
"""
import hashlib
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

GITHUB_REPO = "likanchen/clippy-pet-desktop"
GITHUB_API_LATEST = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO
UPDATE_HTTP_TIMEOUT = 10
USER_AGENT = "ClippyPet"


def _parse_version(tag):
    """'v0.2.7' / '0.3' / 'v1.0.0-beta.1' -> (0,2,7)/(0,3)/(1,0,0)；不可解析返回 None。"""
    s = str(tag or "").strip().lstrip("vV")
    if not s:
        return None
    s = s.split("-")[0].split("+")[0]
    parts = []
    for p in s.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        if not digits:
            return None
        parts.append(int(digits))
    return tuple(parts) or None


def _is_newer(latest_tag, current_version):
    """latest_tag 是否比 current_version 新；任一不可解析返回 False。"""
    a, b = _parse_version(latest_tag), _parse_version(current_version)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _short_err(err):
    """取异常信息首行并截断，用于气泡展示。"""
    s = str(err or "").strip().splitlines()
    return (s[0] if s else "unknown")[:80]


# 最近一次成功响应缓存（ETag/If-None-Match，仅主 API；镜像不带 ETag 防 304 语义不一致）
_RELEASE_CACHE = {"etag": "", "release": None}


def _reset_release_cache():
    _RELEASE_CACHE.update({"etag": "", "release": None})


def _api_mirror_url(url, mirror):
    """镜像前缀只接受 http(s)，返回 <mirror>/<完整 API URL>；否则空串。"""
    m = (mirror or "").strip().rstrip("/")
    if not m or not (m.startswith("https://") or m.startswith("http://")):
        return ""
    return m + "/" + url


def _fetch_release_latest(mirror=""):
    """请求 GitHub 最新 release JSON；支持 API 镜像回退 + ETag 304 缓存。
    主 API 失败（网络/限流）时尝试 `<mirror>/<api-url>`；304 返回内存缓存；
    网络/解析全失败抛最后一个异常（不返回过期缓存，避免误报已是最新）。"""
    urls = [GITHUB_API_LATEST]
    mir = _api_mirror_url(GITHUB_API_LATEST, mirror)
    if mir:
        urls.append(mir)
    cached = _RELEASE_CACHE.get("release")
    etag = _RELEASE_CACHE.get("etag") or ""
    last: Exception | None = None
    for i, url in enumerate(urls):
        headers = {"Accept": "application/vnd.github+json",
                   "User-Agent": USER_AGENT}
        if etag and i == 0:
            headers["If-None-Match"] = etag
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=UPDATE_HTTP_TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8"))
                new_etag = ""
                resp_headers = getattr(r, "headers", None)
                if resp_headers is not None:
                    new_etag = (resp_headers.get("ETag")
                                or resp_headers.get("etag") or "")
                _RELEASE_CACHE["etag"] = new_etag
                _RELEASE_CACHE["release"] = data
                return data
        except urllib.error.HTTPError as e:
            if e.code == 304 and cached is not None:
                return cached
            last = e
        except Exception as e:
            last = e
    if last is not None:
        raise last
    raise RuntimeError("release fetch failed")


def _pick_update_assets(release):
    """从 release assets 中挑 Windows 安装包(.exe)与 SHA256SUMS.txt。
    返回 (exe_asset, sums_asset)；找不到为 (None, None)。"""
    exe = sums = None
    for a in (release.get("assets") or []):
        name = str(a.get("name") or "").lower()
        if exe is None and name.endswith(".exe") and "clippypet" in name:
            exe = a
        elif sums is None and name in ("sha256sums.txt", "sha256.txt"):
            sums = a
    return exe, sums


def _pick_onedir_asset(release):
    """选择 onedir 更新包（ClippyPet-vX-windows-dir.zip）；找不到返回 None。"""
    for a in (release.get("assets") or []):
        name = str(a.get("name") or "").lower()
        if name.startswith("clippypet-") and name.endswith("-windows-dir.zip"):
            return a
    return None


def _expected_sha256(sums_text, asset_name):
    """从 SHA256SUMS.txt 内容找 asset_name 的哈希（兼容 git 风格 * 前缀）。"""
    for line in (sums_text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].lstrip("*") == asset_name:
            return parts[0].lower()
    return None


_UPDATE_URL_HOSTS = ("github.com", "api.github.com",
                     "objects.githubusercontent.com",
                     "github-releases.githubusercontent.com",
                     "release-assets.githubusercontent.com")


def _expected_digest(asset):
    """GitHub API 的 asset['digest']（形如 'sha256:<64hex>'）；无/格式错返回 None。"""
    d = str((asset or {}).get("digest") or "").strip().lower()
    if (d.startswith("sha256:") and len(d) == 71
            and all(c in "0123456789abcdef" for c in d[7:])):
        return d[7:]
    return None


def _is_allowed_update_url(url):
    """官方 release 资产只允许 HTTPS + GitHub 域名（镜像前缀由用户配置，另行放行）。"""
    try:
        p = urllib.parse.urlsplit(str(url))
    except Exception:
        return False
    return p.scheme == "https" and p.hostname in _UPDATE_URL_HOSTS


def _sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download_to(url, dest, progress_cb=None, cancel=None,
                 keep_part_on_error=False):
    """下载 url 到 dest（.part 临时文件 + 原子改名）。
    断点续传：已有 .part 且服务器回 206 时追加续写；回 200 则从头重下。
    progress_cb(0-99) 在下载线程回调，勿直接触碰控件；
    cancel 为 threading.Event，置位后尽快中止并清理 .part。
    keep_part_on_error=True 时网络失败保留 .part 以便下次续传（皮肤下载用）。"""
    tmp = dest + ".part"
    try:
        for attempt in range(2):
            if cancel is not None and cancel.is_set():
                raise RuntimeError("cancelled")
            if attempt:
                # 416 说明旧 .part 不可用（已完整或比远端大）：删除后从头下载
                try:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                except OSError:
                    pass
            pos = os.path.getsize(tmp) if os.path.exists(tmp) else 0
            headers = {"User-Agent": USER_AGENT,
                       "Accept-Encoding": "identity"}
            mode = "wb"
            if pos > 0:
                headers["Range"] = "bytes=%d-" % pos
                mode = "ab"
            req = urllib.request.Request(url, headers=headers)
            try:
                resp = urllib.request.urlopen(req, timeout=UPDATE_HTTP_TIMEOUT)
            except urllib.error.HTTPError as e:
                if e.code == 416 and pos > 0 and attempt == 0:
                    continue                     # 清掉旧 .part 后重试一次
                raise
            with resp as r:
                status = getattr(r, "status", 0) or r.getcode()
                if pos > 0 and status != 206:
                    pos, mode = 0, "wb"    # 服务器不支持续传：从头
                total = int(r.headers.get("Content-Length") or 0)
                if pos and status == 206:
                    total += pos               # Content-Length 仅为本次段长
                done = pos
                with open(tmp, mode) as f:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise RuntimeError("cancelled")
                        chunk = r.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        if progress_cb and total > 0:
                            progress_cb(min(99, done * 100 // total))
            if total > 0 and done < total:
                raise IOError("incomplete download: %d/%d bytes" % (done, total))
            os.replace(tmp, dest)
            return dest
    except Exception as err:
        cancelled = cancel is not None and cancel.is_set()
        bad_part = isinstance(err, urllib.error.HTTPError) and err.code == 416
        if (not keep_part_on_error) or cancelled or bad_part:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        raise
    return dest


def _apply_mirror(url, mirror):
    """镜像前缀（ghproxy 类）：仅改写 github.com 系下载/原始地址。"""
    m = (mirror or "").strip().rstrip("/")
    if not m:
        return url
    for pre in ("https://github.com/",
                "https://objects.githubusercontent.com/",
                "https://raw.githubusercontent.com/"):
        if url.startswith(pre):
            return m + "/" + url
    return url


def _download_candidates(url, mirror):
    """官方 GitHub URL + 可选镜像前缀候选（镜像仅允许 http/https）。"""
    urls = [url] if _is_allowed_update_url(url) else []
    if not urls:
        return []
    mirrored = _apply_mirror(url, mirror)
    if mirrored != url and mirrored not in urls and (
            mirrored.startswith("https://") or mirrored.startswith("http://")):
        urls.append(mirrored)
    return urls


def _notes_excerpt(body, limit=44):
    """Release notes 首行摘要（去 markdown 记号），供 OTA 气泡展示。"""
    for raw in str(body or "").splitlines():
        s = raw.strip()
        if s.startswith("#"):          # markdown 标题行不当正文
            continue
        line = s.lstrip("-*").strip().replace("**", "").replace("`", "")
        if len(line) >= 6:
            return line[:limit]
    return ""


def _release_notes_text(body, max_lines=3, limit=52):
    """多行 release notes 摘要（最多 max_lines 行，每行 limit 字符），供 OTA 气泡。"""
    out = []
    for raw in str(body or "").splitlines():
        s = raw.strip()
        if s.startswith("#"):
            continue
        line = s.lstrip("-*").strip().replace("**", "").replace("`", "")
        if len(line) >= 6:
            out.append(line[:limit])
            if len(out) >= max_lines:
                break
    return "\n".join(out)


def _classify_update_error(err):
    """区分 网络不通 / 限流 / 其他，气泡文案不同。"""
    if isinstance(err, urllib.error.HTTPError):
        if err.code in (403, 429):
            return "ratelimit"
        return "http"
    if isinstance(err, (urllib.error.URLError, socket.timeout, TimeoutError,
                        ConnectionError)):
        return "net"
    return "other"
