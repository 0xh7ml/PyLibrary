from django.urls import path
from Auth.views import library_login_view, library_logout_view

from .views import home, student_list

urlpatterns = [
    path('login/', library_login_view, name='library_login'),
    path('logout/', library_logout_view, name='library_logout'),
    path('', home, name='home'),
    path('students/', student_list, name='student_list'),
]