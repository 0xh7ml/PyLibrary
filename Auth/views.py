from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme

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


def _resolve_login_redirect(request, user):
    next_url = _safe_next_url(request)
    if next_url and is_url_allowed_for_user(user, next_url):
        return next_url
    return get_default_portal_url(user)


def login_view(request):
    if request.user.is_authenticated:
        target_url = _resolve_login_redirect(request, request.user)
        if target_url:
            return redirect(target_url)
        return render(
            request,
            'auth/access_denied.html',
            {
                'required_portal': 'Lab Admin or Library Admin',
                'can_access_lab_admin': has_lab_admin_access(request.user),
                'can_access_library_admin': has_library_admin_access(request.user),
            },
            status=403,
        )

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            target_url = _resolve_login_redirect(request, user)
            if not target_url:
                messages.error(
                    request,
                    'Your account does not have Lab Admin or Library Admin access. Contact the Super Admin.',
                )
                return render(request, 'auth/login.html', status=403)
            login(request, user)
            messages.success(request, 'Login successful!')
            return redirect(target_url)
        else:
            messages.error(request, 'Invalid credentials!')
    return render(request, 'auth/login.html')


def register_view(request):
    return render(request, 'auth/register.html')


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, 'Logged out successfully!')
    return redirect('login')
