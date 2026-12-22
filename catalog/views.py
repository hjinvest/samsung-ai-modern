"""본사 화면: 홈과 상품 목록. 상품 상세·회원 등급·장바구니·주문 화면은 shop_views.py에 있다."""

from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render

from .models import Category, Ingredient, Product, Review, Stock, Store


def category_nav():
    """종류 필터에 보여 줄 종류와 판매 중인 상품 수(쿼리 1번)."""
    return Category.objects.annotate(active_count=Count("products", filter=Q(products__is_active=True))).order_by(
        "display_order"
    )


def home(request):
    context = {
        "product_count": Product.objects.filter(is_active=True).count(),
        "store_count": Store.objects.count(),
        "open_store_count": Store.objects.filter(is_open=True).count(),
        "review_count": Review.objects.count(),
        "categories": category_nav(),
    }
    return render(request, "catalog/home.html", context)


def _product_row(product):
    """상품 목록의 한 행. 미리 가져온 값(.all())만 읽어, 행마다 쿼리를 보내지 않는다.

    계산 규칙은 Product.ingredient_names · stock_total · rating_summary와 같다. 규칙을 바꾸면 두 곳을 함께 바꾼다.
    """
    names = [ingredient.name for ingredient in product.ingredients.all()]
    ingredient_names = ", ".join(names[:3])
    if len(names) > 3:
        ingredient_names += f" 외 {len(names) - 3}개"

    ratings = [review.rating for review in product.reviews.all()]
    rating_summary = "리뷰 없음"
    if ratings:
        average = (Decimal(sum(ratings)) / Decimal(len(ratings))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        rating_summary = f"{average} ({len(ratings)})"

    return {
        "slug": product.slug,
        "name": product.name,
        "category": product.category,
        "price": product.price,
        "ingredient_names": ingredient_names,
        "stock_total": sum(stock.quantity for stock in product.stocks.all()),
        "rating_summary": rating_summary,
    }


def product_list(request):
    """본사 상품 목록. ?category=<slug>로 종류를 고른다. 판매 중지 상품은 보여 주지 않는다(R1)."""
    products = Product.objects.filter(is_active=True).order_by("category__display_order", "name")
    selected = None
    slug = request.GET.get("category")
    if slug:
        selected = get_object_or_404(Category, slug=slug)
        products = products.filter(category=selected)
    # 행에 필요한 값을 종류마다 한 번에 가져온다. 쿼리 수가 상품 수와 함께 늘지 않는다.
    products = products.select_related("category").prefetch_related(
        Prefetch("ingredients", Ingredient.objects.order_by("name")),
        Prefetch("stocks", Stock.objects.filter(store__is_open=True)),
        Prefetch("reviews", Review.objects.filter(is_hidden=False)),
    )
    context = {
        "products": [_product_row(product) for product in products],
        "categories": category_nav(),
        "selected": selected,
    }
    return render(request, "catalog/product_list.html", context)
