from django.contrib import admin
from django.urls import path, include

from .views import landing_view

urlpatterns = [
    path('', landing_view, name='landing'),
    path('admin/', admin.site.urls),
    path('auth/', include('Auth.urls')),
    path('library/', include('User.urls')),
    path('library/admin/', include('Dashboard.urls')),
    path('library/admin/', include('Reports.urls')),
    path('library/admin/', include('Tickets.urls')),
    path('library/admin/manage/', include('Library.urls')),
    path('lab/', include('Lab.urls')),
]
