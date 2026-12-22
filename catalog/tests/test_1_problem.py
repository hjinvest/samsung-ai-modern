"""문제 1 상품 목록 — 재현 테스트. 고치기 전에는 실패하는 것이 정상이다."""

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from catalog.tests.factories import make_category, make_products, make_store

QUERY_LIMIT = 8


class QueryCountTest(TestCase):
    def count_queries(self):
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get("/products/")
        self.assertEqual(response.status_code, 200)
        return len(captured.captured_queries)

    # 목록을 여는 쿼리 수가 상품 수와 무관하다
    def test_g1_query_count_does_not_grow_with_products(self):
        cake = make_category("케이크", "cake")
        stores = [make_store(), make_store(), make_store(is_open=False)]
        make_products(5, cake, stores)
        few = self.count_queries()
        make_products(20, cake, stores)
        many = self.count_queries()

        self.assertTrue(
            many == few and many <= QUERY_LIMIT,
            f"상품 5개 → 쿼리 {few}개, 상품 25개 → 쿼리 {many}개({many - few}개 증가, 한도 {QUERY_LIMIT}개)",
        )
