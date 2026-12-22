# 문제 2 원인 분석 — 골드 회원 금액이 화면마다 다르다

## 요청이 지나가는 길

공통: `bakery/urls.py:4` → `catalog/urls.py`. 회원 등급은 세션 `member_tier`(서명 쿠키, `bakery/settings.py:31`)에 있고 `catalog/shop_views.py:31-37`이 쓴다. 머리글은 `templates/base.html:57` → `templates/partials/header_extra.html`.

| 화면 | 주소 → 뷰 → 템플릿 | 금액을 정하는 곳 | 설정을 읽나 |
|---|---|---|---|
| 목록 | `catalog/urls.py:9` → `views.product_list`(`views.py:56-75`) → `product_list.html:22` | `templatetags/member.py:16-18` (버림) | 읽음 |
| 상세 | `catalog/urls.py:10` → `shop_views.product_detail` → `product_detail.html:9` | `shop_views.py:17-19` (버림) | 읽음 |
| 장바구니 | `catalog/urls.py:12` → `shop_views.cart_view` → `cart.html:13,15,20` | `shop_views.py:68-74` (0.9, 반올림) | 안 읽음 |
| 주문 | `catalog/urls.py:15` → `shop_views.order_create` → `Order`/`OrderLine` 저장 → `order_complete`(`shop_views.py:104`) → `order_complete.html:12,14,19` | `shop_views.py:91-97` (0.9, 버림) | 안 읽음 |
| 배너 | 모든 화면 → `header_extra.html:11` | 문구 「10%」 직접 적음 | 안 읽음 |

## 원인과 잰 값 대조

조건: 골드, 호두 깜빠뉴(4,350원) 2개.

| 값 | 코드에서 계산 | 잰 값 | 맞나 |
|---|---|---|---|
| 상세 · 목록 회원가 | 4,350×(100−10)//100=3,915 → 3,915−5=3,910 | 3,910원 | 맞음 |
| 장바구니 단가 | `Decimal(4350*0.9)`=3915 → `quantize("1E1", ROUND_HALF_UP)`=3,920 | 3,920원 | 맞음 |
| 장바구니 합계 | 3,920×2=7,840 | 7,840원 | 맞음 |
| 주문 금액 | int(3915.0)//10*10=3,910, ×2=7,820 | 7,820원 | 맞음 |
| 15%로 덮어쓴 목록/상세 | 4,350×85//100=3,697 → 3,690 | 3,690원 | 맞음 |
| 15%로 덮어쓴 장바구니/주문/배너 | 코드 고정값 | 3,920원 / 3,910원 / 10% | 맞음 |

- 원인은 둘이 겹친 것이다. (1) 같은 회원가를 네 곳에서 따로 계산한다. (2) 그중 장바구니만 끝자리를 반올림한다(P2는 버림).
- 장바구니가 규칙과 달라지는 것은 `정가×0.9`의 일의 자리가 5 이상일 때다. seed의 일반 상품 정가는 50원 단위(`catalog/seeding.py:92`)라서, 끝 두 자리가 50인 정가는 장바구니에서 10원 더 나온다(계산).
- 주문의 계산식은 10%에서는 규칙값과 같다. 설정을 따르지 않는 것이 문제다.

### 15%로 바꿀 때 고칠 곳 (지금 코드): 4곳

1. `bakery/settings.py:69` — 설정값(운영팀이 바꾼다, 제약 3)
2. `catalog/shop_views.py:70` — 장바구니 `0.9`
3. `catalog/shop_views.py:92` — 주문 `0.9`
4. `templates/partials/header_extra.html:11` — 배너 「10%」

코드로 고칠 곳은 3곳이다(주석 `shop_views.py:69`, `:92`의 「10%」도 함께 낡는다). 완료 조건은 1번 한 곳이다.

## 방법 비교

| | A. `member.py`에 모으기 (추천) | B. 새 `catalog/pricing.py`에 모으기 |
|---|---|---|
| 바꾸는 파일 | `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html` (3) | `catalog/pricing.py`(새) · `member.py` · `shop_views.py` · `header_extra.html` (4). 배너 값을 컨텍스트로 넘기면 `context_processors.py`까지 5 |
| 내용 | 설정을 읽는 할인율 함수 하나와 배너용 필터를 두고 `member_price`가 그것을 쓴다. 상세 · 장바구니 · 주문은 `member_price`를 부른다 | 계산을 업무 모듈에 두고 필터 · 뷰가 부른다 |
| 결과(계산) | 4,350: 10%에서 다섯 화면 3,910원, 합계 · 주문 7,820원. 15%에서 3,690원, 「15% 할인」. 설정 참조 1, 하드코딩 0 | 같음 |
| 함께 영향받는 화면 | 목록, 상세, 장바구니, 주문, 머리글을 쓰는 모든 화면 | 같음(5파일 안이면 모든 화면의 컨텍스트도) |
| 단점 | 업무 계산이 템플릿 태그 모듈에 있고 뷰가 그것을 가져다 쓴다 | 파일이 늘고 새 파일을 매핑 · 수정 파일에 더해야 한다 |

### 고칠 때 빠지기 쉬운 실수

- 일반 등급에 `member_price`를 그대로 부르면 할인율 0이어도 10원 미만이 버려진다. 일반 등급은 정가를 그대로 써야 한다(P1).
- `header_extra.html`은 include되는 템플릿이므로 그 파일 안에 `{% load member %}`가 있어야 한다. 빠지면 모든 화면이 열리지 않는다.
- 설정 참조가 1곳이어야 하므로(G2) 배너나 컨텍스트에서 설정을 다시 읽지 않는다.
- 할인율을 모듈이 로드될 때 저장해 두면 `override_settings`가 먹지 않는다(G1). 호출할 때 읽는다.
- 새 주석 · docstring에 `0.9`, `10%`를 적지 않는다(HTML과 파이썬 docstring은 검사에 걸린다).
- 이미 저장된 주문의 단가는 그대로 남는다(`OrderLine.unit_price`). 고치지 않는다.

## 영향 범위

`harness/CONTRACT-2.md` 「영향 범위」 표와 같다(A 기준).

- 수정 파일: `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html`
- 건드리지 않을 파일: `bakery/settings.py` · `catalog/views.py` · `catalog/models.py` · `catalog/context_processors.py` · `bakery_format.py` · `templates/base.html` · `templates/catalog/*` · `reservations/` · `templates/reservations/` · 테스트 · `harness/` · `docs/` · seed · `bakery/diagnostics.py`
- 함께 영향받는 화면: 목록의 회원가 칸, 상품 상세 전체(문제 1의 상세 별점 R12, 상품명 링크 R6 포함), 장바구니, 주문 완료, 홈 · 픽업 예약을 포함한 모든 화면의 머리글
- 지킬 기능 후보: P1~P4, 아래 새 기능
- B를 고르면: 수정 파일에 `catalog/pricing.py`가 늘고, 영향받는 화면은 같다.

## 체크리스트에 없는 기능

- `notes/keep-2.md`에는 P1(예시 줄)만 있다. P2 · P3 · P4는 아직 없다.
- 새 기능: 상품 상세의 재료 · 매장 재고 · 리뷰 표시
- 새 기능: 모든 화면이 열리고 머리글에서 회원 등급을 고른다
- 새 기능: 주문하면 주문이 저장되고 주문 완료 화면에 저장된 금액이 보인다(금액 자체는 P3)
- 이미 문제 1 매핑에 있는 기능도 영향을 받는다: F-PRICING-008(목록 회원가 칸), F-CATALOG-011(상세 별점), F-CATALOG-006(상세로 가는 링크)
