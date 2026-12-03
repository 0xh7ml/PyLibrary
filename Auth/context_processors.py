from .permissions import has_lab_admin_access, has_library_admin_access


def admin_access(request):
    """Expose portal-level admin flags to templates."""
    user = getattr(request, 'user', None)
    return {
        'can_access_lab_admin': has_lab_admin_access(user),
        'can_access_library_admin': has_library_admin_access(user),
    }
