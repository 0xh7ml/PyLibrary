from django.shortcuts import render


def landing_view(request):
    """Public landing page with links to Lab/Library portals and creator info."""
    return render(request, 'home.html')
