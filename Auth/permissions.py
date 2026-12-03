from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ObjectDoesNotExist
from django.http import JsonResponse
from django.shortcuts import render, resolve_url


def _get_admin_access(user):
    if not user or not user.is_authenticated:
        return None
    try:
        return user.admin_access
    except ObjectDoesNotExist:
        return None


def has_lab_admin_access(user):
    """Return True if the user can access the Computer Lab Admin portal."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    access = _get_admin_access(user)
    return bool(access and access.is_lab_admin)


def has_library_admin_access(user):
    """Return True if the user can access the Library Admin portal."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    access = _get_admin_access(user)
    return bool(access and access.is_library_admin)


def get_default_portal_url(user):
    """Return the default dashboard URL for the user's assigned portal access."""
    if has_library_admin_access(user):
        return resolve_url('home')
    if has_lab_admin_access(user):
        return resolve_url('lab:dashboard')
    return None


def is_url_allowed_for_user(user, url_path):
    """Check whether an internal redirect target matches the user's portal access."""
    if not url_path:
        return False
    if url_path.startswith('/admin'):
        return bool(user and user.is_authenticated and user.is_active and user.is_staff)
    if url_path.startswith('/lab/admin'):
        return has_lab_admin_access(user)
    if url_path.startswith('/library/admin'):
        return has_library_admin_access(user)
    return True


def _is_api_or_ajax_request(request):
    accept = request.headers.get('accept', '')
    return (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or request.content_type == 'application/json'
        or 'application/json' in accept
    )


def _portal_required(check_fn, portal_name, login_url_name):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path(), login_url=resolve_url(login_url_name))
            if not check_fn(request.user):
                if _is_api_or_ajax_request(request):
                    return JsonResponse(
                        {'success': False, 'message': f'{portal_name} access required.'},
                        status=403,
                    )
                return render(
                    request,
                    'auth/access_denied.html',
                    {
                        'required_portal': portal_name,
                        'fallback_url': get_default_portal_url(request.user),
                        'can_access_lab_admin': has_lab_admin_access(request.user),
                        'can_access_library_admin': has_library_admin_access(request.user),
                    },
                    status=403,
                )
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


lab_admin_required = _portal_required(has_lab_admin_access, 'Lab Admin', 'lab:login')
library_admin_required = _portal_required(has_library_admin_access, 'Library Admin', 'library_login')
