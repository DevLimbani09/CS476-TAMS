from django.urls import path
from . import views
app_name='system'
urlpatterns=[
    path('access_denied.html',views.access_denied_view,name='access_denied'),
    path('not_found.html',views.not_found_view,name='not_found'),
    path('server_error.html',views.server_error_view,name='server_error'),
]
