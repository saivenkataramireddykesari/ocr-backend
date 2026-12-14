import sys
import re

file_path = 'd:/test/backend/app/routes/api.py'
with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

start_marker = 'from ..schemas.store_mapping import StoreMappingCompareRequest, StoreMappingApplyRequest'
end_marker = 'except Exception as e:\n        logger.error(f"Error applying store mapping: {e}")\n        raise HTTPException(status_code=500, detail=str(e))'

new_content = """from ..schemas.store_mapping import StoreMappingCompareRequest, StoreMappingApplyRequest
import difflib
import re

def normalize_product_name(value):
    if not isinstance(value, str):
        return ""
    v = value.upper()
    v = re.sub(r'[.\\-,_]', ' ', v)
    v = re.sub(r'\\s+', ' ', v).strip()
    return v

def normalize_comparison_value(value):
    if value in (None, "", "-", "NaN", "null", "None"):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        v = value.strip().replace(',', '')
        if v in ("", "-", "NaN", "null", "None"):
            return None
        match = re.search(r'-?\d+(?:\.\d+)?', v)
        if match:
            return float(match.group())
        else:
            return None
    return None

@router.get("/store-column-mapping/{stocklist_code}")
async def get_store_column_mapping(stocklist_code: str, db: Session = Depends(get_db)):
    try:
        record = db.query(StoreColumnMapping).filter(
            StoreColumnMapping.stocklist_code == stocklist_code
        ).first()
        if not record:
            return {"success": False, "mapping": None}
        return {
            "success": True,
            "mapping": {
                "stocklist_code": record.stocklist_code,
                "extracted_column": record.extracted_column,
                "db_column": record.db_column
            }
        }
    except Exception as e:
        logger.error(f"Error getting store mapping for {stocklist_code}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/store-column-mapping/compare")
async def compare_store_mapping(request: StoreMappingCompareRequest, db: Session = Depends(get_db)):
    try:
        db_extracted = db.query(ExtractedData).filter(ExtractedData.file_name == request.filename).first()
        if not db_extracted or not db_extracted.extracted_text:
            raise HTTPException(status_code=404, detail="Extracted data not found")
        
        file_content = json.loads(db_extracted.extracted_text)
        tables = file_content.get("tables", [])
        if not tables or request.table_index >= len(tables):
            raise HTTPException(status_code=404, detail="Table not found")
            
        table = tables[request.table_index]
        columns = table.get("columns", [])
        rows = table.get("rows", [])
        
        if request.extracted_column not in columns:
            raise HTTPException(status_code=400, detail=f"Column {request.extracted_column} not found in file")
            
        ext_col_idx = columns.index(request.extracted_column)
        
        # Identify Product Column in Extracted File
        ext_product_col_idx = -1
        possible_prod_cols = ["PRODUCT DESCRIPTION", "ITEM DESCRIPTION", "PRODUCT NAME", "PRODUCT", "ITEM NAME", "BRAND NAME"]
        for pc in possible_prod_cols:
            if pc in columns:
                ext_product_col_idx = columns.index(pc)
                break
        if ext_product_col_idx == -1:
            for i, col in enumerate(columns):
                if any(pc in col.upper() for pc in possible_prod_cols):
                    ext_product_col_idx = i
                    break
        if ext_product_col_idx == -1:
            ext_product_col_idx = 0
            
        parsed_name_data = parse_filename(request.filename)
        stocklist_code = parsed_name_data.get("stocklist_code", request.filename.strip().upper())
        division_name = parsed_name_data.get("division_name", "")
        
        # Get DB records for stocklist_code AND division
        bind_url = str(db.get_bind().url)
        inspector = inspect(db.get_bind())
        db_tables = inspector.get_table_names()
        target_table = None
        for t in ["april_secondarysales_extract", "secondary_sales", "stocklist_data"]:
            if t in db_tables:
                target_table = t
                break
                
        db_records = []
        if target_table:
            stocklist_col = 'stocklist_code' if target_table == 'stocklist_data' else 'Stockist_code'
            div_col = 'division' if target_table == 'stocklist_data' else 'Division_name'
            
            sql = text(f"SELECT * FROM `{target_table}` WHERE UPPER({stocklist_col}) = :code AND UPPER({div_col}) = :div")
            res = db.execute(sql, {"code": stocklist_code.upper(), "div": division_name.upper()}).mappings().all()
            for r in res:
                clean_row = {str(k).replace("\\ufeff", "").strip(): v for k, v in r.items()}
                db_records.append(clean_row)
        
        # Build map of normalized DB products to DB records
        db_product_col = 'product_name' if target_table == 'stocklist_data' else 'Product_name'
        if target_table == 'stocklist_data':
            id_col = 'id'
        else:
            id_col = 'Sales_details_id'
            
        unmatched_db_records = {}
        for rec in db_records:
            prod_name = str(rec.get(db_product_col, "")).strip()
            norm_name = normalize_product_name(prod_name)
            unmatched_db_records[norm_name] = {
                "id": rec.get(id_col) or rec.get("id") or rec.get("Id"),
                "product_name": prod_name,
                "value": rec.get(request.db_column)
            }
            
        try:
            from rapidfuzz import fuzz, process
            use_rapidfuzz = True
        except ImportError:
            use_rapidfuzz = False
            
        comparisons = []
        matched_count = 0
        mismatched_count = 0
        product_not_found_count = 0
        
        # Match Extracted rows
        for row in rows:
            if ext_product_col_idx >= len(row):
                continue
            ext_prod = str(row[ext_product_col_idx]).strip()
            if not ext_prod or ext_prod.lower() == "total":
                continue
                
            norm_ext_prod = normalize_product_name(ext_prod)
            ext_val_raw = row[ext_col_idx] if ext_col_idx < len(row) else None
            ext_val = normalize_comparison_value(ext_val_raw)
            
            best_match_norm = None
            match_score = 0
            
            # Exact match
            if norm_ext_prod in unmatched_db_records:
                best_match_norm = norm_ext_prod
                match_score = 100
            elif use_rapidfuzz and unmatched_db_records:
                choices = list(unmatched_db_records.keys())
                result = process.extractOne(norm_ext_prod, choices, scorer=fuzz.ratio)
                if result and result[1] >= 85:
                    best_match_norm = result[0]
                    match_score = result[1]
            elif unmatched_db_records:
                choices = list(unmatched_db_records.keys())
                closest = difflib.get_close_matches(norm_ext_prod, choices, n=1, cutoff=0.85)
                if closest:
                    best_match_norm = closest[0]
                    match_score = 85
                    
            if best_match_norm:
                db_rec = unmatched_db_records.pop(best_match_norm)
                db_val = normalize_comparison_value(db_rec["value"])
                
                status = ""
                edit_proposed = False
                
                if ext_val is None:
                    status = "Empty Value"
                elif db_val == ext_val:
                    status = "Matched"
                    matched_count += 1
                else:
                    status = "Mismatched"
                    edit_proposed = True
                    mismatched_count += 1
                    
                comparisons.append({
                    "database_record_id": db_rec["id"],
                    "database_product": db_rec["product_name"],
                    "extracted_product": ext_prod,
                    "product_match_score": match_score,
                    "database_column": request.db_column,
                    "extracted_column": request.extracted_column,
                    "database_value": db_rec["value"],
                    "extracted_value": ext_val_raw,
                    "status": status,
                    "edit_proposed": edit_proposed
                })
            else:
                product_not_found_count += 1
                comparisons.append({
                    "database_record_id": None,
                    "database_product": None,
                    "extracted_product": ext_prod,
                    "product_match_score": 0,
                    "database_column": request.db_column,
                    "extracted_column": request.extracted_column,
                    "database_value": None,
                    "extracted_value": ext_val_raw,
                    "status": "Product Not Found in Database",
                    "edit_proposed": False
                })
                
        # Remaining DB records
        for norm_prod, db_rec in unmatched_db_records.items():
            comparisons.append({
                "database_record_id": db_rec["id"],
                "database_product": db_rec["product_name"],
                "extracted_product": None,
                "product_match_score": 0,
                "database_column": request.db_column,
                "extracted_column": request.extracted_column,
                "database_value": db_rec["value"],
                "extracted_value": None,
                "status": "Not Found in Extracted",
                "edit_proposed": False
            })
            
        total_comparable = matched_count + mismatched_count
        matching_percentage = (matched_count / total_comparable * 100) if total_comparable > 0 else 0
        
        return {
            "success": True,
            "summary": {
                "matched": matched_count,
                "mismatched": mismatched_count,
                "product_not_found": product_not_found_count,
                "matching_percentage": matching_percentage
            },
            "comparisons": comparisons
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in compare_store_mapping: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/store-column-mapping/apply")
async def apply_store_mapping(request: StoreMappingApplyRequest, db: Session = Depends(get_db)):
    try:
        # Save mapping
        mapping = db.query(StoreColumnMapping).filter(
            StoreColumnMapping.stocklist_code == request.stocklist_code
        ).first()
        
        if mapping:
            mapping.extracted_column = request.extracted_column
            mapping.db_column = request.db_column
        else:
            mapping = StoreColumnMapping(
                stocklist_code=request.stocklist_code,
                extracted_column=request.extracted_column,
                db_column=request.db_column
            )
            db.add(mapping)
        db.commit()
        
        # Apply edits
        inspector = inspect(db.get_bind())
        db_tables = inspector.get_table_names()
        target_table = None
        for t in ["april_secondarysales_extract", "secondary_sales", "stocklist_data"]:
            if t in db_tables:
                target_table = t
                break
                
        if not target_table:
            raise HTTPException(status_code=500, detail="Database table not found to apply edits")
            
        applied_count = 0
        if request.edits:
            for edit in request.edits:
                if edit.db_record_id:
                    # primary key update
                    id_col = 'id' if target_table == 'stocklist_data' else 'Sales_details_id'
                    sql = text(f"UPDATE `{target_table}` SET `{request.db_column}` = :new_val WHERE {id_col} = :id OR id = :id")
                    db.execute(sql, {"new_val": edit.new_extracted_value, "id": edit.db_record_id})
                else:
                    stocklist_col = 'stocklist_code' if target_table == 'stocklist_data' else 'Stockist_code'
                    sql = text(f"UPDATE `{target_table}` SET `{request.db_column}` = :new_val WHERE UPPER({stocklist_col}) = :code AND `{request.db_column}` = :old_val")
                    db.execute(sql, {"new_val": edit.new_extracted_value, "code": request.stocklist_code.upper(), "old_val": edit.original_db_value})
                applied_count += 1
            db.commit()
            
        return {
            "success": True,
            "message": f"Saved mapping and applied {applied_count} edits."
        }
    except Exception as e:
        logger.error(f"Error applying store mapping: {e}")
        raise HTTPException(status_code=500, detail=str(e))"""

start_idx = content.find(start_marker)
end_idx = content.find(end_marker) + len(end_marker)

if start_idx != -1 and end_idx != -1:
    new_file_content = content[:start_idx] + new_content + content[end_idx:]
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(new_file_content)
    print('Successfully patched api.py')
else:
    print('Failed to find markers')
    print('start_idx:', start_idx)
    print('end_idx:', end_idx)
