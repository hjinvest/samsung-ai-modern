"""문제 1 상품 목록 — 회귀 테스트(지킬 기능). 고치기 전후에 모두 통과해야 한다.

값은 업무 규칙(docs/rules-1.md, 회원가는 docs/rules-2.md)으로 계산한 값이다.
"""

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows

EMPTY_MESSAGE = "판매 중인 상품이 없습니다."


class ListTestCase(TestCase):
    def rows(self, url="/products/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return read_rows(response.content)

    def assert_screen(self, actual, expected, label):
        self.assertEqual(actual, expected, f"{label}: 기대 {expected} / 화면 {actual}")

    def assert_column(self, column, expected):
        """{상품명: 기대 글자}를 목록의 한 칸과 맞춰 본다."""
        rows = by_name(self.rows())
        self.assert_screen({name: rows[name][column] for name in expected}, expected, column)


class ProductSelectionTest(ListTestCase):
    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products_are_listed(self):
        cake = make_category("케이크", "cake")
        for name in ["가 케이크", "나 케이크", "라 케이크", "마 케이크", "바 케이크"]:
            make_product(name, cake)
        make_product("다 케이크", cake, is_active=False)

        self.assert_screen(names(self.rows()), ["가 케이크", "나 케이크", "라 케이크", "마 케이크", "바 케이크"], "상품 5줄")

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다
    def test_r2_sorted_by_category_order_then_name(self):
        bread = make_category("식빵", "bread", display_order=2)
        cake = make_category("케이크", "cake", display_order=1)
        make_product("우유 식빵", bread)
        make_product("호두 롤", cake)
        make_product("곡물 식빵", bread)
        make_product("녹차 롤", cake)

        self.assert_screen(names(self.rows()), ["녹차 롤", "호두 롤", "곡물 식빵", "우유 식빵"], "나열 순서")


class IngredientTest(ListTestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake")

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_three_ingredients_are_all_shown_in_name_order(self):
        make_product("셋", self.cake, ingredients=["호두", "버터", "밀가루"])

        self.assert_column("ingredients", {"셋": "밀가루, 버터, 호두"})

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_more_than_three_ingredients_are_shortened(self):
        make_product("넷", self.cake, ingredients=["호두", "버터", "밀가루", "달걀"])
        make_product("다섯", self.cake, ingredients=["호두", "버터", "밀가루", "설탕", "달걀"])

        self.assert_column("ingredients", {"넷": "달걀, 밀가루, 버터 외 1개", "다섯": "달걀, 밀가루, 버터 외 2개"})


class StockTest(ListTestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake")
        self.main = make_store("본점")
        self.gangnam = make_store("강남점")
        self.closed = make_store("수원점", is_open=False)

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_zero_is_soldout_and_one_is_shown(self):
        make_product("영업 0개", self.cake, stocks=[(self.main, 0)])
        make_product("영업 1개", self.cake, stocks=[(self.main, 1)])

        self.assert_column("stock", {"영업 0개": "품절", "영업 1개": "1개"})

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_only_open_store_stock_is_summed(self):
        # 리뷰를 함께 둔다: 재고와 리뷰를 한 번에 JOIN해 더하면 합계가 부풀려진다
        make_product(
            "영업과 휴업", self.cake,
            stocks=[(self.main, 3), (self.gangnam, 4), (self.closed, 10)], reviews=[4, 4, 5],
        )
        make_product("휴업에만", self.cake, stocks=[(self.closed, 5)])
        # 두 매장의 수량이 같아도 둘 다 더한다
        make_product("같은 수량", self.cake, stocks=[(self.main, 2), (self.gangnam, 2)])

        self.assert_column("stock", {"영업과 휴업": "7개", "휴업에만": "품절", "같은 수량": "4개"})


class RatingTest(ListTestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake")
        # 재고 두 줄을 둔다: 재고와 리뷰를 한 번에 JOIN하면 리뷰 수가 부풀려진다
        self.stocks = [(make_store("본점"), 3), (make_store("강남점"), 4)]

    def make(self, name, reviews):
        return make_product(name, self.cake, stocks=self.stocks, reviews=reviews)

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_average_excludes_hidden_and_rounds_half_up(self):
        self.make("평균 4.25", [4, 4, 5, 4, (1, True)])
        self.make("평균 4.24", [4] * 19 + [5] * 6)

        self.assert_column("rating", {"평균 4.25": "4.3 (4)", "평균 4.24": "4.2 (25)"})

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_no_visible_review_and_single_review(self):
        self.make("리뷰 0개", [])
        self.make("리뷰 1개", [5])
        self.make("숨김만", [(1, True)])

        self.assert_column("rating", {"리뷰 0개": "리뷰 없음", "리뷰 1개": "5.0 (1)", "숨김만": "리뷰 없음"})

    # 상품 상세의 별점도 목록과 같게 보인다
    def test_r12_detail_rating_matches_list(self):
        rated = self.make("평균 4.25", [4, 4, 5, 4, (1, True)])
        unrated = self.make("리뷰 0개", [])
        rows = by_name(self.rows())

        for product, expected in [(rated, "4.3 (4)"), (unrated, "리뷰 없음")]:
            self.assert_screen(rows[product.name]["rating"], expected, f"{product.name} 목록")
            detail = self.client.get(f"/products/{product.slug}/")
            self.assertContains(
                detail, f'<h2>리뷰 <span class="muted">{expected}</span></h2>', html=True,
                msg_prefix=f"{product.name} 상세: 기대 {expected}",
            )


class LinkTest(ListTestCase):
    # 상품명을 누르면 그 상품의 상세 화면으로 간다
    def test_r6_name_links_to_its_detail_page(self):
        cake = make_category("케이크", "cake")
        make_product("호두 롤", cake, slug="cake-001")
        make_product("녹차 롤", cake, slug="cake-002")
        rows = by_name(self.rows())

        for name, slug in [("호두 롤", "cake-001"), ("녹차 롤", "cake-002")]:
            self.assert_screen(rows[name].get("href"), f"/products/{slug}/", f"{name} 링크")
            detail = self.client.get(rows[name]["href"])
            self.assertContains(detail, f'<h1 id="product-name">{name}</h1>', html=True)


class FreshValueTest(ListTestCase):
    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_changes_are_visible_on_next_request(self):
        cake = make_category("케이크", "cake")
        main, gangnam = make_store("본점"), make_store("강남점")
        product = make_product("호두 롤", cake, stocks=[(main, 3), (gangnam, 4)], reviews=[4])

        def shown():
            row = self.rows()[0]
            return row["stock"], row["rating"]

        self.assert_screen(shown(), ("7개", "4.0 (1)"), "바꾸기 전")
        Stock.objects.filter(store=main, product=product).update(quantity=8)
        review = Review.objects.create(product=product, rating=5)
        self.assert_screen(shown(), ("12개", "4.5 (2)"), "재고 변경 · 리뷰 추가 뒤")
        review.is_hidden = True
        review.save()
        self.assert_screen(shown(), ("12개", "4.0 (1)"), "리뷰 숨김 뒤")


class MemberPriceTest(ListTestCase):
    # 골드 회원이면 정가와 회원가가 함께 보이고, 일반 회원에게는 회원가 칸이 없다
    def test_r8_member_price_column_for_gold_only(self):
        cake = make_category("케이크", "cake")
        make_product("가", cake, price=4350)
        make_product("나", cake, price=5000)
        make_product("다", cake, price=2990)

        self.assert_column("price", {"가": "4,350원", "나": "5,000원", "다": "2,990원"})
        self.assert_screen([row for row in self.rows() if "member_price" in row], [], "일반 회원의 회원가 칸")

        self.client.post("/member/tier/", {"tier": "gold"})

        self.assert_column("price", {"가": "4,350원", "나": "5,000원", "다": "2,990원"})
        self.assert_column("member_price", {"가": "3,910원", "나": "4,500원", "다": "2,690원"})


class FilterAndSummaryTest(ListTestCase):
    def setUp(self):
        cake = make_category("케이크", "cake", display_order=1)
        bread = make_category("식빵", "bread", display_order=2)
        make_product("호두 롤", cake)
        make_product("녹차 롤", cake)
        make_product("단종 롤", cake, is_active=False)
        make_product("우유 식빵", bread)

    def assert_count(self, url, count):
        self.assertContains(
            self.client.get(url), f'<span class="muted" id="row-count">{count}개</span>', html=True,
            msg_prefix=f"{url} 상품 수: 기대 {count}개",
        )

    # 종류를 고르면 그 종류의 판매 중인 상품만 보이고 버튼이 강조되며, 없는 종류는 404다
    def test_r9_category_filter(self):
        url = "/products/?category=cake"
        self.assert_screen(names(self.rows(url)), ["녹차 롤", "호두 롤"], "케이크 목록")

        response = self.client.get(url)
        self.assertContains(response, '<a href="/products/?category=cake" class="on">케이크 (2)</a>', html=True)
        self.assertContains(response, '<a href="/products/?category=bread" class="">식빵 (1)</a>', html=True)
        self.assertContains(response, '<a href="/products/" class="">전체</a>', html=True)

        status = self.client.get("/products/?category=none").status_code
        self.assert_screen(status, 404, "없는 종류의 응답 코드")

    # 제목 옆 상품 수는 보이는 줄 수와 같고, 종류 칸에는 그 상품의 종류 이름이 보인다
    def test_r10_row_count_and_category_name(self):
        self.assert_count("/products/", 3)
        self.assert_count("/products/?category=cake", 2)
        self.assert_column("category", {"호두 롤": "케이크", "녹차 롤": "케이크", "우유 식빵": "식빵"})


class EmptyListTest(ListTestCase):
    # 상품이 없으면 「판매 중인 상품이 없습니다.」가 보인다
    def test_r11_empty_list_message(self):
        cake = make_category("케이크", "cake")
        make_product("단종 롤", cake, is_active=False)

        for url in ["/products/", "/products/?category=cake"]:
            self.assert_screen(self.rows(url), [], f"{url} 줄")
            response = self.client.get(url)
            self.assertContains(response, EMPTY_MESSAGE)
            self.assertContains(response, '<span class="muted" id="row-count">0개</span>', html=True)
