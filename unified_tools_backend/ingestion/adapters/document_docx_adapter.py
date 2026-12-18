import io
import logging
from typing import Dict, Any
from zipfile import ZipFile

from ingestion.upload_limits import BoundedText, DocumentLimitExceeded

logger = logging.getLogger(__name__)

class DocumentDocxAdapter:
    """DOCX extraction adapter."""
    
    @staticmethod
    def extract(file_content: bytes, filename: str) -> Dict[str, Any]:
        if not file_content:
            raise ValueError("Empty DOCX file")
        return DocumentDocxAdapter._extract(io.BytesIO(file_content), filename)

    @staticmethod
    def extract_from_path(file_path: str, filename: str) -> Dict[str, Any]:
        with open(file_path, "rb") as stored:
            return DocumentDocxAdapter._extract(stored, filename)

    @staticmethod
    def _extract(stored, filename: str) -> Dict[str, Any]:
        import docx

        try:
            with ZipFile(stored) as archive:
                if sum(member.file_size for member in archive.infolist()) > 8 * 1024 * 1024:
                    raise DocumentLimitExceeded("Expanded DOCX exceeds 8 MiB")
            stored.seek(0)
            doc = docx.Document(stored)

            with BoundedText() as extracted:
                for paragraph in doc.paragraphs:
                    text = paragraph.text.strip()
                    if text:
                        extracted.write(text)
                        extracted.write("\n")
                for table in doc.tables:
                    for row in table.rows:
                        row_data = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                        if row_data:
                            extracted.write(" | ".join(row_data))
                            extracted.write("\n")
                text = extracted.getvalue().strip()
            
            # Extract basic metadata
            metadata = {}
            if doc.core_properties:
                props = doc.core_properties
                if getattr(props, "title", None): metadata["title"] = props.title
                if getattr(props, "author", None): metadata["author"] = props.author
                if getattr(props, "subject", None): metadata["subject"] = props.subject
                if getattr(props, "created", None): metadata["created"] = str(props.created)
                if getattr(props, "modified", None): metadata["modified"] = str(props.modified)
                    
            return {
                "format": "docx",
                "filename": filename,
                "content": {
                    "text": text.strip(),
                    "metadata": metadata
                }
            }
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"Failed to parse DOCX: {str(e)}")
