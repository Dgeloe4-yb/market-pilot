"""
把 early_test.db 里每篇笔记的原图下载到本地 collector/imgs/<note_id>/<i>.webp
用法：python fetch_images.py
下完后再跑 view.py，看板会自动引用本地图（不再怕签名 URL 过期裂图）。
"""

import os                                                  # 路径/建目录
import io                                                   # 字节流喂给 PIL
import json                                                # 解析 doc
import time                                                # 下载间隔，温柔点别被 CDN 限
import sqlite3                                             # 读库
import urllib.request                                      # 下载
from PIL import Image                                      # 统一转 JPEG（小红书 webp 浏览器不一定认）

DB = "early_test.db"                                       # 数据库（早期遗留小库）
IMGDIR = "imgs"                                            # 本地图片根目录
UA = {"User-Agent": "Mozilla/5.0"}                         # 伪装常规浏览器，CDN 才给图


def dl(url, path):                                         # 下载单张并转成标准 JPEG（已存在则跳过）
    if os.path.exists(path):                               # 幂等：下过就不重下
        return "skip"
    req = urllib.request.Request(url, headers=UA)          # 带 UA 请求
    data = urllib.request.urlopen(req, timeout=30).read()  # 拉原始字节（小红书 VP8X webp）
    im = Image.open(io.BytesIO(data)).convert("RGB")       # PIL 解码 → 去 alpha，统一 RGB
    os.makedirs(os.path.dirname(path), exist_ok=True)      # 确保目录在
    im.save(path, "JPEG", quality=85)                      # 重编码为标准 JPEG，浏览器必认
    return f"ok {im.size[0]}x{im.size[1]}"


def main():
    db = sqlite3.connect(DB)
    ok = skip = fail = 0                                   # 计数
    for nid, doc in db.execute("SELECT note_id, doc FROM notes"):
        imgs = json.loads(doc).get("content", {}).get("images")  # 取图 URL 列表
        if not isinstance(imgs, list):                     # 老样本存的是数量，跳过
            continue
        for i, u in enumerate(imgs):                       # 逐张
            if not u:                                      # 空 URL
                continue
            path = os.path.join(IMGDIR, nid, f"{i}.jpg")   # 本地落点：imgs/<note_id>/<i>.jpg
            try:
                res = dl(u, path)                          # 下
                skip += res == "skip"                      # 统计
                ok += res != "skip"
            except Exception as e:                         # 单张失败不影响其它
                fail += 1
                print("fail", nid[:8], i, str(e)[:50])
            time.sleep(0.1)                                # 轻微限速
    print(f"done: 下载 {ok} / 跳过 {skip} / 失败 {fail}，目录 {os.path.abspath(IMGDIR)}")


if __name__ == "__main__":
    main()
