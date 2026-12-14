import unittest
from rapidfuzz import fuzz

def calculate_fuzzy_score(s1, s2):
    if not s1 or not s2:
        return 0
    s1_clean = str(s1).strip().lower()
    s2_clean = str(s2).strip().lower()
    if s1_clean == s2_clean:
        return 100
    return fuzz.token_set_ratio(s1_clean, s2_clean)

def auto_match_rows(file_rows, file_columns, db_records, rk_source, rk_db, threshold=75):
    if not file_rows or not db_records or not rk_source or not rk_db:
        return []

    src_col_idx = file_columns.index(rk_source) if isinstance(file_columns, list) and rk_source in file_columns else -1

    db_entries = []
    for di, row in enumerate(db_records):
        val = row.get(rk_db)
        if val is not None:
            clean = str(val).strip().lower()
            if clean:
                db_entries.append({"clean": clean, "di": di, "original": str(val)})

    matched = []
    used_db = set()

    for si, src_row in enumerate(file_rows):
        src_val = None
        if isinstance(src_row, list):
            if 0 <= src_col_idx < len(src_row):
                src_val = src_row[src_col_idx]
        elif isinstance(src_row, dict):
            src_val = src_row.get(rk_source)

        if src_val is None:
            continue
        clean_src = str(src_val).strip().lower()
        if not clean_src or clean_src == '-' or clean_src == 'null':
            continue

        # 1. Exact match
        exact_entry = next((e for e in db_entries if e["di"] not in used_db and e["clean"] == clean_src), None)
        if exact_entry:
            used_db.add(exact_entry["di"])
            matched.append({
                "sourceIdx": si,
                "dbIdx": exact_entry["di"],
                "pairIdx": len(matched),
                "matchScore": 100
            })
            continue

        # 2. Alpha-numeric match
        alpha_src = ''.join(c for c in clean_src if c.isalnum())
        if len(alpha_src) > 2:
            alpha_entry = None
            for e in db_entries:
                if e["di"] in used_db:
                    continue
                alpha_db = ''.join(c for c in e["clean"] if c.isalnum())
                if alpha_db and (alpha_src == alpha_db or alpha_src in alpha_db or alpha_db in alpha_src):
                    alpha_entry = e
                    break
            if alpha_entry:
                used_db.add(alpha_entry["di"])
                matched.append({
                    "sourceIdx": si,
                    "dbIdx": alpha_entry["di"],
                    "pairIdx": len(matched),
                    "matchScore": 90
                })
                continue

        # 3. Fuzzy match fallback
        best_score = 0
        best_db_idx = -1
        for e in db_entries:
            if e["di"] in used_db:
                continue
            score = calculate_fuzzy_score(clean_src, e["clean"])
            if score > best_score:
                best_score = score
                best_db_idx = e["di"]

        if best_db_idx >= 0 and best_score >= threshold:
            used_db.add(best_db_idx)
            matched.append({
                "sourceIdx": si,
                "dbIdx": best_db_idx,
                "pairIdx": len(matched),
                "matchScore": best_score
            })

    return matched

class TestAutoRowMatching(unittest.TestCase):
    def test_dynamic_row_matching_different_indexes(self):
        file_columns = ["Product Name", "Qty", "Price"]
        file_rows = [
            ["Dolo 650mg Tablet", 10, 50.0],   # Row 0 -> Fuzzy matches DB Row 2 ("Dolo 650mg")
            ["Crocin 500mg", 20, 40.0],         # Row 1 -> Exact matches DB Row 0
            ["Random Unrelated Item XYZ", 5, 100.0] # Row 2 -> No match (score < 75)
        ]

        db_records = [
            {"id": 101, "product_name": "Crocin 500mg", "stock": 500},     # DB Row 0
            {"id": 102, "product_name": "Aspirin 100mg", "stock": 200},    # DB Row 1
            {"id": 103, "product_name": "Dolo 650mg", "stock": 300},       # DB Row 2
        ]

        rk_source = "Product Name"
        rk_db = "product_name"

        matched = auto_match_rows(file_rows, file_columns, db_records, rk_source, rk_db, threshold=75)

        self.assertEqual(len(matched), 2)
        # Row 0 ("Dolo 650mg Tablet") fuzzy matches DB Row 2 ("Dolo 650mg") above threshold 75%
        self.assertEqual(matched[0]["sourceIdx"], 0)
        self.assertEqual(matched[0]["dbIdx"], 2)
        self.assertGreaterEqual(matched[0]["matchScore"], 75)

        # Row 1 ("Crocin 500mg") exact matches DB Row 0
        self.assertEqual(matched[1]["sourceIdx"], 1)
        self.assertEqual(matched[1]["dbIdx"], 0)
        self.assertEqual(matched[1]["matchScore"], 100)

if __name__ == "__main__":
    unittest.main()
