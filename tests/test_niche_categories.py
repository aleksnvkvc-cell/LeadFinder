"""Check under-targeted business categories have real safe OSM queries."""
import unittest
from global_search import CATEGORIES, build_query, validate
from leadfinder import CATEGORIES as LOCAL_CATEGORIES
from morpheus_search import TAG_VARIANTS, build_deep_query

NICHE = {
    "tapetar": ("craft", "upholsterer"),
    "izrada_reklama": ("craft", "signmaker"),
    "kamenorezac": ("craft", "stonemason"),
    "staklorezac": ("craft", "glaziery"),
    "alu_pvc_stolarija": ("craft", "window_construction"),
    "metalne_konstrukcije": ("craft", "metal_construction"),
    "keramicar": ("craft", "tiler"),
    "fotograf": ("craft", "photographer"),
    "casovnicar": ("craft", "clockmaker"),
    "knjigovezac": ("craft", "bookbinder"),
    "izrada_skela": ("craft", "scaffolder"),
    "izrada_namestaja": ("craft", "joiner"),
    "slusni_aparati": ("shop", "hearing_aids"),
    "medicinska_oprema": ("shop", "medical_supply"),
}
BBOX = (44.66, 20.25, 44.94, 20.65)


class NicheCategoriesTests(unittest.TestCase):
    def test_categories_available_in_both_interfaces(self):
        for category, tag in NICHE.items():
            with self.subTest(category=category):
                self.assertEqual(CATEGORIES[category], tag)
                self.assertEqual(LOCAL_CATEGORIES[category], tag)
                self.assertEqual(validate("Beograd", category), "Beograd")

    def test_overpass_normal_and_deep_query(self):
        for category, (key, value) in NICHE.items():
            with self.subTest(category=category):
                expected = f'["{key}"="{value}"]'
                self.assertIn(expected, build_query("RS", "Beograd", category, BBOX))
                self.assertIn(expected, build_deep_query(category, BBOX))
                self.assertIn((key, value), TAG_VARIANTS[category])

    def test_staklorezac_deep_includes_shop_variant(self):
        q = build_deep_query("staklorezac", BBOX)
        self.assertIn('["shop"="glaziery"]', q)


if __name__ == "__main__":
    unittest.main()
