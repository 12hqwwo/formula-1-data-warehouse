"""One-shot setup: create the schema, load the CSV files and index the documents.

Run with: python -m f1_agent.bootstrap
Needs ADMIN_DSN and READER_PASSWORD. Safe to run again.
"""

import logging
import sys
from pathlib import Path

import psycopg

from f1_agent.config import get_settings
from f1_agent.etl.load import apply_schema, load_all
from f1_agent.rag.store import Embedder, index_docs

# Found relative to the source tree, like sql/: needs a checkout or an editable install.
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
KNOWLEDGE_DIR = ROOT / "docs" / "knowledge"

logger = logging.getLogger(__name__)


def main() -> int:
    """Run the setup and return the process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_settings()
    if not settings.admin_dsn:
        logger.error("ADMIN_DSN is not set")
        return 1
    if settings.reader_password is None:
        logger.error("READER_PASSWORD is not set")
        return 1
    try:
        conn = psycopg.connect(settings.admin_dsn, autocommit=True, connect_timeout=10)
    except psycopg.ProgrammingError:
        # The message would quote the connection string, password included.
        logger.error("ADMIN_DSN is not a valid connection string")
        return 1
    except psycopg.Error as error:
        logger.error("cannot connect: %s: %s", type(error).__name__, error)
        return 1
    try:
        with conn:
            apply_schema(conn, settings.reader_password.get_secret_value())
            logger.info("schema is ready")
            rows = load_all(conn, DATA_DIR)
            logger.info("loaded %d rows into %d tables", sum(rows.values()), len(rows))
            chunks = index_docs(conn, KNOWLEDGE_DIR, Embedder())
            logger.info("indexed %d document chunks", chunks)
    except Exception as error:
        logger.error("setup failed: %s: %s", type(error).__name__, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
