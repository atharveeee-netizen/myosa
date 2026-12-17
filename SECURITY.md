# Security Policy

## Scope & Threat Model
- **Local Workbench Server (`qcrt serve`):** Designed strictly for local bench/loopback use (`127.0.0.1`). The FastAPI gateway does not include user authentication or TLS termination. Binding to non-loopback interfaces emits a warning and is unsupported without a reverse proxy enforcing auth and TLS.
- **CORS Policy:** Explicit loopback origins (`http://127.0.0.1:8000`, `http://localhost:8000`) by default; no wildcard credentialed origins.
- **Stored XSS & Input Validation:** All Pydantic `subject_code` / `scenario` / `fault` fields enforce strict ASCII patterns (`^[A-Za-z0-9_-]+$`), and `frontend/index.html` renders API strings using `.textContent` instead of `.innerHTML`.
- **Subject Privacy (`NFR-09`, `FR-24`):** Store and export pseudonymous subject codes only; non-simulated dataset exports fail with HTTP `403` unless `consent_verified == true`. Never commit PII or credentials.
- **Offline Assets:** The dashboard bundles local CSS and self-hosted fonts under `frontend/assets/` with zero third-party CDN execution.

## Reporting a Vulnerability
Please report security issues privately by opening a GitHub Security Advisory on `atharveeee-netizen/myosa` or contacting the maintainers directly rather than posting exploit details in public issues.
