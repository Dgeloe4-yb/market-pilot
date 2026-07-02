# -*- coding: utf-8 -*-
"""范围闸 gate.py 的测试（TDD）。运行：python test_gate.py"""
import sys
import gate

_res = []
def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    _res.append(ok)

REJECT = "This request is outside the current Tesla research dataset. For custom research or additional data coverage, contact us at contact@renlab.ai."

# ===== tier1 正则快判：pass / reject / gray =====
check("tier1·小红书+特斯拉→pass",
      gate.tier1("我想看看在小红书平台上，大家对特斯拉这款汽车的真实反响"), "pass")
check("tier1·抖音(竞品平台)→reject",
      gate.tier1("我想看看在抖音上，大家对奔驰汽车的反响"), "reject")
check("tier1·竞品平台优先于品牌(抖音+特斯拉仍reject)",
      gate.tier1("抖音上大家对特斯拉怎么看"), "reject")
check("tier1·小红书+竞品品牌(无特斯拉)→reject",
      gate.tier1("小红书上大家对奔驰的看法"), "reject")
check("tier1·特斯拉在场即放行(哪怕对比竞品)",
      gate.tier1("特斯拉和比亚迪谁更值得买"), "pass")
check("tier1·ModelY系族词→pass", gate.tier1("Model Y 的做工怎么样"), "pass")
check("tier1·无平台无品牌→gray", gate.tier1("电动车续航焦虑大家怎么看"), "gray")

# ===== scope_gate：对外行为（含固定话术 + tier2 注入测试）=====
check("gate·query①放行", gate.scope_gate("小红书上大家对特斯拉的真实反响")["pass"], True)
g2 = gate.scope_gate("抖音上大家对奔驰汽车的反响")
check("gate·query②拒绝", g2["pass"], False)
check("gate·query②返回逐字固定话术", g2["message"], REJECT)
check("gate·gray走tier2(注入True)→放行",
      gate.scope_gate("电动车续航焦虑", tier2_fn=lambda q: True)["pass"], True)
check("gate·gray走tier2(注入False)→拒绝+话术",
      gate.scope_gate("电动车续航焦虑", tier2_fn=lambda q: False)["message"], REJECT)

# ===== route：招呼/闲聊 vs 域外研究 vs 域内（修"你好"被怼商业话术）=====
check("route·你好→chat", gate.route("你好")["kind"], "chat")
check("route·空→chat", gate.route("")["kind"], "chat")
check("route·谢谢→chat", gate.route("谢谢")["kind"], "chat")
check("route·在吗→chat", gate.route("在吗")["kind"], "chat")
check("route·域内研究→pass", gate.route("大家对特斯拉的真实反响")["kind"], "pass")
check("route·域外研究→reject(商业话术)", gate.route("抖音上大家对奔驰的看法")["kind"], "reject")
check("route·问好但带特斯拉→pass(不当闲聊)", gate.route("你好，特斯拉怎么样")["kind"], "pass")
check("route·chat话术友好且引导Tesla", "Tesla" in gate.route("你好")["message"], True)
check("route·chat话术为英文", "小红书" in gate.route("你好")["message"], False)
check("route·reject仍是固定商业话术", gate.route("抖音上大家对奔驰的看法")["message"], REJECT)

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
