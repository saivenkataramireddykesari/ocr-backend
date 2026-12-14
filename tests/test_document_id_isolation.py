import sys
import unittest
import json
from pathlib import Path

# Add backend root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.utils.database import _init_sqlite_fallback, get_db, ExtractedData, ReconciledData, _sync_table_columns
from app.routes.api import generate_document_id

class TestDocumentIdIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _init_sqlite_fallback()

    def test_document_id_generation(self):
        doc_id1 = generate_document_id()
        doc_id2 = generate_document_id()
        self.assertTrue(doc_id1.startswith("doc_"))
        self.assertTrue(doc_id2.startswith("doc_"))
        self.assertNotEqual(doc_id1, doc_id2, "Each generated document_id must be unique")

    def test_same_filename_multiple_months_isolation(self):
        db_gen = get_db()
        db = next(db_gen)

        same_filename = "monthly_sales_statement.pdf"
        march_doc_id = generate_document_id()
        april_doc_id = generate_document_id()

        # March Upload
        march_ext = ExtractedData(
            document_id=march_doc_id,
            file_name=same_filename,
            division="MAXIMUS",
            stocklist_code="MHBLD02",
            extracted_text=json.dumps({"tables": [{"columns": ["Product", "March_Qty"]}]})
        )
        db.add(march_ext)

        # April Upload (Same filename!)
        april_ext = ExtractedData(
            document_id=april_doc_id,
            file_name=same_filename,
            division="MAXIMUS",
            stocklist_code="MHBLD02",
            extracted_text=json.dumps({"tables": [{"columns": ["Product", "April_Qty"]}]})
        )
        db.add(april_ext)
        db.commit()

        # Verify both file instances exist separately in ExtractedData
        rec_march = db.query(ExtractedData).filter(ExtractedData.document_id == march_doc_id).first()
        rec_april = db.query(ExtractedData).filter(ExtractedData.document_id == april_doc_id).first()

        self.assertIsNotNone(rec_march)
        self.assertIsNotNone(rec_april)
        self.assertEqual(rec_march.file_name, rec_april.file_name)
        self.assertNotEqual(rec_march.document_id, rec_april.document_id)

        # March Reconciled Data
        db.add(ReconciledData(document_id=march_doc_id, file_name=same_filename, product_name="Item A", status="Matched"))
        # April Reconciled Data
        db.add(ReconciledData(document_id=april_doc_id, file_name=same_filename, product_name="Item B", status="Mismatched"))
        db.commit()

        # Check reconciliation isolation by document_id
        march_recs = db.query(ReconciledData).filter(ReconciledData.document_id == march_doc_id).all()
        april_recs = db.query(ReconciledData).filter(ReconciledData.document_id == april_doc_id).all()

        self.assertEqual(len(march_recs), 1)
        self.assertEqual(march_recs[0].product_name, "Item A")
        self.assertEqual(len(april_recs), 1)
        self.assertEqual(april_recs[0].product_name, "Item B")

if __name__ == "__main__":
    unittest.main()
