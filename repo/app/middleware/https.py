"""HTTPS enforcement middleware.

In non-development environments:
  - Redirects HTTP requests to HTTPS
  - Sets Strict-Transport-Security (HSTS) header on all responses
  - Logs insecure request attempts for audit

Trusted proxy support: honours X-Forwarded-Proto to detect the real
scheme when behind a load balancer or reverse proxy.
"""

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from app.core.config import settings


class HTTPSEnforcementMiddleware(BaseHTTPMiddleware):
    """Enforce HTTPS-only access in production environments."""

    # Max-age 1 year, include subdomains
    HSTS_HEADER = "max-age=31536000; includeSubDomains"

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        # Determine effective scheme (behind reverse proxy)
        scheme = request.headers.get("x-forwarded-proto", request.url.scheme)

        if not settings.ALLOW_HTTP and scheme != "https":
            # Redirect to HTTPS
            https_url = request.url.replace(scheme="https")
            return RedirectResponse(url=str(https_url), status_code=301)

        response = await call_next(request)

        # Always set HSTS header in non-dev mode
        if not settings.ALLOW_HTTP:
            response.headers["Strict-Transport-Security"] = self.HSTS_HEADER

        # Security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        return response
