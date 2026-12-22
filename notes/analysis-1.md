# 문제 1 상품 목록 — 원인 분석

코드는 고치지 않았다. 아래 쿼리 수는 코드를 읽고 계산한 값이며, 측정값은 `harness/CONTRACT-1.md` 「재현」 표의 것이다.

## 1. 요청이 지나가는 길

| 순서 | 위치 | 하는 일 |
|---|---|---|
| 주소 | `bakery/urls.py:4` → `catalog/urls.py:9` | `/products/` → `views.product_list` |
| 뷰 | `catalog/views.py:27-40` | 판매 중 상품을 고르고(29), 종류를 거르고(31-34), `category_nav()`(37)와 함께 템플릿에 넘긴다 |
| 템플릿 | `templates/catalog/product_list.html:17-31` | 상품마다 한 줄을 그리며 모델의 속성을 읽는다 |
| 모델 | `catalog/models.py:51-72` | 속성 세 개가 읽힐 때마다 DB에 다시 묻는다 |

## 2. 원인

뷰는 상품 목록만 가져오고(`views.py:29`), 행에 필요한 종류 · 재료 · 재고 · 리뷰는 템플릿이 행을 그릴 때 상품마다 따로 조회된다(N+1 쿼리).

### 상품 1개당 5번

| 조회 | 부르는 곳 | 쿼리가 나가는 곳 | 횟수 |
|---|---|---|---|
| 종류 이름 | `product_list.html:20` `product.category.name` | 외래 키를 처음 읽을 때 (`models.py:43`) | 1 |
| 주요 재료 | `product_list.html:23` `product.ingredient_names` | `models.py:54` | 1 |
| 재고 합 | `product_list.html:24` `product.stock_total` | `models.py:62` | 1 |
| 평균 별점 | `product_list.html:27` `product.rating_summary` — 한 줄에서 **두 번** 읽는다(`class` 조건과 칸 내용) | `models.py:68` | 2 |

### 고정분

| 조회 | 위치 | 횟수 |
|---|---|---|
| 상품 목록 (`products\|length`에서 실행하고 `for`는 그 결과를 다시 쓴다) | `product_list.html:5`, `:17` | 1 |
| 종류 필터와 상품 수 | `views.py:37` (`views.py:9-13`) | 1 |
| 고른 종류 찾기 (`?category=`일 때만) | `views.py:33` | 1 |

회원 등급은 서명 쿠키 세션에서 읽어 쿼리가 없다(`context_processors.py:7`, `settings.py:31`).

### 측정값과 대조

| 화면 | 상품 수 | 계산 | 측정 | 같나 |
|---|---|---|---|---|
| 케이크 | 20 | 5×20 + 3 = 103 | 103 | 같다 |
| 식빵·하드빵 | 120 | 5×120 + 3 = 603 | 603 | 같다 |
| 전체 | 600 | 5×600 + 2 = 3,002 | 3,002 | 같다 |

패턴별 횟수(전체 화면: 종류 600 · 재료 600 · 재고 600 · 리뷰 1,200 · 고정 2)는 실행해서 확인하지 않았다. `/products/?sql=1`에서 볼 수 있다.

## 3. 고치는 방법 두 가지

모델 속성은 `.order_by()` · `.filter()` · `.aggregate()`를 새로 부르므로, 뷰에 `prefetch_related`만 더해서는 미리 가져온 결과를 쓰지 않는다. 그래서 속성을 바꾸거나, 속성을 거치지 않아야 한다.

### 방법 A (추천) — 뷰에서 한 번에 가져와 행을 만든다

- `product_list`에서 `select_related("category")`로 종류를 함께 가져온다.
- 재료(이름순), 영업 매장 재고, 숨기지 않은 리뷰를 `Prefetch`로 각각 한 번에 가져온다.
- 상품마다 `slug · name · category · price · ingredient_names · stock_total · rating_summary`를 가진 행을 만들어 `products`로 넘긴다. 템플릿이 읽는 이름이 같아 템플릿은 그대로다.
- 별점은 `models.py:71`과 같이 `Decimal` + `ROUND_HALF_UP`으로 계산한다.
- 바꾸는 파일: `catalog/views.py` 1개.
- 쿼리 수(계산): 전체 5번, 종류 선택 6번. 상품 수와 무관하고 G1의 8개 이하에 든다.
- 단점: R3(재료 줄이기)와 R5(별점 반올림)의 계산이 `models.py`와 `views.py` 두 곳에 생긴다. 상품 상세는 `models.py`의 것을 계속 쓰므로, 나중에 한쪽만 고치면 목록과 상세의 별점 표시가 달라진다.

### 방법 B — 모델 속성이 미리 가져온 값을 쓰게 한다

- 뷰는 `select_related` · `prefetch_related` · 집계 주석(`Subquery`)을 더한다.
- `models.py`의 속성 세 개는 미리 가져온 값이 있으면 그것을 쓰고, 없으면 지금처럼 조회한다.
- 바꾸는 파일: `catalog/models.py` · `catalog/views.py` 2개. 템플릿은 그대로다.
- 장점: 계산 규칙이 한 곳에 남는다. 리뷰 · 재고 행을 메모리에 올리지 않고 DB에서 더할 수 있다.
- 단점: 상품 상세가 함께 쓰는 `rating_summary`가 바뀐다.

### 비교

| 항목 | A | B |
|---|---|---|
| 바꾸는 파일 | 1 | 2 |
| 화면 값 | 그대로 | 그대로 |
| 계산 규칙의 위치 | 두 곳 | 한 곳 |
| 상품 상세 영향 | 없음 | 별점 요약(`product_detail.html:21`) |

**추천: A.** 화면 값을 유지하면서 바꾸는 파일이 적다. 계산 규칙을 한 곳에 두는 것이 더 중요하면 B를 고른다.

### 두 방법 모두 조심할 것

- `annotate(Sum("stocks__quantity"), Count("reviews"))`처럼 한 쿼리에서 두 관계를 조인해 더하면 행이 곱해져 재고와 리뷰 수가 틀린다(R4 · R5).
- 화면 저장(캐시)과 페이지 나누기는 제약 1 · 2에 어긋난다.
- 재료 정렬을 Python에서 해도 지금의 SQLite 정렬(코드 포인트 순)과 같지만, A는 DB의 `order_by("name")`을 그대로 쓴다.

### 한계

쿼리 수는 고정되지만, 600행을 그리는 시간과 읽어 오는 데이터 양은 상품 수에 따라 계속 늘어난다. 페이지를 나눌 수 없으므로(제약 1) 「시간이 함께 늘지 않는다」는 완료 조건은 엄밀히는 맞출 수 없고, 고친 뒤 시간을 재서 받아들일 만한지 판단해야 한다.

## 4. 영향 범위 (방법 A 기준)

- 수정 파일: `catalog/views.py`의 `product_list`
- 건드리지 않을 파일: `catalog/models.py`, `catalog/shop_views.py`, `templates/`, `catalog/templatetags/`, `catalog/context_processors.py`, `reservations/`, `bakery/`
- 함께 영향받는 화면: 없음. `product_list`는 `/products/`만 쓴다(`catalog/urls.py:9`). 홈과 함께 쓰는 `category_nav()`(`views.py:22`, `:37`)는 바꾸지 않는다. 홈 · 상단 메뉴 · 상품 상세 · 주문 완료의 목록 링크는 주소만 쓴다.
- 영향받는 기능: R1~R7과, 검증 기준에 없는 네 가지(골드 회원가 칸, 종류 필터, 제목의 상품 수, 빈 목록 안내). 상세는 `harness/CONTRACT-1.md` 「영향 범위」.

방법 B를 고르면 상품 상세의 별점 요약이 함께 영향받는 화면에 더해진다.

## 5. 체크리스트에 없는 기능

`notes/keep-1.md`에는 「품절」 한 줄만 있다. 위 영향받는 기능 가운데 나머지는 모두 없다.
