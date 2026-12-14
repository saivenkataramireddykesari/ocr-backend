import unittest
import json

class TestMultiColumnCompareLogic(unittest.TestCase):
    def test_multi_column_comparison_mapping(self):
        columns = ["Item Description", "Order Qty", "Net Amount"]
        rows = [
            ["Dolo 650mg", "10", "150.00"],
            ["Crocin 500mg", "5", "80.00"]
        ]
        db_records = [
            {"id": 1, "product_name": "Dolo 650mg", "quantity": 10, "amount": 150.00},
            {"id": 2, "product_name": "Crocin 500mg", "quantity": 5, "amount": 90.00}
        ]

        mapped_pairs = [
            {"extracted_column": "Order Qty", "db_column": "quantity"},
            {"extracted_column": "Net Amount", "db_column": "amount"}
        ]

        comparisons = []
        for pair in mapped_pairs:
            ext_col = pair["extracted_column"]
            db_col = pair["db_column"]
            ext_col_idx = columns.index(ext_col)

            for row in rows:
                p_name = row[0]
                ext_val = row[ext_col_idx]
                db_rec = next((r for r in db_records if r["product_name"] == p_name), None)
                db_val = str(db_rec[db_col]) if db_rec else None
                status = "MATCHED" if str(ext_val).strip() == str(db_val).strip() else "MISMATCHED"

                comparisons.append({
                    "product_name": p_name,
                    "extracted_column": ext_col,
                    "database_column": db_col,
                    "extracted_value": ext_val,
                    "database_value": db_val,
                    "status": status
                })

        # Check total comparisons: 2 mapped pairs x 2 rows = 4 comparison items
        self.assertEqual(len(comparisons), 4)

        # Dolo Qty: 10 vs 10 -> MATCHED
        dolo_qty = next(c for c in comparisons if c["product_name"] == "Dolo 650mg" and c["extracted_column"] == "Order Qty")
        self.assertEqual(dolo_qty["status"], "MATCHED")

        # Crocin Amount: 80.00 vs 90.0 -> MISMATCHED
        crocin_amt = next(c for c in comparisons if c["product_name"] == "Crocin 500mg" and c["extracted_column"] == "Net Amount")
        self.assertEqual(crocin_amt["status"], "MISMATCHED")

if __name__ == "__main__":
    unittest.main()
