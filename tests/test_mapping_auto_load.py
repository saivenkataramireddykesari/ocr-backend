import sys
import unittest
from pathlib import Path

# Add backend root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.utils.filename_parser import compute_header_fingerprint, build_mapping_key

class TestHeaderFingerprintAndMapping(unittest.TestCase):
    def test_compute_header_fingerprint_case_and_order_insensitive(self):
        cols1 = ["Product Name", "QTY", "Amount"]
        cols2 = ["amount", "product name", "qty"]
        cols3 = ["Product Name", "Quantity", "Amount"] # different header name

        fp1 = compute_header_fingerprint(cols1)
        fp2 = compute_header_fingerprint(cols2)
        fp3 = compute_header_fingerprint(cols3)

        self.assertIsNotNone(fp1)
        self.assertEqual(fp1, fp2, "Fingerprints should match regardless of order or case")
        self.assertNotEqual(fp1, fp3, "Fingerprints should differ if column names differ")

    def test_build_mapping_key(self):
        key = build_mapping_key("MAX-AURANGABAD-BM_MHBLD02_sales_test.pdf", division="MAXIMUS", stockist_code="MHBLD02", document_type="sales", file_extension="pdf")
        self.assertEqual(key, "MAXIMUS|MHBLD02|sales|pdf")

if __name__ == "__main__":
    unittest.main()
