from django.urls import path,include
from django.views.generic import RedirectView
from system import views as system_views

urlpatterns = [
    path('',RedirectView.as_view(pattern_name='login',permanent=False),name='index'),
    path('',include('authentication.urls')),
    # Exact aliases for original ../authentication/*.html links.
    path('authentication/login.html', RedirectView.as_view(pattern_name='login', permanent=False)),
    path('authentication/forgot_password.html', RedirectView.as_view(pattern_name='forgot_password', permanent=False)),
    path('authentication/change_password.html', RedirectView.as_view(pattern_name='change_password', permanent=False)),
    path('employee/',include('employee.urls')),
    path('manager/',include('manager.urls')),
    path('admin/',include('admin.urls')),
    path('shared/',include('shared.urls')),
    path('system/',include('system.urls')),
]
handler403='system.views.access_denied_view'
handler404='system.views.not_found_view'
handler500='system.views.server_error_view'
