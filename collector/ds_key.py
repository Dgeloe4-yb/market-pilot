"""DeepSeek API key 读取（统一入口）。

生产环境优先读环境变量 DEEPSEEK_KEY；本地兜底读 deepseek_key.txt。
这样 key 不必随代码进 git，服务器上只设环境变量即可。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load_ds_key():
    env = os.environ.get("DEEPSEEK_KEY")
    if env and env.strip():
        return env.strip()
    return open(os.path.join(HERE, "deepseek_key.txt"), encoding="utf-8").read().strip()
