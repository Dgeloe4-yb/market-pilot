# -*- coding: utf-8 -*-
"""极简内存固定窗口限流（单进程）。

MVP 用：模块级 dict 记录每个 key 的命中时间戳列表，按窗口裁剪过期项。
测试可 monkeypatch `_now` 控制时间。
"""
import time

# key -> list[float] 命中时间戳
_hits = {}


def _now():
    return time.time()


def check(key, max_hits, window_seconds):
    """记录一次命中并判断是否允许。

    窗口内命中数 < max_hits 返回 True（并记录本次），否则 False（不记录）。
    """
    now = _now()
    cutoff = now - window_seconds
    ts = [t for t in _hits.get(key, []) if t > cutoff]
    if len(ts) >= max_hits:
        _hits[key] = ts
        return False
    ts.append(now)
    _hits[key] = ts
    return True


def reset():
    _hits.clear()


def client_ip(request):
    """取真实客户端 IP：优先 X-Forwarded-For 首个，其次 X-Real-IP，最后 request.client.host。"""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    xri = request.headers.get("x-real-ip")
    if xri:
        return xri.strip()
    return request.client.host if request.client else "unknown"
