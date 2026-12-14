import sys
import unittest
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.schemas.api import ScanExternalRequest, ScanExternalBatchRequest

class TestBatchScanSchemas(unittest.TestCase):
    def test_batch_request_schema(self):
        item1 = ScanExternalRequest(url="http://example.com/file1.pdf", filename="test1.pdf", document_id="doc_1")
        item2 = ScanExternalRequest(url="http://example.com/file2.pdf", filename="test2.pdf", document_id="doc_2")
        batch_req = ScanExternalBatchRequest(files=[item1, item2])

        self.assertEqual(len(batch_req.files), 2)
        self.assertEqual(batch_req.files[0].filename, "test1.pdf")
        self.assertEqual(batch_req.files[1].document_id, "doc_2")

if __name__ == "__main__":
    unittest.main()
