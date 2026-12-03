from importlib import import_module

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .middleware import LAB_SESSION_COOKIE, LIBRARY_SESSION_COOKIE
from .permissions import (
    get_default_portal_url,
    has_lab_admin_access,
    has_library_admin_access,
    is_url_allowed_for_user,
)


def _safe_next_url(request):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return None


def _resolve_login_redirect(request, user, portal=None):
    next_url = _safe_next_url(request)
    if portal == 'lab':
        if not has_lab_admin_access(user):
            return None
        if next_url and next_url.startswith('/lab/admin'):
            return next_url
        return resolve_url('lab:dashboard')
    if portal == 'library':
        if not has_library_admin_access(user):
            return None
        if next_url and next_url.startswith('/library/admin'):
            return next_url
        return resolve_url('home')

    if next_url and is_url_allowed_for_user(user, next_url):
        return next_url
    return get_default_portal_url(user)


def _switch_session_cookie_for_target(request, target_url):
    cookie_name = None
    if target_url.startswith('/lab/admin'):
        cookie_name = LAB_SESSION_COOKIE
    elif target_url.startswith('/library/admin'):
        cookie_name = LIBRARY_SESSION_COOKIE

    if cookie_name and getattr(request, '_portal_session_cookie_name', None) != cookie_name:
        engine = import_module(settings.SESSION_ENGINE)
        request._portal_session_cookie_name = cookie_name
        request.session = engine.SessionStore(request.COOKIES.get(cookie_name))


def _portal_login_view(request, portal=None, portal_title='Staff Portal Login'):
    if request.user.is_authenticated:
        target_url = _resolve_login_redirect(request, request.user, portal=portal)
        if target_url:
            return redirect(target_url)
        required_portal = (
            'Lab Admin' if portal == 'lab'
            else 'Library Admin' if portal == 'library'
            else 'Lab Admin or Library Admin'
        )
        return render(
            request,
            'auth/access_denied.html',
            {
                'required_portal': required_portal,
                'can_access_lab_admin': has_lab_admin_access(request.user),
                'can_access_library_admin': has_library_admin_access(request.user),
            },
            status=403,
        )

    next_url = _safe_next_url(request) or ''

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            target_url = _resolve_login_redirect(request, user, portal=portal)
            if not target_url:
                if portal == 'lab':
                    error_msg = 'This account does not have Lab Admin access.'
                elif portal == 'library':
                    error_msg = 'This account does not have Library Admin access.'
                else:
                    error_msg = 'Your account does not have Lab Admin or Library Admin access. Contact the Super Admin.'
                messages.error(request, error_msg)
                return render(
                    request,
                    'auth/login.html',
                    {'portal_title': portal_title, 'next_url': next_url},
                    status=403,
                )

            if portal is None:
                _switch_session_cookie_for_target(request, target_url)

            login(request, user)
            messages.success(request, 'Login successful!')
            return redirect(target_url)
        else:
            messages.error(request, 'Invalid credentials!')

    return render(request, 'auth/login.html', {'portal_title': portal_title, 'next_url': next_url})


def login_view(request):
    return _portal_login_view(request, portal=None, portal_title='Staff Portal Login')


def lab_login_view(request):
    return _portal_login_view(request, portal='lab', portal_title='Computer Lab Admin Login')


def library_login_view(request):
    return _portal_login_view(request, portal='library', portal_title='Library Admin Login')


def register_view(request):
    return render(request, 'auth/register.html')


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, 'Logged out successfully!')
    return redirect('login')


@require_POST
def lab_logout_view(request):
    logout(request)
    messages.info(request, 'Logged out from Lab Admin!')
    return redirect('lab:login')


@require_POST
def library_logout_view(request):
    logout(request)
    messages.info(request, 'Logged out from Library Admin!')
    return redirect('library_login')
