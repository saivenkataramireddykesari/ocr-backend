#!/usr/bin/env python
"""Test script for database service."""

import sys
sys.path.insert(0, '.')

from app.services.database_service import DatabaseService

print("Testing Database Service...")

# Initialize database with sample data
db = DatabaseService()
db.initialize_database(sample_data=True)

# Test query by filename
result = db.query_by_filename('NUC-CUTTACK-BM_ORCTK05_sales.jpg')
print('\nQuery Result:')
print('  Success:', result['success'])
print('  Parsed Data:', result['parsed_data'])
print('  Records Found:', result['record_count'])

if result['records']:
    print('\n  First Record:')
    for key, value in result['records'][0].items():
        print(f'    {key}: {value}')
else:
    print('\n  No records found')

print("\nTest completed!")
