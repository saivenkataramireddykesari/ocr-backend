from pathlib import Path
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Float, text, UniqueConstraint, inspect
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import OperationalError
import logging
from .config import get_settings, get_backend_path

logger = logging.getLogger(__name__)

# Base class for declarative models
Base = declarative_base()

class ExtractedData(Base):
    __tablename__ = "extracted_data"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(String(255), unique=True, index=True, nullable=True)
    file_name = Column(String(255), index=True)
    division = Column(String(255), nullable=True)
    division_code = Column(String(255), nullable=True)
    stocklist_code = Column(String(255), nullable=True)
    territory = Column(String(255), nullable=True)
    region = Column(String(255), nullable=True)
    store_name = Column(String(255), nullable=True)
    status = Column(String(50), nullable=True, default="New")
    extracted_text = Column(Text)

    def __repr__(self):
        return f"<ExtractedData(id={self.id}, doc_id='{self.document_id}', file_name='{self.file_name}')>"



class CompanyClosingColumn(Base):
    """Stores the user-selected closing column for each company (stocklist_code).
    This preference is persistent and applies to all monthly files from that company."""
    __tablename__ = "company_closing_column"

    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String(255), nullable=False, index=True)
    stocklist_code = Column(String(255), nullable=True, index=True)
    closing_column = Column(String(255), nullable=False)

    __table_args__ = (
        UniqueConstraint('company_name', name='uq_company_closing_column'),
    )

    def __repr__(self):
        return f"<CompanyClosingColumn(company='{self.company_name}', column='{self.closing_column}')>"


class StoreColumnMapping(Base):
    """Stores the user-selected column mapping for reconciliation per store (stocklist_code)."""
    __tablename__ = "store_column_mapping"

    id = Column(Integer, primary_key=True, index=True)
    stocklist_code = Column(String(255), nullable=False, index=True, unique=True)
    extracted_column = Column(String(255), nullable=False)
    db_column = Column(String(255), nullable=False)
    extracted_product_column = Column(String(255), nullable=True)
    database_product_column = Column(String(255), nullable=True)

    def __repr__(self):
        return f"<StoreColumnMapping(stocklist='{self.stocklist_code}', ext='{self.extracted_column}', db='{self.db_column}')>"


class DocumentMapping(Base):
    """
    Persistent multi-column document mapping.
    Stores JSON mapping_config so the frontend can restore the full
    column + row-key mapping for any file of the same document type.
    This is the NEW mapping table — store_column_mapping is untouched.
    """
    __tablename__ = "document_mappings"

    id = Column(Integer, primary_key=True, index=True)
    mapping_name = Column(String(255), nullable=False)
    mapping_key = Column(String(255), nullable=True, index=True) # Reusable key: DIVISION|STOCKIST_CODE|DOC_TYPE|EXT
    document_type = Column(String(255), nullable=True, index=True)
    document_pattern = Column(String(500), nullable=True)      # filename glob for future auto-match
    fingerprint = Column(String(500), nullable=True)           # reserved for future fingerprint matching
    source_table_identifier = Column(String(255), nullable=True)  # e.g. "table_1"
    row_key_source = Column(String(255), nullable=False)       # source column name used as row key
    row_key_database = Column(String(255), nullable=False)     # database column name used as row key
    mapping_config = Column(Text, nullable=False)              # JSON: {"columns": [...]}
    status = Column(String(50), default="active", nullable=False)
    version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<DocumentMapping(id={self.id}, name='{self.mapping_name}', key='{self.mapping_key}', status='{self.status}')>"


class ProcessingHistory(Base):
    """
    Stores processing history for each uploaded/scanned file instance.
    """
    __tablename__ = "processing_history"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(String(255), index=True, nullable=True)
    file_name = Column(String(255), index=True, nullable=False)
    division = Column(String(255), nullable=True)
    stocklist_code = Column(String(255), nullable=True, index=True)
    mapping_version = Column(Integer, default=1, nullable=False)
    processed_date = Column(DateTime, default=datetime.utcnow, nullable=False)
    matched_count = Column(Integer, default=0, nullable=False)
    mismatched_count = Column(Integer, default=0, nullable=False)
    rows_not_found = Column(Integer, default=0, nullable=False)
    match_percentage = Column(Float, default=0.0, nullable=False)
    status = Column(String(50), nullable=False)
    columns_mapped = Column(Text, nullable=True)
    summary_text = Column(Text, nullable=True)

    def __repr__(self):
        return f"<ProcessingHistory(id={self.id}, doc_id='{self.document_id}', file_name='{self.file_name}', match_pct={self.match_percentage}%)>"


class ReconciledData(Base):
    """
    Stores the final reconciled/mapped data between the uploaded file and the database.
    """
    __tablename__ = "reconciled_data"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(String(255), index=True, nullable=True)
    file_name = Column(String(255), index=True, nullable=False)
    division = Column(String(255), nullable=True)
    stocklist_code = Column(String(255), nullable=True, index=True)
    product_name = Column(String(500), nullable=True)
    extracted_value = Column(String(255), nullable=True)
    database_value = Column(String(255), nullable=True)
    status = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<ReconciledData(id={self.id}, doc_id='{self.document_id}', file_name='{self.file_name}', product='{self.product_name}')>"

# Database engine and session
engine = None
SessionLocal = None

def get_mysql_connection_string():
    settings = get_settings()
    return f"mysql+pymysql://{settings.MYSQL_USER}:{settings.MYSQL_PASSWORD}@{settings.MYSQL_HOST}:{settings.MYSQL_PORT}/{settings.MYSQL_DB}"


def _sync_table_columns(engine):
    """
    Inspect database tables and alter them if columns defined in models are missing.
    SQLAlchemy's create_all() does not add missing columns to existing tables.
    """
    try:
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        
        if "extracted_data" in tables:
            columns_in_db = {col["name"].lower() for col in inspector.get_columns("extracted_data")}
            expected_columns = {
                "document_id": "VARCHAR(255)",
                "division": "VARCHAR(255)",
                "division_code": "VARCHAR(255)",
                "stocklist_code": "VARCHAR(255)",
                "territory": "VARCHAR(255)",
                "region": "VARCHAR(255)",
                "store_name": "VARCHAR(255)",
                "status": "VARCHAR(50)",
                "extracted_text": "LONGTEXT" if "mysql" in str(engine.url) else "TEXT",
            }
            
            with engine.begin() as conn:
                for col_name, col_type in expected_columns.items():
                    if col_name.lower() not in columns_in_db:
                        logger.info(f"Adding missing column '{col_name}' to 'extracted_data' table...")
                        try:
                            conn.execute(text(f"ALTER TABLE extracted_data ADD COLUMN {col_name} {col_type} NULL"))
                            logger.info(f"Successfully added column '{col_name}'.")
                        except Exception as alter_err:
                            logger.error(f"Failed to add column '{col_name}': {alter_err}")

        if "company_closing_column" in tables:
            columns_in_db = {col["name"].lower() for col in inspector.get_columns("company_closing_column")}
            expected_columns = {
                "company_name": "VARCHAR(255)",
                "stocklist_code": "VARCHAR(255)",
                "closing_column": "VARCHAR(255)",
            }
            with engine.begin() as conn:
                for col_name, col_type in expected_columns.items():
                    if col_name.lower() not in columns_in_db:
                        logger.info(f"Adding missing column '{col_name}' to 'company_closing_column' table...")
                        try:
                            conn.execute(text(f"ALTER TABLE company_closing_column ADD COLUMN {col_name} {col_type} NULL"))
                            logger.info(f"Successfully added column '{col_name}'.")
                        except Exception as alter_err:
                            logger.error(f"Failed to add column '{col_name}': {alter_err}")

        if "store_column_mapping" in tables:
            columns_in_db = {col["name"].lower() for col in inspector.get_columns("store_column_mapping")}
            expected_columns = {
                "stocklist_code": "VARCHAR(255)",
                "extracted_column": "VARCHAR(255)",
                "db_column": "VARCHAR(255)",
                "extracted_product_column": "VARCHAR(255)",
                "database_product_column": "VARCHAR(255)",
            }
            with engine.begin() as conn:
                for col_name, col_type in expected_columns.items():
                    if col_name.lower() not in columns_in_db:
                        logger.info(f"Adding missing column '{col_name}' to 'store_column_mapping' table...")
                        try:
                            conn.execute(text(f"ALTER TABLE store_column_mapping ADD COLUMN {col_name} {col_type} NULL"))
                            logger.info(f"Successfully added column '{col_name}'.")
                        except Exception as alter_err:
                            logger.error(f"Failed to add column '{col_name}': {alter_err}")
        # ── document_mappings ──────────────────────────────────────────────
        if "document_mappings" in tables:
            columns_in_db = {col["name"].lower() for col in inspector.get_columns("document_mappings")}
            expected_columns = {
                "mapping_name": "VARCHAR(255)",
                "mapping_key": "VARCHAR(255)",
                "document_type": "VARCHAR(255)",
                "document_pattern": "VARCHAR(500)",
                "fingerprint": "VARCHAR(500)",
                "source_table_identifier": "VARCHAR(255)",
                "row_key_source": "VARCHAR(255)",
                "row_key_database": "VARCHAR(255)",
                "mapping_config": "LONGTEXT" if "mysql" in str(engine.url) else "TEXT",
                "status": "VARCHAR(50)",
                "version": "INT",
                "created_at": "DATETIME",
                "updated_at": "DATETIME",
            }
            with engine.begin() as conn:
                for col_name, col_type in expected_columns.items():
                    if col_name.lower() not in columns_in_db:
                        logger.info(f"Adding missing column '{col_name}' to 'document_mappings' table...")
                        try:
                            conn.execute(text(f"ALTER TABLE document_mappings ADD COLUMN {col_name} {col_type} NULL"))
                            logger.info(f"Successfully added column '{col_name}'.")
                        except Exception as alter_err:
                            logger.error(f"Failed to add column '{col_name}': {alter_err}")

        # ── reconciled_data ────────────────────────────────────────────────
        if "reconciled_data" in tables:
            columns_in_db = {col["name"].lower() for col in inspector.get_columns("reconciled_data")}
            expected_columns = {
                "document_id": "VARCHAR(255)",
                "file_name": "VARCHAR(255)",
                "division": "VARCHAR(255)",
                "stocklist_code": "VARCHAR(255)",
                "product_name": "VARCHAR(500)",
                "extracted_value": "VARCHAR(255)",
                "database_value": "VARCHAR(255)",
                "status": "VARCHAR(50)",
                "created_at": "DATETIME",
            }
            with engine.begin() as conn:
                for col_name, col_type in expected_columns.items():
                    if col_name.lower() not in columns_in_db:
                        logger.info(f"Adding missing column '{col_name}' to 'reconciled_data' table...")
                        try:
                            conn.execute(text(f"ALTER TABLE reconciled_data ADD COLUMN {col_name} {col_type} NULL"))
                            logger.info(f"Successfully added column '{col_name}'.")
                        except Exception as alter_err:
                            logger.error(f"Failed to add column '{col_name}': {alter_err}")

        # ── processing_history ──────────────────────────────────────────────
        if "processing_history" in tables:
            columns_in_db = {col["name"].lower() for col in inspector.get_columns("processing_history")}
            expected_columns = {
                "document_id": "VARCHAR(255)",
                "file_name": "VARCHAR(255)",
                "division": "VARCHAR(255)",
                "stocklist_code": "VARCHAR(255)",
                "mapping_version": "INT",
                "processed_date": "DATETIME",
                "matched_count": "INT",
                "mismatched_count": "INT",
                "rows_not_found": "INT",
                "match_percentage": "FLOAT",
                "status": "VARCHAR(50)",
                "columns_mapped": "LONGTEXT" if "mysql" in str(engine.url) else "TEXT",
                "summary_text": "LONGTEXT" if "mysql" in str(engine.url) else "TEXT",
            }
            with engine.begin() as conn:
                for col_name, col_type in expected_columns.items():
                    if col_name.lower() not in columns_in_db:
                        logger.info(f"Adding missing column '{col_name}' to 'processing_history' table...")
                        try:
                            conn.execute(text(f"ALTER TABLE processing_history ADD COLUMN {col_name} {col_type} NULL"))
                            logger.info(f"Successfully added column '{col_name}'.")
                        except Exception as alter_err:
                            logger.error(f"Failed to add column '{col_name}': {alter_err}")

    except Exception as e:
        logger.error(f"Error syncing table columns: {e}")

def _init_sqlite_fallback():
    """Initialize a local SQLite database as fallback when MySQL is unavailable."""
    global engine, SessionLocal
    data_dir = get_backend_path() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    sqlite_path = data_dir / "extracted.db"
    engine = create_engine(f"sqlite:///{sqlite_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    _sync_table_columns(engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    logger.info(f"SQLite fallback database initialized at {sqlite_path}")

def init_db():
    global engine, SessionLocal
    settings = get_settings()
    mysql_url = get_mysql_connection_string()

    try:
        logger.info(f"Connecting to MySQL database '{settings.MYSQL_DB}' at {settings.MYSQL_HOST}:{settings.MYSQL_PORT}")
        engine = create_engine(mysql_url, pool_recycle=3600, pool_pre_ping=True)
        with engine.connect() as connection:
            db_name_res = connection.execute(text("SELECT DATABASE()")).scalar()
            hostname_res = connection.execute(text("SELECT @@hostname")).scalar()
            logger.info(f"Connected to MySQL DB: {db_name_res} on Host: {hostname_res}")
        Base.metadata.create_all(bind=engine)
        _sync_table_columns(engine)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        logger.info("MySQL database initialized and tables created/checked.")
    except Exception as e:
        logger.error(f"Failed to connect to MySQL database: {e}", exc_info=True)
        raise RuntimeError(f"Database Connection Error: Failed to connect to MySQL database '{settings.MYSQL_DB}' at {settings.MYSQL_HOST}:{settings.MYSQL_PORT}. Detail: {str(e)}")

def get_db():
    if SessionLocal is None:
        raise RuntimeError("Database not initialized. Check database connection settings.")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
