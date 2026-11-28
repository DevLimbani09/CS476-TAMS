from django.urls import path
from . import views

# URL namespace for the manager module.
app_name = 'manager'

urlpatterns = [
    
    path('manager_dashboard.html', views.make_view('manager_dashboard'), name='manager_dashboard'),
    path('assigned_employees.html', views.make_view('assigned_employees'), name='assigned_employees'),
    path('pending_timecards.html', views.make_view('pending_timecards'), name='pending_timecards'),
    path('pending_time_entries.html', views.make_view('pending_time_entries'), name='pending_time_entries'),
    path('pending_leave_requests.html', views.make_view('pending_leave_requests'), name='pending_leave_requests'),
    path('timecard_review.html', views.make_view('timecard_review'), name='timecard_review'),
    path('time_entry_review.html', views.make_view('time_entry_review'), name='time_entry_review'),
    path('leave_request_review.html', views.make_view('leave_request_review'), name='leave_request_review'),
    path('delegation_management.html', views.make_view('delegation_management'), name='delegation_management'),
    path('proxy_timecard_create.html', views.make_view('proxy_timecard_create'), name='proxy_timecard_create'),
    path('reports.html', views.make_view('reports'), name='reports'),
    path('report_details.html', views.make_view('report_details'), name='report_details'),
    path('report_details/<int:pk>/', lambda request, pk: views.page_with_id(request, 'report_details', pk), name='report_details_with_id'),
]
