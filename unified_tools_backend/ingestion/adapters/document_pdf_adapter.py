import io
import logging
from typing import Dict, Any
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from ingestion.upload_limits import BoundedText

logger = logging.getLogger(__name__)

class DocumentPdfAdapter:
    """PDF extraction adapter."""
    
    @staticmethod
    def extract(file_content: bytes, filename: str) -> Dict[str, Any]:
        """
        Extract text, page count, and metadata from PDF.
        """
        if not file_content:
            raise ValueError("Empty PDF file")
            
        try:
            reader = PdfReader(io.BytesIO(file_content))
            
            page_count = len(reader.pages)
            if page_count == 0:
                raise ValueError("PDF has no pages")
                
            with BoundedText() as buffer:
                for page in reader.pages:
                    extracted = page.extract_text()
                    if extracted:
                        if buffer.tell():
                            buffer.write("\n")
                        buffer.write(extracted)
                text = buffer.getvalue()
                    
            metadata = {}
            if reader.metadata:
                for k, v in reader.metadata.items():
                    if v is not None:
                        metadata[k.strip('/')] = str(v)
                    
            return {
                "format": "pdf",
                "filename": filename,
                "content": {
                    "text": text.strip(),
                    "page_count": page_count,
                    "metadata": metadata
                }
            }
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"Failed to parse PDF: {str(e)}")

    @staticmethod
    def extract_from_path(file_path: str, filename: str) -> Dict[str, Any]:
        """Extract PDF content directly from a filesystem path.

        This avoids loading the uploaded PDF into memory before parsing.
        """

        if not file_path:
            raise ValueError("File path is required")

        try:
            with open(file_path, "rb") as stored, BoundedText() as output:
                reader = PdfReader(stored)
                page_count = len(reader.pages)
                if not page_count:
                    raise ValueError("PDF has no pages")

                for page in reader.pages:
                    extracted = page.extract_text()
                    if extracted:
                        if output.tell():
                            output.write("\n")
                        output.write(extracted)
                text = output.getvalue()
                metadata = {str(key): str(value) for key, value in (reader.metadata or {}).items()}
        except PyPdfError as exc:
            raise ValueError("Failed to parse PDF") from exc

        return {
            "format": "pdf",
            "filename": filename,
            "content": {
                "text": text,
                "page_count": page_count,
                "metadata": metadata,
            },
        }
