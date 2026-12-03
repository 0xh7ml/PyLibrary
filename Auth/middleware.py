import time

from django.conf import settings
from django.contrib.sessions.backends.base import UpdateError
from django.contrib.sessions.exceptions import SessionInterrupted
from django.contrib.sessions.middleware import SessionMiddleware
from django.utils.cache import patch_vary_headers
from django.utils.http import http_date

LAB_SESSION_COOKIE = 'lab_admin_sessionid'
LIBRARY_SESSION_COOKIE = 'library_admin_sessionid'


def get_session_cookie_name_for_path(path, next_url=''):
    """Return the isolated session cookie name for the requested admin portal."""
    if path.startswith('/lab/admin'):
        return LAB_SESSION_COOKIE
    if path.startswith('/library/admin'):
        return LIBRARY_SESSION_COOKIE
    if path.startswith('/auth/') and next_url:
        if next_url.startswith('/lab/admin'):
            return LAB_SESSION_COOKIE
        if next_url.startswith('/library/admin'):
            return LIBRARY_SESSION_COOKIE
    return settings.SESSION_COOKIE_NAME


class PortalSessionMiddleware(SessionMiddleware):
    """Isolate sessions across /admin/, /lab/admin/, and /library/admin/ so tabs stay independent."""

    def get_cookie_name(self, request):
        override = getattr(request, '_portal_session_cookie_name', None)
        if override:
            return override
        next_url = request.GET.get('next') or request.POST.get('next') or ''
        return get_session_cookie_name_for_path(request.path, next_url)

    def process_request(self, request):
        cookie_name = self.get_cookie_name(request)
        request._portal_session_cookie_name = cookie_name
        session_key = request.COOKIES.get(cookie_name)
        request.session = self.SessionStore(session_key)

    def process_response(self, request, response):
        try:
            accessed = request.session.accessed
            modified = request.session.modified
            empty = request.session.is_empty()
        except AttributeError:
            return response

        cookie_name = self.get_cookie_name(request)

        if cookie_name in request.COOKIES and empty:
            response.delete_cookie(
                cookie_name,
                path=settings.SESSION_COOKIE_PATH,
                domain=settings.SESSION_COOKIE_DOMAIN,
                samesite=settings.SESSION_COOKIE_SAMESITE,
            )
            patch_vary_headers(response, ('Cookie',))
        else:
            if accessed:
                patch_vary_headers(response, ('Cookie',))
            if (modified or settings.SESSION_SAVE_EVERY_REQUEST) and not empty:
                if request.session.get_expire_at_browser_close():
                    max_age = None
                    expires = None
                else:
                    max_age = request.session.get_expiry_age()
                    expires_time = time.time() + max_age
                    expires = http_date(expires_time)
                if response.status_code < 500:
                    try:
                        request.session.save()
                    except UpdateError:
                        raise SessionInterrupted(
                            "The request's session was deleted before the "
                            "request completed. The user may have logged "
                            "out in a concurrent request, for example."
                        )
                    response.set_cookie(
                        cookie_name,
                        request.session.session_key,
                        max_age=max_age,
                        expires=expires,
                        domain=settings.SESSION_COOKIE_DOMAIN,
                        path=settings.SESSION_COOKIE_PATH,
                        secure=settings.SESSION_COOKIE_SECURE or None,
                        httponly=settings.SESSION_COOKIE_HTTPONLY or None,
                        samesite=settings.SESSION_COOKIE_SAMESITE,
                    )
        return response
