"""
Database service for connecting to database and querying stocklist data.
Supports SQLite by default, can be extended for other databases.
"""

import sqlite3
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

from ..utils.logger import get_logger
from ..utils.filename_parser import parse_filename, get_division_from_code


logger = get_logger()


class DatabaseService:
    """
    Service for database operations.
    Handles connection and queries for stocklist data.
    """
    
    def __init__(self, db_path: Optional[str] = None):
        """
        Initialize database service.
        
        Args:
            db_path: Path to SQLite database file. If None, uses default path.
        """
        if db_path is None:
            # Default database path in backend folder
            backend_path = Path(__file__).parent.parent.parent
            db_path = backend_path / "data" / "stocklist.db"
        
        self.db_path = Path(db_path)
        self._connection = None
        
        # Ensure data directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self) -> sqlite3.Connection:
        """
        Get or create database connection.
        
        Returns:
            SQLite connection object
        """
        if self._connection is None:
            self._connection = sqlite3.connect(str(self.db_path))
            self._connection.row_factory = sqlite3.Row
        return self._connection
    
    def close(self):
        """Close database connection."""
        if self._connection:
            self._connection.close()
            self._connection = None
    
    def initialize_database(self, sample_data: bool = True):
        """
        Initialize database with tables and optional sample data.
        
        Args:
            sample_data: Whether to insert sample data for testing
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Create stocklist table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS stocklist_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                division TEXT NOT NULL,
                division_code TEXT NOT NULL,
                stocklist_code TEXT NOT NULL,
                stocklist_name TEXT,
                city TEXT,
                product_code TEXT,
                product_name TEXT,
                quantity INTEGER,
                amount REAL,
                month TEXT,
                year INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Create index for faster queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_stocklist_division 
            ON stocklist_data(division, stocklist_code)
        """)
        
        conn.commit()
        
        if sample_data:
            self._insert_sample_data()
        
        logger.info(f"Database initialized at {self.db_path}")
    
    def _insert_sample_data(self):
        """Insert sample data for testing purposes."""
        sample_records = [
            # NUC (Nucleus) - Cuttack
            ("Nucleus", "NUC", "ORCTK05", "Cuttack Medical", "Cuttack", "PROD001", "Product A", 100, 5000.00, "April", 2026),
            ("Nucleus", "NUC", "ORCTK05", "Cuttack Medical", "Cuttack", "PROD002", "Product B", 50, 2500.00, "April", 2026),
            ("Nucleus", "NUC", "ORCTK05", "Cuttack Medical", "Cuttack", "PROD003", "Product C", 75, 3750.00, "April", 2026),
            ("Nucleus", "NUC", "ORCTK06", "Cuttack Pharma", "Cuttack", "PROD001", "Product A", 80, 4000.00, "April", 2026),
            
            # GLA (Gladius) - Kolkata
            ("Gladius", "GLA", "WBJLP01", "Kolkata Medical", "Kolkata", "PROD001", "Product A", 120, 6000.00, "April", 2026),
            ("Gladius", "GLA", "WBJLP01", "Kolkata Medical", "Kolkata", "PROD004", "Product D", 60, 3000.00, "April", 2026),
            ("Gladius", "GLA", "WBSLG01", "Siliguri Pharma", "Siliguri", "PROD002", "Product B", 90, 4500.00, "April", 2026),
            
            # MAX - Bhubaneswar
            ("Max", "MAX", "ORBBS01", "BBS Medical", "Bhubaneswar", "PROD001", "Product A", 200, 10000.00, "April", 2026),
            ("Max", "MAX", "ORBBS01", "BBS Medical", "Bhubaneswar", "PROD003", "Product C", 150, 7500.00, "April", 2026),
            ("Max", "MAX", "ORPUR01", "Puri Pharma", "Puri", "PROD002", "Product B", 45, 2250.00, "April", 2026),
            
            # STI (Stimules) - Vijayawada
            ("Stimules", "STI", "APVJW02", "Vijayawada Medical", "Vijayawada", "PROD001", "Product A", 110, 5500.00, "April", 2026),
            ("Stimules", "STI", "APGNT01", "Guntur Pharma", "Guntur", "PROD005", "Product E", 70, 3500.00, "April", 2026),
            
            # IMP - Mumbai/Patna
            ("Imp", "IMP", "BHPTN09", "Patna Medical", "Patna", "PROD001", "Product A", 95, 4750.00, "April", 2026),
            ("Imp", "IMP", "MHPNE04", "Pune Pharma", "Pune", "PROD003", "Product C", 85, 4250.00, "April", 2026),
        ]
        
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.executemany("""
            INSERT OR IGNORE INTO stocklist_data 
            (division, division_code, stocklist_code, stocklist_name, city, product_code, product_name, quantity, amount, month, year)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, sample_records)
        
        conn.commit()
        logger.info(f"Inserted {len(sample_records)} sample records")
    
    def query_by_filename(self, file_name: str) -> Dict[str, Any]:
        """
        Query database using filename to extract division and stocklist code.
        
        Args:
            file_name: Name of the file to parse
            
        Returns:
            Dictionary with query results and metadata
        """
        # Parse filename
        parsed = parse_filename(file_name)
        
        if not parsed["is_valid"]:
            return {
                "success": False,
                "error": "Could not parse division and stocklist code from filename",
                "parsed_data": parsed,
                "records": []
            }
        
        division_name = parsed["division_name"]
        stocklist_code = parsed["stocklist_code"]
        
        # Query database
        records = self.query_by_division_and_stocklist(division_name, stocklist_code)
        
        return {
            "success": True,
            "parsed_data": parsed,
            "records": records,
            "record_count": len(records)
        }
    
    def query_by_division_and_stocklist(
        self, 
        division: str, 
        stocklist_code: str,
        month: Optional[str] = None,
        year: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Query records by division and stocklist code.
        
        Args:
            division: Division name (e.g., "Nucleus")
            stocklist_code: Stocklist code (e.g., "ORCTK05")
            month: Optional month filter
            year: Optional year filter
            
        Returns:
            List of matching records as dictionaries
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT * FROM stocklist_data 
            WHERE division = ? AND stocklist_code = ?
        """
        params = [division, stocklist_code]
        
        if month:
            query += " AND month = ?"
            params.append(month)
        
        if year:
            query += " AND year = ?"
            params.append(year)
        
        query += " ORDER BY product_code"
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        
        # Convert rows to dictionaries
        records = []
        for row in rows:
            record = dict(row)
            # Convert timestamp to string
            if record.get('created_at'):
                record['created_at'] = str(record['created_at'])
            records.append(record)
        
        return records
    
    def get_all_divisions(self) -> List[str]:
        """
        Get list of all unique divisions.
        
        Returns:
            List of division names
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT DISTINCT division FROM stocklist_data ORDER BY division")
        rows = cursor.fetchall()
        
        return [row[0] for row in rows]
    
    def compare_stocklist_data(self, file_data: Dict[str, Any], division: str, stocklist_code: str) -> Dict[str, Any]:
        """
        Compares extracted stocklist data from a file with master data from the database.

        Args:
            file_data: Parsed JSON data from the extracted file.
            division: The division name to query master data.
            stocklist_code: The stocklist code to query master data.

        Returns:
            A dictionary containing comparison results, including matching percentage.
        """
        file_product_quantities = {}
        for table in file_data.get("tables", []):
            columns = table.get("columns", [])
            rows = table.get("rows", [])

            item_desc_idx = -1
            closing_qty_idx = -1

            if "ITEM DESCRIPTION" in columns:
                item_desc_idx = columns.index("ITEM DESCRIPTION")
            if "CLOSING QTY." in columns:
                closing_qty_idx = columns.index("CLOSING QTY.")
            
            if item_desc_idx == -1 or closing_qty_idx == -1:
                logger.warning(f"Skipping table '{table.get('table_name')}' due to missing 'ITEM DESCRIPTION' or 'CLOSING QTY.' columns.")
                continue

            for row in rows:
                if len(row) > max(item_desc_idx, closing_qty_idx):
                    item_description = row[item_desc_idx]
                    closing_qty_str = str(row[closing_qty_idx]).replace(',', '') # Remove commas for numeric conversion
                    try:
                        closing_qty = int(float(closing_qty_str)) # Handle cases like '10.00'
                    except ValueError:
                        closing_qty = 0 # Default to 0 if quantity is not a valid number or '-'
                    
                    if item_description and item_description.lower() != "total": # Exclude total row
                        file_product_quantities[item_description] = closing_qty
        
        # Query master data from database
        master_records = self.query_by_division_and_stocklist(division, stocklist_code)
        master_product_quantities = {record["product_name"]: record["quantity"] for record in master_records}

        comparison_results = []
        matching_items = 0
        
        for item_desc, file_qty in file_product_quantities.items():
            master_qty = master_product_quantities.get(item_desc, 0)
            
            is_match = (file_qty == master_qty)
            if is_match:
                matching_items += 1

            comparison_results.append({
                "item_description": item_desc,
                "file_closing_qty": file_qty,
                "master_closing_qty": master_qty,
                "is_match": is_match
            })
        
        total_items_in_file = len(file_product_quantities)
        matching_percentage = (matching_items / total_items_in_file * 100) if total_items_in_file > 0 else 0

        return {
            "success": True,
            "stocklist_code": stocklist_code,
            "division": division,
            "matching_percentage": matching_percentage,
            "total_items_in_file": total_items_in_file,
            "matching_items": matching_items,
            "comparison_details": comparison_results
        }
    
    def get_stocklists_by_division(self, division: str) -> List[str]:
        """
        Get list of stocklist codes for a division.
        
        Args:
            division: Division name
            
        Returns:
            List of stocklist codes
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute(
            "SELECT DISTINCT stocklist_code FROM stocklist_data WHERE division = ? ORDER BY stocklist_code",
            (division,)
        )
        rows = cursor.fetchall()
        
        return [row[0] for row in rows]
    
    def get_all_records(self) -> List[Dict[str, Any]]:
        """
        Get all records from the stocklist_data table.

        Returns:
            List of all records as dictionaries
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        query = "SELECT * FROM stocklist_data ORDER BY division, stocklist_code, product_name"
        cursor.execute(query)
        rows = cursor.fetchall()

        records = []
        for row in rows:
            record = dict(row)
            if record.get('created_at'):
                record['created_at'] = str(record['created_at'])
            records.append(record)
        
        return records

    def insert_record(self, record: Dict[str, Any]) -> bool:
        """
        Insert a single record into the database.
        
        Args:
            record: Dictionary with record data
            
        Returns:
            True if successful, False otherwise
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO stocklist_data 
                (division, division_code, stocklist_code, stocklist_name, city, 
                 product_code, product_name, quantity, amount, month, year)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                record.get('division'),
                record.get('division_code'),
                record.get('stocklist_code'),
                record.get('stocklist_name'),
                record.get('city'),
                record.get('product_code'),
                record.get('product_name'),
                record.get('quantity'),
                record.get('amount'),
                record.get('month'),
                record.get('year')
            ))
            
            conn.commit()
            return True
            
        except Exception as e:
            logger.error(f"Error inserting record: {e}")
            return False


# Singleton instance
_db_service: Optional[DatabaseService] = None


def get_database_service(db_path: Optional[str] = None) -> DatabaseService:
    """
    Get or create the database service singleton.
    
    Args:
        db_path: Optional path to database file
        
    Returns:
        DatabaseService instance
    """
    global _db_service
    if _db_service is None:
        _db_service = DatabaseService(db_path)
    return _db_service


def initialize_database(db_path: Optional[str] = None, sample_data: bool = True):
    """
    Initialize the database with tables and sample data.
    
    Args:
        db_path: Optional path to database file
        sample_data: Whether to insert sample data
    """
    service = get_database_service(db_path)
    service.initialize_database(sample_data)
