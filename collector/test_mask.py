# -*- coding: utf-8 -*-
"""User-facing deterministic masking tests. Run: python test_mask.py"""

import json
import sys

import mask


_results = []


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {ascii(got)}")
        print(f"      want: {ascii(want)}")
    _results.append(ok)


check("nickname keeps only safe ASCII initial", mask.mask_nickname("Haha同学在特斯拉"), "H" + "●" * 9)
check("Chinese nickname exposes no character", mask.mask_nickname("特斯拉洋子（包全国）"), "u" + "●" * 9)
check("single-character nickname is fully masked", mask.mask_nickname("猫"), "●")
check("empty nickname stays empty", mask.mask_nickname(""), "")

money = "手付5.59w，月供2691，优惠8000，国补2000-12000，26.3-2+0.8=25.1，收入30多万"
check("money values and formula remain exact", mask.mask_text(money), money)
check(
    "public non-money numeric specifications remain exact",
    mask.mask_text("风阻系数0.22，5.9秒破百，续航593公里"),
    "风阻系数0.22，5.9秒破百，续航593公里",
)
check("mobile number is masked", mask.mask_text("打13800138000"), "打XXX")
check(
    "formatted international mobile number is masked",
    mask.mask_text("电话 +86 138-0013-8000"),
    "XXX XXX",
)
check(
    "email is masked",
    mask.mask_text("邮箱 alice.seller@example.com"),
    "XXX XXX",
)
check(
    "WeChat handle is masked",
    mask.mask_text("加我微信：alice_2026"),
    "加我XXX",
)
check(
    "direct URL is masked",
    mask.mask_text("详情 https://www.xiaohongshu.com/explore/abc?x=1"),
    "详情 XXX",
)
check(
    "QR navigation is masked",
    mask.mask_text("扫码看二维码"),
    "XXX看XXX",
)
check(
    "ASCII self-reference is masked",
    mask.mask_text("Haha帮你查政策", nick="Haha同学在特斯拉"),
    "XXX帮你查政策",
)
check(
    "Chinese self-reference is masked",
    mask.mask_text("洋子帮你提车", nick="特斯拉洋子（包全国）"),
    "XXX帮你提车",
)
check(
    "explicit sensitive identifiers are masked",
    mask.mask_text(
        "账号 account-fixture-001，REDnote note-777，来自广东",
        sensitive_values=("account-fixture-001", "note-777", "广东"),
    ),
    "XXX，REDnote XXX，来自XXX",
)
check(
    "labeled account and REDnote identifiers are masked without metadata",
    mask.mask_text("账号 ID: account_123，REDnote ID: note_456，小红书号 xhs_789"),
    "XXX，XXX，XXX",
)
check(
    "bare stable account identifier is masked without metadata",
    mask.mask_text("来源 account-fixture-001"),
    "来源 XXX",
)
check(
    "REDnote app deep link is masked",
    mask.mask_text("主页 xhsdiscover://user/account-fixture-001"),
    "主页 XXX",
)
check(
    "QR-carried app URI is masked",
    mask.mask_text("二维码 rednote://profile/account-fixture-001"),
    "XXX XXX",
)
phone_like_money = (
    "收入13800138000元，报价13800138000元，金额¥13800138000，"
    "预算13800138000，成本13800138000，purchase budget 13800138000"
)
check(
    "phone-like monetary values take precedence over phone masking",
    mask.mask_text(phone_like_money),
    phone_like_money,
)
check(
    "unlabeled eleven-digit phone remains masked",
    mask.mask_text("号码13800138000"),
    "号码XXX",
)
check(
    "English words ending in money keywords do not protect phone numbers",
    mask.mask_text(
        "parent 13800138000, please 13800138000, different 13800138000"
    ),
    "parent XXX, please XXX, different XXX",
)
english_phone_like_money = (
    "rent 13800138000, lease: 13800138000, purchase budget 13800138000"
)
check(
    "bounded English money keywords preserve phone-like amounts",
    mask.mask_text(english_phone_like_money),
    english_phone_like_money,
)

check("English deidentified label omits IP", mask.deident_label("四川", "已购", True), "Owner · Practitioner")
check("English fallback label omits IP", mask.deident_label("北京", "", False), "Respondent")
check("Chinese fallback label omits IP", mask.deident_label("广东", "", False, "zh-CN"), "受访者")

record = {
    "nickname": "Haha同学在特斯拉",
    "ip": "四川",
    "decision_stage": "已购",
    "is_practitioner": 1,
    "role": "作者",
    "richness": 6,
    "focus_points": ["价格"],
    "stance_signals": {
        "职业": {
            "值": "特斯拉销售",
            "置信度": "high",
            "证据": "Haha来自四川，月供2691，微信 alice_2026",
        }
    },
}
projected_agent = mask.mask_agent(record, "zh-CN")
serialized_agent = json.dumps(projected_agent, ensure_ascii=False)
check("agent projection drops per-person IP field", "ip" in projected_agent, False)
check("agent projection hides nickname", "Haha" in serialized_agent, False)
check("agent projection hides IP value", "四川" in serialized_agent, False)
check("agent projection keeps money value", "月供2691" in serialized_agent, True)
check("agent projection hides contact handle", "alice_2026" in serialized_agent, False)
check("legacy integer practitioner flag is accepted", projected_agent["is_practitioner"], True)
check("legacy integer richness is accepted", projected_agent["richness"], 6)

invalid_scalar_agent = dict(record, is_practitioner="false", richness=float("nan"))
invalid_scalar_projection = mask.mask_agent(invalid_scalar_agent, "zh-CN")
check(
    "string boolean practitioner flag fails closed",
    invalid_scalar_projection["is_practitioner"],
    False,
)
check(
    "non-finite richness fails closed",
    invalid_scalar_projection["richness"],
    0,
)
check(
    "boolean richness fails closed",
    mask.mask_agent(dict(record, richness=True), "zh-CN")["richness"],
    0,
)
check(
    "negative richness fails closed",
    mask.mask_agent(dict(record, richness=-1), "zh-CN")["richness"],
    0,
)

print(f"\n{sum(_results)}/{len(_results)} passed")
sys.exit(0 if all(_results) else 1)
