"""문제 2 골드 회원가 — 회귀 테스트(지킬 기능). 고치기 전후에 모두 통과해야 한다.

값은 업무 규칙(docs/rules-2.md)으로 계산한 값이다. 골드 장바구니 단가가 상세 회원가와 같은지는
지금 틀리는 문제라 재현 테스트(C1)가 맡는다.
"""

import re

from django.test import TestCase

from catalog.models import Order, OrderLine
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pricing_flow import _rows, _text, screen_prices, set_tier

BANNER = "골드 회원 10% 할인"


class PriceTestCase(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake")

    def product(self, slug, price):
        return make_product(slug, self.cake, price=price, slug=slug)

    def assert_screen(self, actual, expected, label):
        self.assertEqual(actual, expected, f"{label}: 기대 {expected} / 화면 {actual}")

    def add_to_cart(self, tier, items):
        """등급을 고르고 빈 장바구니에 [(slug, 수량)]을 담는다."""
        set_tier(self.client, tier)
        self.client.post("/cart/clear/")
        for slug, quantity in items:
            self.client.post(f"/cart/add/{slug}/", {"quantity": quantity})

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, f"{url}: 화면이 열리지 않는다({response.status_code})")
        return response.content.decode("utf-8")

    def order(self):
        """주문하고 (완료 화면 주소, 완료 화면)을 돌려준다."""
        response = self.client.post("/order/", follow=True)
        return response.redirect_chain[-1][0], response.content.decode("utf-8")

    def amounts(self, html, attr="data-line"):
        """장바구니 · 주문 표의 {slug: (단가, 금액)}."""
        return {row["slug"]: (row["unit_price"], row["line_total"]) for row in _rows(html, attr)}


class BasicPriceTest(PriceTestCase):
    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    def test_p1_basic_sees_list_price(self):
        for slug, price, quantity, unit, line in [  # Given: 정답 데이터셋(일반 등급)
            ("a", 4350, 2, "4,350원", "8,700원"),
            ("b", 2995, 3, "2,995원", "8,985원"),
        ]:
            with self.subTest(price=price):
                self.product(slug, price)
                seen = screen_prices(self.client, slug, quantity=quantity, tier="basic")  # When
                expected = {"list": unit, "detail": unit, "cart_unit": unit, "cart_line": line,
                            "cart_total": line, "order_unit": unit, "order_total": line, "banner": ""}
                self.assert_screen(seen, expected, "일반 등급")  # Then

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-002
    def test_p1_same_product_as_gold_is_discounted(self):
        self.product("a", 4350)  # Given
        screen_prices(self.client, "a", tier="basic")
        seen = screen_prices(self.client, "a", tier="gold")  # When: 같은 상품을 골드로
        actual = [seen["list"], seen["detail"], seen["order_unit"]]
        self.assert_screen(actual, ["3,910원"] * 3, "목록 · 상세 · 주문")  # Then


class GoldPriceTest(PriceTestCase):
    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    def test_p2_gold_price_is_floored(self):
        for slug, price, expected in [("a", 4350, "3,910원"), ("b", 5000, "4,500원")]:  # Given: 정답 데이터셋
            with self.subTest(price=price):
                self.product(slug, price)
                seen = screen_prices(self.client, slug, tier="gold")  # When
                actual = [seen["list"], seen["detail"], seen["order_unit"]]
                self.assert_screen(actual, [expected] * 3, "목록 · 상세 · 주문")  # Then


class LineAmountTest(PriceTestCase):
    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    def test_p3_order_lines_and_total(self):
        for key, items, lines, total in [  # Given: 정답 데이터셋 (정가, 수량)
            ("a", [(4350, 2)], ["7,820원"], "7,820원"),
            ("b", [(4350, 2), (5000, 1)], ["7,820원", "4,500원"], "12,320원"),
        ]:
            with self.subTest(total=total):
                slugs = [self.product(f"{key}-{price}", price).slug for price, _ in items]
                self.add_to_cart("gold", [(slug, quantity) for slug, (_, quantity) in zip(slugs, items)])
                _, html = self.order()  # When
                amounts = self.amounts(html)
                actual = [amounts[slug][1] for slug in slugs] + [_text(html, "order-total")]
                self.assert_screen(actual, lines + [total], "주문의 줄 금액 · 주문 금액")  # Then

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-002
    def test_p3_cart_lines_and_total(self):
        self.product("a", 5000)  # Given: 버릴 끝자리가 없는 정가
        self.product("b", 3000)
        self.add_to_cart("gold", [("a", 2), ("b", 1)])
        html = self.page("/cart/")  # When
        actual = (self.amounts(html), _text(html, "cart-total"))
        expected = ({"a": ("4,500원", "9,000원"), "b": ("2,700원", "2,700원")}, "11,700원")
        self.assert_screen(actual, expected, "장바구니")  # Then


class BannerTest(PriceTestCase):
    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    def test_p4_banner_shows_applied_rate(self):
        self.product("a", 4350)  # Given: 설정 10%, 골드
        self.add_to_cart("gold", [("a", 1)])
        urls = ["/", "/products/", "/products/a/", "/cart/", "/reservations/new/"]
        seen = {url: _text(self.page(url), "member-banner") for url in urls}  # When
        seen["주문 완료"] = _text(self.order()[1], "member-banner")
        self.assert_screen(seen, dict.fromkeys(seen, BANNER), "머리글 배너")  # Then


class DetailInfoTest(PriceTestCase):
    def main_text(self, slug):
        main = re.search(r"<main>(.*?)</main>", self.page(f"/products/{slug}/"), flags=re.S).group(1)
        return " ".join(re.sub(r"<[^>]+>", " ", main).split())

    # 기능: 상품 상세에 재료 · 매장 재고 · 리뷰가 보인다 (P5) · F-CATALOG-013 · T-CATALOG-013-FUNC-001
    def test_p5_detail_shows_ingredients_stock_reviews(self):
        opened, closed = make_store("본점"), make_store("수원점", is_open=False)  # Given
        make_product("호두", self.cake, slug="a", ingredients=["호두", "버터", "밀가루"],
                     stocks=[(opened, 3), (closed, 10)], reviews=[4, 5, (1, True)])
        text = self.main_text("a")  # When
        for shown in ["재료: 밀가루, 버터, 호두", "본점: 3개", "리뷰 4.5 (2)", "★4", "★5"]:  # Then
            self.assertIn(shown, text, f"상세에 「{shown}」이 없다: {text}")
        for hidden in ["수원점", "★1"]:
            self.assertNotIn(hidden, text, f"상세에 「{hidden}」이 보인다: {text}")

    # 기능: 상품 상세에 재료 · 매장 재고 · 리뷰가 보인다 (P5) · F-CATALOG-013 · T-CATALOG-013-FUNC-002
    def test_p5_detail_without_ingredients_stock_reviews(self):
        self.product("a", 4000)  # Given
        text = self.main_text("a")  # When
        for shown in ["등록된 재료 없음", "품절", "리뷰 없음"]:  # Then
            self.assertIn(shown, text, f"상세에 「{shown}」이 없다: {text}")


class ScreenOpenTest(PriceTestCase):
    # 기능: 모든 화면이 열리고 머리글에서 회원 등급을 고른다 (P6) · F-COMMON-001 · T-COMMON-001-FUNC-001
    def test_p6_every_screen_opens_with_chosen_tier(self):
        self.product("a", 4350)  # Given
        for tier in ["gold", "basic"]:
            with self.subTest(tier=tier):
                self.add_to_cart(tier, [("a", 1)])
                complete_url, _ = self.order()
                for url in ["/", "/products/", "/products/a/", "/cart/", complete_url, "/reservations/new/"]:
                    response = self.client.post("/member/tier/", {"tier": tier, "next": url})  # When
                    self.assert_screen(response.get("Location"), url, "등급을 고른 뒤 돌아갈 화면")  # Then
                    self.assertRegex(self.page(url), rf'<option value="{tier}"\s+selected', f"{url}: {tier} 선택 안 됨")


class SavedOrderTest(PriceTestCase):
    # 기능: 주문하면 주문이 저장되고 주문 완료 화면에 저장된 금액이 보인다 (P7) · F-PRICING-009 · T-PRICING-009-FUNC-001
    def test_p7_order_is_saved_and_shown(self):
        for tier, unit, total in [("basic", "4,350원", "8,700원"), ("gold", "3,910원", "7,820원")]:  # Given
            with self.subTest(tier=tier):
                product = self.product(tier, 4350)
                self.add_to_cart(tier, [(tier, 2)])
                before = (Order.objects.count(), OrderLine.objects.count())
                url, _ = self.order()  # When: 주문한 뒤 정가를 바꾸고 완료 화면을 다시 연다
                product.price = 9000
                product.save()
                html = self.page(url)
                saved = (Order.objects.count() - before[0], OrderLine.objects.count() - before[1])
                self.assert_screen(saved, (1, 1), "저장된 주문 · 줄 수")  # Then
                actual = (self.amounts(html)[tier], _text(html, "order-total"))
                self.assert_screen(actual, ((unit, total), total), "주문 완료 화면")
