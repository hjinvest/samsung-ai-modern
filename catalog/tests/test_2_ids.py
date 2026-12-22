"""ID 검사(catalog): 매핑과 catalog 테스트 주석의 ID가 맞는지 본다. 화면은 열지 않는다."""

from django.test import SimpleTestCase

from catalog.tests import ids


class CatalogIdTest(SimpleTestCase):
    # ID 형식 · 중복 · 매핑과 테스트 주석의 어긋남이 없다
    def test_ids_match_feature_map(self):
        errors = ids.check("catalog")
        self.assertEqual(errors, [], "\n" + "\n".join(errors))
