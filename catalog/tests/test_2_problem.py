"""문제 2 골드 회원가 — 재현 테스트. 고치기 전에는 실패가 정상이고, 고친 뒤 통과해야 한다.

값은 업무 규칙(docs/rules-2.md)으로 계산한 값이다. G1 · G2는 검증 기준의 통과 조건대로
측정과 같은 함수(follow_report · source_report)로 확인한다.
"""

from django.test import SimpleTestCase, TestCase, override_settings

from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import screen_prices
from harness.problems.p2_member_price import follow_report, source_report

SLUG = "walnut-campagne"


def make_walnut_campagne():
    make_product("호두 깜빠뉴", make_category("하드빵", "hard"), price=4350, slug=SLUG)


class CartPriceTest(TestCase):
    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-001
    def test_c1_cart_price_matches_detail(self):
        make_walnut_campagne()  # Given
        seen = screen_prices(self.client, SLUG, quantity=2, tier="gold")  # When
        actual = [seen["cart_unit"], seen["detail"], seen["cart_total"], seen["order_total"]]
        expected = ["3,910원", "3,910원", "7,820원", "7,820원"]
        self.assertEqual(actual, expected, f"장바구니 단가 · 상세 · 장바구니 합계 · 주문: 기대 {expected} / 화면 {actual}")  # Then


class RateSettingTest(TestCase):
    # 기능: 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다 (G1) · F-PRICING-006 · T-PRICING-006-REG-001
    def test_g1_all_screens_follow_rate_setting(self):
        make_walnut_campagne()  # Given
        with override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 15}):
            report = follow_report(screen_prices(self.client, SLUG, quantity=2, tier="gold"))  # When
        behind = {name: value for name, (follows, value) in report.items() if not follows}
        self.assertEqual(behind, {}, f"15%를 따르지 않는 화면: {behind}")  # Then


class RateSourceTest(SimpleTestCase):
    # 기능: 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다 (G2) · F-PRICING-007 · T-PRICING-007-REG-001
    def test_g2_rate_is_read_in_one_place(self):
        found = source_report()  # Given · When: 화면 코드를 읽는다
        reads, literals = found["setting_reads"], found["literals"]
        self.assertEqual((len(reads), len(literals)), (1, 0), f"설정 참조 {reads} / 하드코딩 {literals}")  # Then
