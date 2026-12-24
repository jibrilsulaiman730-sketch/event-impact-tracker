"""Database Smart Money untuk uji disimpan di folder sementara, bukan di smart-money-web/data/."""
import os
import tempfile

os.environ.setdefault("SMW_DATA_DIR", tempfile.mkdtemp(prefix="smw-test-"))
