import unittest
import re
from datetime import date, datetime
from backend.app.services.external_file_scraper import ExternalFileScraper

class TestExternalFileScraper(unittest.TestCase):
    def setUp(self):
        ExternalFileScraper._instance = None
        ExternalFileScraper._cache = {}
        self.scraper = ExternalFileScraper()

    def test_extract_upload_date_from_filename(self):
        filename = "ZEN-VIJAYAWADA-BM_ZAPVJW0004_sales_Vjwda SV Med SSS Dec 25_2026_01_14_08_18_07.pdf"
        upload_date = self.scraper._extract_upload_date_from_filename(filename)
        self.assertEqual(upload_date, date(2026, 1, 14))

    def test_extract_sales_date_from_filename(self):
        filename = "Sales_Jan 05_2023.jpg"
        sales_date = self.scraper._extract_sales_date_from_filename(filename)
        self.assertEqual(sales_date, date(2023, 1, 5))

        filename = "Monthly_Feb 10.pdf"
        current_year = datetime.now().year
        sales_date = self.scraper._extract_sales_date_from_filename(filename)
        self.assertEqual(sales_date, date(current_year, 2, 10))

if __name__ == "__main__":
    unittest.main()
