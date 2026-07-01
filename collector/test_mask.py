# -*- coding: utf-8 -*-
"""掩码层 mask.py 的测试（TDD）。运行：python test_mask.py"""
import sys
import mask

_res = []
def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    _res.append(ok)

# ===== mask_nickname：身份最敏感 → 保留首字、其余●（比掩一半更狠）=====
check("昵称·多字保留首字其余●", mask.mask_nickname("Haha同学在特斯拉"), "H" + "●"*9)
check("昵称·中文昵称不露首字", mask.mask_nickname("特斯拉洋子（包全国）"), "u" + "●"*9)
check("昵称·单字整体打码", mask.mask_nickname("猫"), "●")
check("昵称·空串原样", mask.mask_nickname(""), "")

# ===== mask_text：原话按敏感类别定向掩，视觉用 XXX =====
check("原话·带单位金额→XXX", mask.mask_text("手付5.59w"), "手付XXX")
check("原话·标签后数字→XXX", mask.mask_text("月供2691"), "月供XXX")
check("原话·价格等式多金额→XXX(裸数800保留)",
      mask.mask_text("26.35w-2w（国补）-800（老车主）=24.27W"),
      "XXX-XXX（国补）-800（老车主）=XXX")
check("原话·公开规格保留(不误杀)",
      mask.mask_text("风阻系数0.22，5.9秒破百"), "风阻系数0.22，5.9秒破百")
check("原话·联系方式token→XXX", mask.mask_text("加我微信"), "加我XXX")
check("原话·手机号→XXX", mask.mask_text("打13800138000"), "打XXX")
check("原话·自称名(ASCII词干)打断",
      mask.mask_text("Haha帮你查政策", nick="Haha同学在特斯拉"), "XXX帮你查政策")
check("原话·自称名(中文名词干)打断",
      mask.mask_text("哈莉统统安排", nick="哈莉（特斯拉分身）"), "XXX统统安排")
check("原话·自称名(品牌前缀剥离后的核心名)打断",
      mask.mask_text("洋子帮你提车", nick="特斯拉洋子（包全国）"), "XXX帮你提车")
check("原话·促销金额(无单位·带省补减礼遇立减标记)→XXX",
      mask.mask_text("车漆礼遇：8000，立减500，国补2000"),
      "车漆礼遇XXX，立减XXX，国补XXX")
check("原话·促销区间上界(已掩XXX旁的数字)→XXX",
      mask.mask_text("新购补2000-12000，地补1000-14000"),
      "新购补XXX-XXX，地补XXX-XXX")
check("原话·裸价算式(无单位)→XXX", mask.mask_text("26.3-2+0.8=25.1落地"), "XXX落地")
check("原话·N多万→XXX", mask.mask_text("我最后花了30多万"), "我最后花了XXX")
check("原话·规格数字不误杀", mask.mask_text("5.9秒破百，续航593公里"), "5.9秒破百，续航593公里")

# ===== deident_label：用真实特质拼去标识描述符（用户面主身份）=====
check("描述符·齐全但不露IP", mask.deident_label("四川", "已购", True), "Owner · Practitioner")
check("描述符·仅IP不展示", mask.deident_label("北京", "", False), "Respondent")
check("描述符·全空→匿名", mask.deident_label("NA", "", False), "Respondent")

# ===== mask_agent：组装用户面脱敏卡（维度全展 + 证据/原话掩 + 昵称掩 + 描述符）=====
_rec = {
    "nickname": "Haha同学在特斯拉", "ip": "四川", "decision_stage": "已购",
    "is_practitioner": 1, "role": "作者", "richness": 6, "focus_points": ["价格"],
    "stance_signals": {"职业": {"值": "特斯拉销售", "置信度": "high", "证据": "简介'特斯拉员工'"}},
    "grounding": "月供2691，加我微信",
}
_out = mask.mask_agent(_rec)
check("agent·主身份=英文去标识描述符", _out["label"], "Owner · Practitioner")
check("agent·昵称已掩", _out["masked_nick"], "H" + "●"*9)
check("agent·维度值英文展示", _out["stance"]["Occupation"]["value"], "Tesla sales")
check("agent·原话用户面英文摘要", _out["grounding"], "Source-backed signals: Tesla sales.")
check("agent·关注点维度英文展示", _out["focus_points"], ["Price"])

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
