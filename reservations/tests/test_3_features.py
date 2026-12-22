"""문제 3 회귀 테스트 — 고치기 전후에 그대로여야 하는 픽업 예약 기능(harness/CONTRACT-3.md 「지킬 기능」).

지금 = 2026-12-01(화) 14:00 서울 시각으로 고정한다. 본점 08:00~20:00, 월요일 휴무, 호두 깜빠뉴 하루 한도 12개.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
DONE = "예약 완료"
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."


def over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


class PickupFeatureTest(TestCase):
    longMessage = False  # 실패하면 「기대 · 화면」 문구만 보인다

    def setUp(self):
        self.enterContext(frozen_now(NOW))
        self.bread = make_category("빵", "bread")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        self._product("walnut-campagne", limit=12)

    def _product(self, slug, limit=None, name=None):
        product = make_product(name or f"호두 깜빠뉴 {slug}", self.bread, slug=slug)
        if limit is not None:
            DailyCapacity.objects.create(store=self.store, product=product, daily_limit=limit)
        return product

    def _prior(self, product, quantity, pickup, store=None):
        """먼저 저장돼 있던 예약(한도를 넘긴 예약처럼 화면으로 만들 수 없는 것도 넣는다)."""
        Reservation.objects.create(store=store or self.store, product=product, quantity=quantity,
                                   pickup_at=at(pickup), created_at=at(NOW))

    def _check(self, expected, slug, quantity, date, time, store=None):
        """예약을 보내고 결과 문구와 늘어난 예약 · 알림 수를 확인한다."""
        before = saved_counts()
        result = reserve(self.client, store or self.store, slug, quantity, date, time)
        shown = result["message"]
        seen = DONE if result["ok"] else shown
        added = {key: count - before[key] for key, count in saved_counts().items()}
        saved = 1 if expected == DONE else 0
        self.assertEqual([seen, added], [expected, {"reservations": saved, "notifications": saved}],
                         f"기대 「{expected}」 저장 {saved}건, 화면 「{shown}」 저장 {added['reservations']}건 ({date} {time} {quantity}개)")

    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    def test_ok_valid_reservation_is_saved_with_notification(self):
        for date, time, quantity in [("2026-12-02", "11:00", 2)]:  # Given: 수요일 11:00, 2개
            with self.subTest(date=date, time=time):
                before = saved_counts()
                result = reserve(self.client, self.store, "walnut-campagne", quantity, date, time)  # When: 화면 요청
                self.assertRegex(result["message"], r"^예약 완료: 확인 번호 P\d{5}$")  # Then: 화면 글자 · 저장된 수
                self.assertEqual(saved_counts(), {"reservations": before["reservations"] + 1,
                                                  "notifications": before["notifications"] + 1})

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    def test_rp2_opening_hours_boundaries(self):
        rows = [("19:30", DONE), ("19:31", MSG_HOURS), ("08:00", DONE), ("07:59", MSG_HOURS)]  # Given: 정답 데이터셋
        for i, (time, expected) in enumerate(rows):
            with self.subTest(time=time):
                self._product(f"rp2-{i}", limit=12)
                self._check(expected, f"rp2-{i}", 2, "2026-12-02", time)  # When: 화면 요청 · Then: 화면 글자 · 저장된 수

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    def test_rp3_two_hours_lead_time_boundary(self):
        for i, (time, expected) in enumerate([("16:00", DONE), ("15:59", MSG_LEAD)]):  # Given: 정답 데이터셋(지금 14:00)
            with self.subTest(time=time):
                self._product(f"rp3-{i}", limit=12)
                self._check(expected, f"rp3-{i}", 2, "2026-12-01", time)  # When: 화면 요청 · Then: 화면 글자 · 저장된 수

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    def test_rp4_date_range_boundaries(self):
        rows = [  # Given: 오늘(12-01)과 7일째(12-08), 한 칸 밖(11-30 · 12-09)
            ("2026-12-01", "18:00", DONE), ("2026-12-08", "11:00", DONE),
            ("2026-12-09", "11:00", MSG_DAYS), ("2026-11-30", "11:00", MSG_DAYS),
        ]
        for i, (date, time, expected) in enumerate(rows):
            with self.subTest(date=date):
                self._product(f"rp4-{i}", limit=12)
                self._check(expected, f"rp4-{i}", 2, date, time)  # When: 화면 요청 · Then: 화면 글자 · 저장된 수

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    def test_rp5_quantity_boundaries(self):
        for i, (quantity, expected) in enumerate([(1, DONE), (10, DONE), (0, MSG_QUANTITY), (11, MSG_QUANTITY)]):  # Given
            with self.subTest(quantity=quantity):
                self._product(f"rp5-{i}", limit=12)
                self._check(expected, f"rp5-{i}", quantity, "2026-12-02", "11:00")  # When: 화면 요청 · Then: 화면 글자 · 저장된 수

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    def test_rp6_daily_limit_for_same_pickup_time(self):
        same = "2026-12-02 12:00"
        other_store = make_pickup_store("서초점")
        rows = [  # Given: (경우, 한도(None = 기본 20), 먼저 있던 예약 [(수량, 일시)], 이번 수량, 정답)
            ("딱 채움", 12, [(10, same)], 2, DONE),
            ("한 칸 넘음", 12, [(10, same)], 3, over(2)),
            ("이미 가득", 12, [(12, same)], 1, over(0)),
            ("이미 초과", 12, [(13, same)], 1, over(0)),
            ("기본 한도 딱 채움", None, [(10, same), (8, same)], 2, DONE),
            ("기본 한도 넘음", None, [(10, same), (8, same)], 3, over(2)),
            ("다음 날 예약", 12, [(10, "2026-12-03 12:00")], 10, DONE),
            ("다음 날 아침 예약", 12, [(10, "2026-12-03 08:00")], 10, DONE),
        ]
        for i, (case, limit, priors, quantity, expected) in enumerate(rows):
            with self.subTest(case=case):
                product = self._product(f"rp6-{i}", limit=limit)
                for prior_quantity, pickup in priors:
                    self._prior(product, prior_quantity, pickup)
                self._check(expected, product.slug, quantity, "2026-12-02", "12:00")  # When: 화면 요청 · Then
        for i, (case, prior_store) in enumerate([("다른 상품 예약", self.store), ("다른 매장 예약", other_store)]):
            with self.subTest(case=case):
                product = self._product(f"rp6-mine-{i}", limit=12)  # Given: 10개는 다른 상품 · 다른 매장의 것
                prior_product = self._product(f"rp6-other-{i}") if prior_store == self.store else product
                self._prior(prior_product, 10, same, store=prior_store)
                self._check(DONE, product.slug, 10, "2026-12-02", "12:00")  # When: 화면 요청 · Then

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    def test_prio_only_highest_priority_message(self):
        rows = [  # Given: (어긴 규칙, 먼저 있던 12개의 일시, 수량, 날짜, 시각, 정답)
            ("수량 > 날짜 > 영업시간", None, 11, "2026-12-09", "07:00", MSG_QUANTITY),
            ("수량 > 휴무(월)", None, 11, "2026-12-07", "11:00", MSG_QUANTITY),
            ("수량 > 한도", "2026-12-02 11:00", 11, "2026-12-02", "11:00", MSG_QUANTITY),
            ("날짜 > 영업시간", None, 2, "2026-12-09", "07:00", MSG_DAYS),
            ("날짜 > 휴무(월)", None, 2, "2026-12-14", "11:00", MSG_DAYS),
            ("영업시간 > 2시간", None, 2, "2026-12-01", "07:00", MSG_HOURS),
            ("영업시간 > 한도", "2026-12-02 19:31", 2, "2026-12-02", "19:31", MSG_HOURS),
            ("2시간 > 한도", "2026-12-01 15:00", 2, "2026-12-01", "15:00", MSG_LEAD),
        ]
        for i, (case, full_at, quantity, date, time, expected) in enumerate(rows):
            with self.subTest(case=case):
                product = self._product(f"prio-{i}", limit=12)
                if full_at:
                    self._prior(product, 12, full_at)
                self._check(expected, product.slug, quantity, date, time)  # When: 화면 요청 · Then: 화면 글자 · 저장된 수

    # 기능: 「예약 현황」 표는 날짜 · 매장 · 상품별 합계와 「한도 초과」를 보여 준다 (N2) · F-PICKUP-011 · T-PICKUP-011-FUNC-001
    def test_n2_status_table_shows_daily_total_and_over_limit(self):
        rows = [  # Given: (경우, 먼저 있던 예약 [(수량, 일시)], 화면에서 할 예약 수량, 정답 합계 · 한도 · 상태)
            ("한도와 같음", [(10, "2026-12-02 08:00"), (2, "2026-12-02 11:00")], None, ["12개", "12개", "정상"]),
            ("한도 초과", [(10, "2026-12-02 08:00"), (3, "2026-12-02 11:00")], None, ["13개", "12개", "한도 초과"]),
            ("예약 직후", [], 2, ["2개", "12개", "정상"]),
        ]
        for i, (case, priors, quantity, expected) in enumerate(rows):
            with self.subTest(case=case):
                product = self._product(f"n2-{i}", limit=12)
                for prior_quantity, pickup in priors:
                    self._prior(product, prior_quantity, pickup)
                if quantity:
                    reserve(self.client, self.store, product.slug, quantity, "2026-12-02", "11:00")
                html = self.client.get("/reservations/new/").content.decode("utf-8")  # When: 화면 요청
                table = [  # Then: 「예약 현황」 표의 글자
                    [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)]
                    for tr in re.findall(r"<tr>(.*?)</tr>", html, flags=re.S)
                ]
                mine = [cells[:2] + cells[3:] for cells in table if len(cells) == 6 and cells[2] == product.name]
                self.assertEqual(mine, [["12-02(수)", "본점 (08:00~20:00, 월요일 휴무)", *expected]],
                                 f"기대 {expected}, 화면 {mine}")
