"""
Web security helpers: CSRF protection, safe redirects, password policy,
client fingerprinting and HTTP security headers.
"""
import hmac
import re
import secrets
from urllib.parse import urlparse

from flask import abort, request, session

from config import Config

CSRF_SESSION_KEY = '_csrf_token'
CSRF_EXEMPT_ENDPOINTS = {'static'}


def get_csrf_token():
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def csrf_protect():
    """before_request hook: every state-changing request must carry the token
    (hidden form field `csrf_token` or `X-CSRF-Token` header for fetch())."""
    if request.method in ('GET', 'HEAD', 'OPTIONS', 'TRACE'):
        return
    if request.endpoint in CSRF_EXEMPT_ENDPOINTS:
        return
    expected = session.get(CSRF_SESSION_KEY)
    supplied = request.form.get('csrf_token') or request.headers.get('X-CSRF-Token')
    if not expected or not supplied or not hmac.compare_digest(str(expected), str(supplied)):
        abort(400, description='Security check failed (missing or invalid CSRF token). Refresh the page and try again.')


def safe_next_url(target):
    """Allow only same-site relative paths (prevents open redirects such as
    /login?next=https://evil.example)."""
    if not target:
        return None
    target = target.strip()
    if target.startswith('//') or target.startswith('\\') or '\\' in target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        return None
    if not target.startswith('/'):
        return None
    return target


def client_ip():
    return (request.remote_addr or 'unknown')[:45]


def client_agent():
    ua = request.headers.get('User-Agent', '')
    return ua[:255]


def validate_password(password):
    """Return an error message, or None if the password satisfies the policy."""
    if not password or len(password) < Config.PASSWORD_MIN_LENGTH:
        return f'Password must be at least {Config.PASSWORD_MIN_LENGTH} characters long.'
    if len(password) > 128:
        return 'Password is too long (maximum 128 characters).'
    if not re.search(r'[A-Za-z]', password) or not re.search(r'\d', password):
        return 'Password must contain at least one letter and one number.'
    return None


EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')
PHONE_RE = re.compile(r'^\+?[0-9]{10,14}$')


def validate_email(email):
    return bool(email) and len(email) <= 120 and bool(EMAIL_RE.match(email))


def validate_phone(phone):
    return bool(phone) and bool(PHONE_RE.match(phone))


def apply_security_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    response.headers.setdefault(
        'Content-Security-Policy',
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com https://api.fontshare.com; "
        "font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net https://cdn.fontshare.com https://api.fontshare.com data:; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if request.path.startswith('/api/') or session.get('user_id'):
        response.headers.setdefault('Cache-Control', 'no-store')
    return response
