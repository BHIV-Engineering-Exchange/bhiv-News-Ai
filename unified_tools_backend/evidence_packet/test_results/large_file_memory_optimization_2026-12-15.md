# Samachar document upload memory verification

**15 December 2026 IST · Local evidence for bounded synchronous ingestion**

The public `POST /api/ingest` contract includes the extracted document and intelligence result in the response. It now accepts documents up to 1 MiB and returns HTTP 413 above the supported limit. This report verifies the capped path. Successful processing of 10–100 MiB documents and a staging memory budget are open requirements.

## Root cause and changes

| Stage | Prior behavior | Behavior in this branch |
| --- | --- | --- |
| HTTP multipart | FastAPI parsed the form before the application's file limit was applied. | Enforces the file limit plus 64 KiB of multipart overhead at the route. Known oversize bodies reject before parsing. Streamed bodies are counted as they arrive. Two in-flight upload handlers per worker are admitted; excess handlers receive HTTP 503. |
| Application spool | Chunked SHA-256 and disk storage before adapter invocation, with an upload limit intended for much larger files. | Defaults to 256 KiB chunks, hashes every accepted byte, and applies the lesser of `MAX_UPLOAD_SIZE_BYTES` and 1 MiB. `SAMACHAR_UPLOAD_TEMP_DIR` can point to a private service-owned directory. Files close and unlink after success, failure or cancellation. |
| TXT, Markdown | Reassembled the entire upload in a growing buffer and copied it again before decoding. | Reads the bounded file once. Preserves UTF-8 and line endings, and rejects invalid UTF-8. |
| JSON, CSV | Reassembled input, then parsed and rendered complete structures without a normalized-text budget. | Parses within the 1 MiB input cap and limits rendered text to 1,048,576 characters. The response still contains the complete accepted data structures. Malformed input is rejected without returning the content in the parser error. |
| DOCX, PDF | DOCX used a byte-buffer fallback. The PDF reader was passed a filename and extracted pages into a list. | DOCX uses the spooled path and limits ZIP expansion to 8 MiB. PDF gets an open seekable handle and caps collected extracted text. pypdf still materializes internal structures and page streams. A hard parser-memory ceiling for compressed PDFs requires isolation and a deployment memory limit. |
| NLP, persistence and response | NLP chunks existed for very large strings, while complete input and result materialization remained. | Upload NLP batches start above 50,000 characters. Full response shape, raw file hash, trace and lineage fields are retained. The public upload path remains separate from authenticated Guptachar intake. |

## Measurements

Windows, Python 3.11.9, a single loopback Uvicorn worker, a warmed spaCy English model, real NLP, local storage and a synthetic Bucket dependency. `tests/benchmark_document_ingest.py` generates repeatable input files. It samples server-process RSS and application upload-directory size every 10 ms. The temporary-disk figures cover the application's named spool directory. Starlette's anonymous multipart spool and durable output storage are outside that figure. The RSS readings are per-worker observations under the stated workload, with no deployment SLA implied.

| Input and concurrency | HTTP | Initial / peak RSS (MiB) | Elapsed (s) | Response bytes | Peak application spool bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 MiB, one request | 200 | 771.84 / 1575.38 | 57.643 | 3,234,614 | 1,048,576 |
| 10 MiB, one request | 413 | 795.63 / 795.63 | 0.201 | 52 | 0 |
| 50 MiB, one request | 413 | 795.63 / 795.63 | 0.253 | 52 | 0 |
| 100 MiB, one request | 413 | 795.63 / 795.63 | 0.297 | 52 | 0 |
| 256 KiB each, two simultaneous requests | 200 / 200 | 795.63 / 1394.25 | 18.715 | 1,139,118 / 1,139,119 | 262,144 |

Every successful response matched the uploaded byte count and SHA-256. The application spool was empty after each case. The three oversize requests demonstrate bounded rejection, while the accepted requests demonstrate the cost of full NLP and the existing response contract. A 250 MiB test was unnecessary for the known-length rejection threshold and was omitted.

## Verification and release handoff

- The [backend CI suite](../../../.github/workflows/ci.yml) plus `tests/test_cyber_kavach_and_durability.py` passed 86 tests with one skipped live Kavach check because its companion checkout was unavailable. Three root query-contract tests and the query validator also passed. The upload tests cover UTF-8 across byte boundaries, CSV records, Markdown, JSON, DOCX metadata, empty and malformed data, chunked oversize requests, temporary storage failure and cleanup on simulated cancellation. The loopback benchmark covers two concurrent uploads.
- Reproduce the measurements with `python -m pip install psutil` and `python tests/benchmark_document_ingest.py` from `unified_tools_backend` after installing the backend requirements. The runner uses synthetic input and a fixture for Bucket.
- **Ganesh and the deployment owner** need to set the allowed `MAX_UPLOAD_SIZE_BYTES` and confirm the worker memory budget, proxy timeouts, private upload directory and Bucket availability before staging. Test the chosen worker count and workload mix. The local 1 MiB case peaked at about 1.54 GiB and took about 58 seconds. A larger arbitrary-file tier requires a separate processing contract that can return durable references instead of materializing the full result in a synchronous response.
- `/api/v1/intelligence/image` uses a separate Vision Runtime upload path. The document measurements and limits apply to `/api/ingest`. Restricted records continue to use authenticated Guptachar intake, which does not expose a restricted multipart API.
