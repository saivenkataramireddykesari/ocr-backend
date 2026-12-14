import asyncio
import json
import sys
import unittest
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Add backend root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.utils.database import Base, ExtractedData, DocumentMapping
from app.utils.filename_parser import compute_header_fingerprint
from app.utils.reporting_period import extract_reporting_period
from app.schemas.api import StoreMappingCompareRequest, ColumnMappingPair
from app.routes.api import (
    get_secondary_sales_by_filename,
    query_database_by_filename_details,
    compare_store_mapping_logic,
    auto_process_file_pipeline,
)


class TestReportingPeriodAndMonthFiltering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=cls.engine)
        cls.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)
        with cls.engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE secondary_sales (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    Division_name TEXT,
                    Stockist_code TEXT,
                    Month INTEGER,
                    Year INTEGER,
                    Product_name TEXT,
                    Closing_unit REAL
                )
            """))
            conn.execute(text("""
                INSERT INTO secondary_sales (Division_name, Stockist_code, Month, Year, Product_name, Closing_unit)
                VALUES
                    ('NUCLEUS', 'UPGZB02', 8, 2026, 'DEKSEL NANO', 119),
                    ('NUCLEUS', 'UPGZB02', 8, 2026, 'DEKSEL NEO 5s', 173),
                    ('NUCLEUS', 'UPGZB02', 11, 2026, 'DEKSEL NANO', 341),
                    ('NUCLEUS', 'TSSEC03', 8, 2026, 'DEKSEL NANO', 742),
                    ('NUCLEUS', 'WBKLK0048', 7, 2026, 'XGESIC LA TAB 15S', 5),
                    ('NUCLEUS', 'WBKLK0048', 8, 2026, 'XGESIC LA TAB 15S', 99),
                    ('STIMULUS', 'APSKL02', 8, 2026, 'ITEM A', 10)
            """))

            # Seed scanned ExtractedData records for multiple months
            cls.nov_doc_id = "doc_nov_2026"
            cls.aug_doc_id = "doc_aug_2026"
            cls.tssec_jul_doc_id = "doc_tssec_jul_2026"
            cls.tssec_aug_doc_id = "doc_tssec_aug_2026"
            cls.jul_xls_doc_id = "doc_jul_xls_2026"
            cls.no_date_doc_id = "doc_no_date_2026"

            nov_content = {
                "file_name": "NUC-GHAZIABAD-BM_UPGZB02_sales_WhatsApp Image 2026-11-20 at 2_2026_11_20_14_53_07.jpeg",
                "date": "01-10-2026 - 04-11-2026",
                "plain_text": "TAYAL PHARMACEUTICALS\nSTOCK & SALES ANALYSIS 01-10-2026 - 04-11-2026",
                "tables": [{
                    "columns": ["ITEM DESCRIPTION", "CLOSING"],
                    "rows": [["DEKSEL NANO", "341"]]
                }],
            }
            aug_content = {
                "file_name": "NUC-GHAZIABAD-BM_UPGZB02_sales_tayal_2026_09_01_21_39_02.jpeg",
                "date": "Sep 1, 2026",
                "plain_text": "TAYAL PHARMACEUTICALS\nSales & Stock Statement (From 01/08/2026 Upto 31/08/2026)\nSep 1, 2026",
                "tables": [{
                    "columns": ["ITEM DESCRIPTION", "CLOSING"],
                    "rows": [["DEKSEL NANO", "119"], ["DEKSEL NEO 5s", "173"]]
                }],
            }
            tssec_jul_content = {
                "file_name": "NUC-HYDERABAD-2-BM_TSSEC03_sales_Om Pharma Inc - HYD_2026_08_14_10_55_14.Pdf",
                "date": "01/07/2026 To 31/07/2026",
                "plain_text": "OM PHARMA INC.\nStock & Sales Statement\nFrom 01/07/2026 To 31/07/2026 Page : 1",
                "tables": [{
                    "columns": ["Product Name", "Qoh"],
                    "rows": [["DEKSEL NANO", "700"]]
                }],
            }
            tssec_aug_content = {
                "file_name": "NUC-HYDERABAD-2-BM_TSSEC03_sales_Om Pharma Inc - HYD_2026_09_02_20_24_42.Pdf",
                "date": "01/08/2026 To 31/08/2026",
                "plain_text": "OM PHARMA INC.\nStock & Sales Statement\nFrom 01/08/2026 To 31/08/2026 Page : 1",
                "tables": [{
                    "columns": ["Product Name", "Qoh"],
                    "rows": [["DEKSEL NANO", "742"]]
                }],
            }
            jul_xls_content = {
                "file_name": "NUC-BARDHAMAN-BM_WBKLK0048_sales_PULSE_2026_09_21_20_23_00.xls",
                "date": None,
                "plain_text": "Excel file with 1 sheet(s):\nSheet: Sheet1\nColumn names: Niramay Distributer Sale & Stock statement July'26., Unnamed: 1",
                "tables": [{
                    "columns": ["Niramay Distributer Sale & Stock statement July'26.", "Unnamed: 1"],
                    "rows": [["Item Name", "Closing Stk"], ["XGESIC LA TAB 15S", "5"]]
                }],
            }
            no_date_content = {
                "file_name": "STI-VISAKHAPATNAM-BM_APSKL02_sales_SRI LAXMI SRINIVASA SRIKAKUALM_2026_09_04_11_48_51.xlsx",
                "date": None,
                "plain_text": "Excel file with 1 sheet(s):\nSheet: Sheet1\nColumn names: item_name, clos_qty",
                "tables": [{
                    "columns": ["item_name", "clos_qty"],
                    "rows": [["ITEM A", "10"]]
                }],
            }

        db = cls.SessionLocal()
        try:
            db.add_all([
                ExtractedData(
                    document_id=cls.nov_doc_id,
                    file_name=nov_content["file_name"],
                    division="NUCLEUS",
                    stocklist_code="UPGZB02",
                    extracted_text=json.dumps(nov_content),
                ),
                ExtractedData(
                    document_id=cls.aug_doc_id,
                    file_name=aug_content["file_name"],
                    division="NUCLEUS",
                    stocklist_code="UPGZB02",
                    extracted_text=json.dumps(aug_content),
                ),
                ExtractedData(
                    document_id=cls.tssec_jul_doc_id,
                    file_name=tssec_jul_content["file_name"],
                    division="NUCLEUS",
                    stocklist_code="TSSEC03",
                    extracted_text=json.dumps(tssec_jul_content),
                ),
                ExtractedData(
                    document_id=cls.tssec_aug_doc_id,
                    file_name=tssec_aug_content["file_name"],
                    division="NUCLEUS",
                    stocklist_code="TSSEC03",
                    extracted_text=json.dumps(tssec_aug_content),
                ),
                ExtractedData(
                    document_id=cls.jul_xls_doc_id,
                    file_name=jul_xls_content["file_name"],
                    division="NUCLEUS",
                    stocklist_code="WBKLK0048",
                    extracted_text=json.dumps(jul_xls_content),
                ),
                ExtractedData(
                    document_id=cls.no_date_doc_id,
                    file_name=no_date_content["file_name"],
                    division="STIMULUS",
                    stocklist_code="APSKL02",
                    extracted_text=json.dumps(no_date_content),
                ),
                DocumentMapping(
                    mapping_name="NUCLEUS_UPGZB02_SALES",
                    mapping_key="NUCLEUS|UPGZB02|sales|jpeg",
                    fingerprint=compute_header_fingerprint(["ITEM DESCRIPTION", "CLOSING"]),
                    row_key_source="ITEM DESCRIPTION",
                    row_key_database="Product_name",
                    mapping_config=json.dumps({
                        "columns": [{"source_column_id": "CLOSING", "source_column_name": "CLOSING", "database_column": "Closing_unit"}]
                    }),
                    status="active",
                    version=1,
                ),
            ])
            db.commit()
        finally:
            db.close()

    def test_extract_reporting_period_from_scanned_content(self):
        # 1. Reporting range overrides print date
        rp_print_vs_period = extract_reporting_period(
            {
                "date": "Aug 1, 2026",
                "plain_text": "Sales & Stock Statement\n(From 01/07/2026 Upto 31/07/2026)",
                "tables": [],
            },
            "MAX-SILIGURI-BM_WBSLG02_sales_IMG-20260801-WA0058_2026_08_03_10_03_50.jpg",
        )
        self.assertTrue(rp_print_vs_period["is_identified"])
        self.assertEqual((rp_print_vs_period["month"], rp_print_vs_period["year"]), (7, 2026))

        # 2. Excel title overrides September upload timestamp
        rp_xls = extract_reporting_period(
            {
                "date": None,
                "plain_text": "Excel file",
                "tables": [{"columns": ["Niramay Distributer Sale & Stock statement July'26.", "Unnamed: 1"], "rows": []}],
            },
            "NUC-BARDHAMAN-BM_WBKLK0048_sales_PULSE_2026_09_21_20_23_00.xls",
        )
        self.assertTrue(rp_xls["is_identified"])
        self.assertEqual((rp_xls["month"], rp_xls["year"]), (7, 2026))

        # 3. Missing content date does NOT fall back to portal upload timestamp
        rp_missing = extract_reporting_period(
            {
                "date": None,
                "plain_text": "Excel file",
                "tables": [{"columns": ["item_name", "clos_qty"], "rows": [["ITEM A", "10"]]}],
            },
            "STI-VISAKHAPATNAM-BM_APSKL02_sales_SRI LAXMI SRINIVASA SRIKAKUALM_2026_09_04_11_48_51.xlsx",
        )
        self.assertFalse(rp_missing["is_identified"])
        self.assertIsNone(rp_missing["month"])
        self.assertIsNone(rp_missing["year"])

        # 4. Excel FromDt/ToDt columns
        rp_from_to = extract_reporting_period(
            {
                "date": None,
                "plain_text": "Excel file with 1 sheet(s):\nSheet: Sheet1\nColumn names: FinYear, FromDt, ToDt, Product_ID",
                "tables": [{
                    "columns": ["FinYear", "FromDt", "ToDt", "Product_ID"],
                    "rows": [["", "2026-07-01", "2026-07-31", "P1"]],
                }],
            },
            "MAX-KOCHI-BM_KECOC06_sales_Monthly_2026_08_17_11_11_13.xlsx",
        )
        self.assertTrue(rp_from_to["is_identified"])
        self.assertEqual((rp_from_to["month"], rp_from_to["year"]), (7, 2026))

        # 5. Two-digit numeric date range (01/08/26 - 31/08/26) and Month/Year float columns
        rp_short_num = extract_reporting_period(
            {
                "date": None,
                "plain_text": "Sales Statement 01/08/26 - 31/08/26",
                "tables": [],
            },
            "NUC-GHAZIABAD-BM_UPGZB02_sales_stmt_2026_09_01_10_00_00.pdf",
        )
        self.assertTrue(rp_short_num["is_identified"])
        self.assertEqual((rp_short_num["month"], rp_short_num["year"]), (8, 2026))

        rp_float_cols = extract_reporting_period(
            {
                "date": None,
                "plain_text": "Excel file",
                "tables": [{"columns": ["Month", "Year", "Product"], "rows": [["8.0", "2026.0", "DEKSEL NANO"]]}],
            },
            "NUC-GHAZIABAD-BM_UPGZB02_sales_stmt_2026_09_01_10_00_00.xlsx",
        )
        self.assertTrue(rp_float_cols["is_identified"])
        self.assertEqual((rp_float_cols["month"], rp_float_cols["year"]), (8, 2026))

        # 6. Opening-stock / previous-month line must not override actual reporting month
        rp_opening_noise = extract_reporting_period(
            {
                "date": None,
                "plain_text": "Opening Stock as on 31-07-2026\nClosing Stock as on 31-08-2026",
                "tables": [],
            },
            "NUC-GHAZIABAD-BM_UPGZB02_sales_stmt_2026_09_01_10_00_00.pdf",
        )
        self.assertTrue(rp_opening_noise["is_identified"])
        self.assertEqual((rp_opening_noise["month"], rp_opening_noise["year"]), (8, 2026))

    def test_fetches_only_exact_month_and_year_for_each_file(self):
        db = self.SessionLocal()
        try:
            # November 2026 image -> only Month=11, Year=2026
            nov_res = asyncio.run(get_secondary_sales_by_filename(
                filename="NUC-GHAZIABAD-BM_UPGZB02_sales_WhatsApp Image 2026-11-20 at 2_2026_11_20_14_53_07.jpeg",
                document_id=self.nov_doc_id,
                db=db,
            ))
            self.assertFalse(nov_res["requires_period_confirmation"])
            self.assertEqual(nov_res["record_count"], 1)
            self.assertEqual(nov_res["parsed_data"]["month"], 11)
            self.assertEqual(nov_res["parsed_data"]["year"], 2026)
            self.assertTrue(all(r["Month"] == 11 and r["Year"] == 2026 for r in nov_res["records"]))

            # August 2026 image -> only Month=8, Year=2026 (even though print date says Sep 1, 2026)
            aug_res = asyncio.run(get_secondary_sales_by_filename(
                filename="NUC-GHAZIABAD-BM_UPGZB02_sales_tayal_2026_09_01_21_39_02.jpeg",
                document_id=self.aug_doc_id,
                db=db,
            ))
            self.assertEqual(aug_res["record_count"], 2)
            self.assertEqual(aug_res["parsed_data"]["month"], 8)
            self.assertTrue(all(r["Month"] == 8 and r["Year"] == 2026 for r in aug_res["records"]))

            # July 2026 Excel (uploaded in Sept) -> only Month=7, Year=2026
            jul_res = asyncio.run(get_secondary_sales_by_filename(
                filename="NUC-BARDHAMAN-BM_WBKLK0048_sales_PULSE_2026_09_21_20_23_00.xls",
                document_id=self.jul_xls_doc_id,
                db=db,
            ))
            self.assertEqual(jul_res["record_count"], 1)
            self.assertEqual(jul_res["parsed_data"]["month"], 7)
            self.assertTrue(all(r["Month"] == 7 and r["Year"] == 2026 for r in jul_res["records"]))

            # TSSEC03 PDF with 01/07/2026 To 31/07/2026 (uploaded 2026_08_14) -> must detect July 2026 (0 records, NOT August)
            tssec_jul_res = asyncio.run(get_secondary_sales_by_filename(
                filename="NUC-HYDERABAD-2-BM_TSSEC03_sales_Om Pharma Inc - HYD_2026_08_14_10_55_14.Pdf",
                document_id=self.tssec_jul_doc_id,
                db=db,
            ))
            self.assertEqual(tssec_jul_res["parsed_data"]["month"], 7)
            self.assertEqual(tssec_jul_res["parsed_data"]["year"], 2026)
            self.assertEqual(tssec_jul_res["record_count"], 0)

            # TSSEC03 PDF with 01/08/2026 To 31/08/2026 (uploaded 2026_09_02) -> must detect August 2026 and fetch Month=8
            tssec_aug_res = asyncio.run(get_secondary_sales_by_filename(
                filename="NUC-HYDERABAD-2-BM_TSSEC03_sales_Om Pharma Inc - HYD_2026_09_02_20_24_42.Pdf",
                document_id=self.tssec_aug_doc_id,
                db=db,
            ))
            self.assertEqual(tssec_aug_res["parsed_data"]["month"], 8)
            self.assertEqual(tssec_aug_res["parsed_data"]["year"], 2026)
            self.assertEqual(tssec_aug_res["record_count"], 1)
            self.assertEqual(tssec_aug_res["records"][0]["Month"], 8)
        finally:
            db.close()

    def test_missing_period_blocks_db_fetch_without_manual_override(self):
        db = self.SessionLocal()
        try:
            fname = "STI-VISAKHAPATNAM-BM_APSKL02_sales_SRI LAXMI SRINIVASA SRIKAKUALM_2026_09_04_11_48_51.xlsx"
            res = asyncio.run(get_secondary_sales_by_filename(
                filename=fname,
                document_id=self.no_date_doc_id,
                db=db,
            ))
            self.assertTrue(res["success"])
            self.assertFalse(res["requires_period_confirmation"])
            self.assertEqual(res["record_count"], 0)
            self.assertEqual(res["records"], [])
            self.assertIn("could not be identified", res["message"].lower())

            # Fallback endpoint must behave identically
            res_fb = asyncio.run(query_database_by_filename_details(
                filename=fname,
                document_id=self.no_date_doc_id,
                db=db,
            ))
            self.assertFalse(res_fb["requires_period_confirmation"])
            self.assertEqual(res_fb["record_count"], 0)
            self.assertEqual(res_fb["records"], [])
        finally:
            db.close()

    def test_consecutive_months_excel_and_pdf_isolation(self):
        db = self.SessionLocal()
        try:
            # Consecutive Excel files for WBKLK0048: July 2026 (1 record) vs August 2026 (1 record) vs September 2026 (0 records)
            aug_xls_doc_id = "doc_aug_xls_2026"
            sep_xls_doc_id = "doc_sep_xls_2026"
            aug_xls_content = {
                "file_name": "NUC-BARDHAMAN-BM_WBKLK0048_sales_PULSE_2026_09_22_10_00_00.xlsx",
                "date": None,
                "plain_text": "Excel file with 1 sheet(s)",
                "tables": [{"columns": ["Niramay Distributer Sale & Stock statement Aug'26.", "Unnamed: 1"], "rows": [["XGESIC LA TAB 15S", "99"]]}],
            }
            sep_xls_content = {
                "file_name": "NUC-BARDHAMAN-BM_WBKLK0048_sales_PULSE_2026_10_05_10_00_00.xlsx",
                "date": None,
                "plain_text": "Excel file with 1 sheet(s)",
                "tables": [{"columns": ["Niramay Distributer Sale & Stock statement Sep'26.", "Unnamed: 1"], "rows": [["XGESIC LA TAB 15S", "120"]]}],
            }
            db.add_all([
                ExtractedData(document_id=aug_xls_doc_id, file_name=aug_xls_content["file_name"], division="NUCLEUS", stocklist_code="WBKLK0048", extracted_text=json.dumps(aug_xls_content)),
                ExtractedData(document_id=sep_xls_doc_id, file_name=sep_xls_content["file_name"], division="NUCLEUS", stocklist_code="WBKLK0048", extracted_text=json.dumps(sep_xls_content)),
            ])
            db.commit()

            jul_res = asyncio.run(get_secondary_sales_by_filename(
                filename="NUC-BARDHAMAN-BM_WBKLK0048_sales_PULSE_2026_09_21_20_23_00.xls",
                document_id=self.jul_xls_doc_id,
                db=db,
            ))
            self.assertEqual((jul_res["parsed_data"]["month"], jul_res["parsed_data"]["year"]), (7, 2026))
            self.assertEqual(jul_res["record_count"], 1)
            self.assertEqual(jul_res["records"][0]["Closing_unit"], 5.0)

            aug_res = asyncio.run(get_secondary_sales_by_filename(
                filename=aug_xls_content["file_name"],
                document_id=aug_xls_doc_id,
                db=db,
            ))
            self.assertEqual((aug_res["parsed_data"]["month"], aug_res["parsed_data"]["year"]), (8, 2026))
            self.assertEqual(aug_res["record_count"], 1)
            self.assertEqual(aug_res["records"][0]["Closing_unit"], 99.0)

            sep_res = asyncio.run(get_secondary_sales_by_filename(
                filename=sep_xls_content["file_name"],
                document_id=sep_xls_doc_id,
                db=db,
            ))
            self.assertEqual((sep_res["parsed_data"]["month"], sep_res["parsed_data"]["year"]), (9, 2026))
            self.assertEqual(sep_res["record_count"], 0)
            self.assertEqual(sep_res["records"], [])
            self.assertIn("September 2026", sep_res["message"])
        finally:
            db.close()

    def test_compare_and_auto_mapping_respect_month_and_year(self):
        db = self.SessionLocal()
        try:
            # Reusable template auto-mapping for November file must match Nov DB Closing_unit=341, NOT Aug=119
            nov_db_data = db.query(ExtractedData).filter(ExtractedData.document_id == self.nov_doc_id).first()
            auto_res = auto_process_file_pipeline(db, nov_db_data)
            self.assertEqual(auto_res["status"], "Completed")
            self.assertTrue(auto_res["auto_applied"])
            self.assertEqual(auto_res["match_percentage"], 100.0)
            self.assertEqual(auto_res["comparisons"][0]["database_value"], 341.0)

            # Direct compare for missing-period file must raise 400 instead of comparing wrong month
            with self.assertRaises(HTTPException) as ctx:
                compare_store_mapping_logic(
                    db,
                    StoreMappingCompareRequest(
                        filename="STI-VISAKHAPATNAM-BM_APSKL02_sales_SRI LAXMI SRINIVASA SRIKAKUALM_2026_09_04_11_48_51.xlsx",
                        document_id=self.no_date_doc_id,
                        stocklist_code="APSKL02",
                        division="STIMULUS",
                        column_mappings=[ColumnMappingPair(extracted_column="clos_qty", db_column="Closing_unit")],
                        extracted_product_column="item_name",
                        database_product_column="Product_name",
                    ),
                )
            self.assertEqual(ctx.exception.status_code, 400)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
