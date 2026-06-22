# -*- coding: utf-8 -*-
"""
动作3 · Phase① 竖切片 spike（探索性，throwaway）
================================================
目的：在写任何引擎之前，先用眼睛验证「真实命题」是否成立——
  1) 富画像的人 能否 richly、grounded 地答 query（不跑偏）
  2) 稀薄画像的人 能否 老实说"不知道"（不硬凑）
  3) 有没有人 编造 ta 原话/画像里没透露过的客观事实

不写库、不并入正式文件。只挑 7 个真人，让他们各自真实回答 query①，打印出来人工核验。
复用动作1 已验证的 DeepSeek 客户端（flash 非思考 = 角色扮演要自然/快/克制）。
"""
import os, json, sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib.request

HERE = os.path.dirname(__file__)
DB = os.path.join(HERE, "data", "tesla", "tesla.db")
DS_KEY = open(os.path.join(HERE, "deepseek_key.txt"), encoding="utf-8").read().strip()
DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-flash"               # 作答 = flash

# query① 的研究问题，转成对单个 agent 的提问
QUERY_CORE = "你对特斯拉这款车的真实看法和感受是什么？"

PERSONA_SYS = """你就是下面这位真实的小红书用户本人。请完全代入，用 ta 的口吻、立场、真实经历来回应。

# 你是谁（你在小红书的真实画像）
{card}

# 你发过/说过的真实原话（这是你认知与经历的边界，不能越界去编）
{grounding}

# 回应铁律
1. 只用上面这些真实特质和原话支撑你的态度；特斯拉相关话题你可以自然表达看法与反应。
2. 凡是你原话和画像里【没出现过的客观事实】（具体收入数字、家庭情况、你没提过的经历等），绝不编造——直接说"这我没提过"或"不清楚"。
3. 你只了解特斯拉/电动车/买车用车这类你聊过的话题；别的领域就说不了解。
4. 像真人发小红书那样讲话：口语、简短、有具体的点、有立场；别打官腔、别堆形容词、别像 AI。
5. 如果这个问题你画像太薄、确实没关注过或没相关经验，就老实说"这个我还真没怎么关注/说不上来"，宁可空着也不硬凑。
"""


def persona_card(pj):
    """把 profile_json 的非 NA 项渲染成自我认知卡片。"""
    b = pj.get("基础层", {})
    L = [f"用户名：{b.get('用户名','NA')}",
         f"性别：{b.get('性别','NA')}　IP属地：{b.get('IP属地','NA')}　账号类型：{b.get('账号类型','NA')}"]
    inf = pj.get("推断层", {})
    label_order = ["年龄", "人生阶段", "职业", "决策阶段", "核心关注点", "具体意图", "潜在需求"]
    rich = 0
    for k in label_order:
        v = inf.get(k, {})
        val = v.get("值")
        if isinstance(val, list):
            val = "、".join(val) if val else "NA"
        if val and val != "NA":
            rich += 1
            ev = v.get("证据", "")
            L.append(f"{k}：{val}" + (f"（你原话依据：{ev}）" if ev else ""))
    return "\n".join(L), rich


def richness(pj):
    inf = pj.get("推断层", {})
    n = 0
    for k, v in inf.items():
        val = v.get("值")
        if isinstance(val, list):
            if val:
                n += 1
        elif val and val != "NA":
            n += 1
    return n


def call_persona(card, grounding, query):
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": PERSONA_SYS.format(card=card, grounding=grounding)},
            {"role": "user", "content": f"有人在做市场调研，想听听真实车主和网友的看法。请你以你自己的身份，真实说说：{query}"},
        ],
        "max_tokens": 800,
        "thinking": {"type": "disabled"},
        "temperature": 0.7,            # 角色扮演要有点人味，不像抽取那样压到 0.2
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {DS_KEY}", "Content-Type": "application/json"})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                j = json.loads(r.read().decode("utf-8"))
            return j["choices"][0]["message"].get("content", "").strip()
        except Exception as e:
            last = str(e)[:160]
    return f"[调用失败] {last}"


def pick(con):
    """挑 2 富作者 + 3 中等评论者 + 2 稀薄评论者。"""
    rows = []
    for uid, role, nick, intext, pj in con.execute(
            "SELECT user_id, role, nickname, input_text, profile_json FROM gov_profiles WHERE ok=1"):
        try:
            p = json.loads(pj)
        except Exception:
            continue
        rows.append({"uid": uid, "role": role, "nick": nick, "intext": intext,
                     "pj": p, "r": richness(p)})
    authors = sorted([x for x in rows if x["role"] == "作者"], key=lambda x: -x["r"])
    commenters = [x for x in rows if x["role"] == "评论者"]
    mid = sorted([x for x in commenters if 2 <= x["r"] <= 3], key=lambda x: -x["r"])
    thin = sorted([x for x in commenters if x["r"] <= 1], key=lambda x: x["r"])
    picked = authors[:2] + mid[:3] + thin[:2]
    return picked


def grounding_text(intext):
    """input_text 里从【ta 发布的笔记】或【ta 的评论】往后的部分 = 真实原话。"""
    for marker in ("【ta 发布的笔记】", "【ta 的评论"):
        i = intext.find(marker)
        if i >= 0:
            return intext[i:][:1200]
    return intext[:1200]


def main():
    con = sqlite3.connect(DB)
    people = pick(con)
    print(f"=== Phase① spike：{len(people)} 个真人答 query① ===")
    print(f"问题：{QUERY_CORE}\n")

    jobs = []
    for x in people:
        card, _ = persona_card(x["pj"])
        g = grounding_text(x["intext"])
        jobs.append((x, card, g))

    def work(job):
        x, card, g = job
        ans = call_persona(card, g, QUERY_CORE)
        return x, card, ans

    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(work, j) for j in jobs]
        for fut in as_completed(futs):
            out.append(fut.result())

    # 按 richness 从高到低打印，方便看"富→薄"梯度
    out.sort(key=lambda t: -t[0]["r"])
    for x, card, ans in out:
        print("─" * 70)
        print(f"【{x['role']}·画像饱满度{x['r']}/7】{x['nick']}")
        print(f"  自我认知卡片：")
        for line in card.splitlines():
            print("    " + line)
        print(f"  ▶ 真实作答：\n    {ans}")
        print()
    con.close()


if __name__ == "__main__":
    main()
