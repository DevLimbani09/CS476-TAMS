from django.urls import path
from . import views
urlpatterns = [
    path('login/',views.login_view,name='login'),
    path('login.html',views.login_view,name='login_html'),
    path('logout/',views.logout_view,name='logout'),
    path('dashboard/',views.dashboard_redirect,name='dashboard'),
    path('forgot_password/',views.forgot_password_view,name='forgot_password'),
    path('change_password/',views.change_password_view,name='change_password'),
    path('first_login_password_change.html',views.first_login_password_change_view,name='first_login_password_change'),
    path('reset_password.html',views.reset_password_view,name='reset_password_landing'),
    
    path(
        'reset_password/<uidb64>/<token>/',
        views.reset_password_view,
        name='reset_password'
    ),
    
    path(
        'session_expired.html',
        views.session_expired_view,
        name='session_expired'
    ),

    path(
        'session-login-required/',
        views.session_login_required_view,
        name='session_login_required'
    ),

]
