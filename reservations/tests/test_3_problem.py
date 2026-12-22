"""문제 3 재현 테스트 — 고치기 전에는 실패가 정상이다(harness/CONTRACT-3.md 「재현 테스트」).

지금 = 2026-12-01(화) 14:00 서울 시각으로 고정한다. 본점 08:00~20:00, 월요일 휴무, 호두 깜빠뉴 하루 한도 12개.
"""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
DONE = "예약 완료"
MSG_CLOSED = "선택한 날(월요일)은 본점 휴무일입니다."


def over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


class PickupProblemTest(TestCase):
    longMessage = False  # 실패하면 「기대 · 화면」 문구만 보인다

    def setUp(self):
        self.enterContext(frozen_now(NOW))
        self.bread = make_category("빵", "bread")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)

    def _check(self, expected, slug, priors, quantity, date, time, store=None):
        """한도 12개 상품을 만들고 먼저 있던 예약을 넣은 뒤, 예약 결과 문구와 늘어난 예약 · 알림 수를 확인한다."""
        product = make_product(f"호두 깜빠뉴 {slug}", self.bread, slug=slug)
        DailyCapacity.objects.create(store=self.store, product=product, daily_limit=12)
        for prior_quantity, pickup in priors:
            Reservation.objects.create(store=self.store, product=product, quantity=prior_quantity,
                                       pickup_at=at(pickup), created_at=at(NOW))
        before = saved_counts()
        result = reserve(self.client, store or self.store, slug, quantity, date, time)
        shown = result["message"]
        seen = DONE if result["ok"] else shown
        added = {key: count - before[key] for key, count in saved_counts().items()}
        saved = 1 if expected == DONE else 0
        self.assertEqual([seen, added], [expected, {"reservations": saved, "notifications": saved}],
                         f"기대 「{expected}」 저장 {saved}건, 화면 「{shown}」 저장 {added['reservations']}건 ({date} {time} {quantity}개)")

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    def test_c1_closed_weekday_is_rejected_and_other_days_accepted(self):
        rows = [  # Given: (경우, 먼저 있던 예약, 날짜, 시각, 정답)
            ("월요일(휴무)", [], "2026-12-07", "11:00", MSG_CLOSED),
            ("일요일", [], "2026-12-06", "11:00", DONE),
            ("휴무 > 영업시간", [], "2026-12-07", "07:00", MSG_CLOSED),
            ("휴무 > 한도", [(12, "2026-12-07 11:00")], "2026-12-07", "11:00", MSG_CLOSED),
        ]
        for i, (case, priors, date, time, expected) in enumerate(rows):
            with self.subTest(case=case):
                self._check(expected, f"c1-{i}", priors, 2, date, time)  # When: 화면 요청 · Then: 화면 글자 · 저장된 수

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    def test_c2_daily_limit_sums_all_times_of_the_day(self):
        rows = [  # Given: (경우, 먼저 있던 예약 [(수량, 일시)], 이번 수량(12:00), 정답)
            ("10 + 3 > 12", [(10, "2026-12-02 11:00")], 3, over(2)),
            ("10 + 2 = 12", [(10, "2026-12-02 11:00")], 2, DONE),
            ("10 + 10 = 20", [(10, "2026-12-02 11:00")], 10, over(2)),
            ("아침 08:00 예약도 같은 날", [(10, "2026-12-02 08:00")], 3, over(2)),
            ("두 시각 5 + 5", [(5, "2026-12-02 08:00"), (5, "2026-12-02 19:30")], 3, over(2)),
        ]
        for i, (case, priors, quantity, expected) in enumerate(rows):
            with self.subTest(case=case):
                self._check(expected, f"c2-{i}", priors, quantity, "2026-12-02", "12:00")  # When: 화면 요청 · Then

    # 기능: 본점 외 매장도 설정한 휴무 요일에는 거절한다 (C3) · F-PICKUP-010 · T-PICKUP-010-REG-001
    def test_c3_other_stores_reject_their_closed_weekday(self):
        gangnam = make_pickup_store("강남점", opens=9, closes=21, closed_weekday=6)
        pangyo = make_pickup_store("판교점", opens=10, closes=20, closed_weekday=1)
        ilsan = make_pickup_store("일산점", opens=9, closes=19, closed_weekday=2)
        rows = [  # Given: (매장, 날짜, 정답)
            (gangnam, "2026-12-06", "선택한 날(일요일)은 강남점 휴무일입니다."),
            (pangyo, "2026-12-08", "선택한 날(화요일)은 판교점 휴무일입니다."),
            (ilsan, "2026-12-02", "선택한 날(수요일)은 일산점 휴무일입니다."),
            (gangnam, "2026-12-05", DONE),
        ]
        for i, (store, date, expected) in enumerate(rows):
            with self.subTest(store=store.name, date=date):
                self._check(expected, f"c3-{i}", [], 2, date, "11:00", store=store)  # When: 화면 요청 · Then
