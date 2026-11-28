from django.urls import path
from . import views

app_name = 'tams_admin'

# url patterns: admin dashboard, employee creation, employee list, detials, edit, role editing, temporary credentials
urlpatterns = [
    path('admin_dashboard.html', views.make_view('admin_dashboard'), name='admin_dashboard'),
    path('employee_create.html', views.make_view('employee_create'), name='employee_create'),
    path('employee_list.html', views.make_view('employee_list'), name='employee_list'),
    path('employee_details.html', views.make_view('employee_details'), name='employee_details'),
    path('employee_edit.html', views.make_view('employee_edit'), name='employee_edit'),
    path('roles_permissions.html', views.make_view('roles_permissions'), name='roles_permissions'),
    path('account_status_management.html', views.make_view('account_status_management'), name='account_status_management'),
    path('temporary_credentials.html', views.make_view('temporary_credentials'), name='temporary_credentials'),
    path('employee_details/<int:pk>/', lambda request, pk: views.page_with_id(request, 'employee_details', pk), name='employee_details_with_id'),
    path('employee_edit/<int:pk>/', lambda request, pk: views.page_with_id(request, 'employee_edit', pk), name='employee_edit_with_id'),
]
