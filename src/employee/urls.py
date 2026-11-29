from django.urls import path
from django.views.generic import RedirectView
from . import views
from .views import save_tracking_entry

app_name = 'employee'

urlpatterns = [
    path('employee_dashboard.html', views.make_view('employee_dashboard'), name='employee_dashboard'),
    path('timecard_list.html', views.make_view('timecard_list'), name='timecard_list'),
    path('timecard_create.html', views.make_view('timecard_create'), name='timecard_create'),
    path('timecard_edit.html', views.make_view('timecard_edit'), name='timecard_edit'),
    path('timecard_details.html', views.make_view('timecard_details'), name='timecard_details'),
    path('timecard_history.html', views.make_view('timecard_history'), name='timecard_history'),
    path('time_tracking.html', views.make_view('time_tracking'), name='time_tracking'),
    path('leave_dashboard.html', views.make_view('leave_dashboard'), name='leave_dashboard'),
    path('leave_request_create.html', views.make_view('leave_request_create'), name='leave_request_create'),
    path('leave_request_details.html', views.make_view('leave_request_details'), name='leave_request_details'),
    path('leave_history.html', views.make_view('leave_history'), name='leave_history'),
    path('leave_balance.html', views.make_view('leave_balance'), name='leave_balance'),
       # Use the ID in the URL to open a specific timecard or leave request.
    path('timecard_details/<int:pk>/', lambda request, pk: views.page_with_id(request, 'timecard_details', pk), name='timecard_details_with_id'),
    path('leave_request_details/<int:pk>/', lambda request, pk: views.page_with_id(request, 'leave_request_details', pk), name='leave_request_details_with_id'),
        # Send links for shared pages to their existing routes.
    path('notifications.html', RedirectView.as_view(pattern_name='shared:notifications', permanent=False)),
    path('profile.html', RedirectView.as_view(pattern_name='shared:profile', permanent=False)),
    path('settings.html', RedirectView.as_view(pattern_name='shared:settings', permanent=False)),
    path('help_support.html', RedirectView.as_view(pattern_name='shared:help_support', permanent=False)),
    path('dashboard.html', RedirectView.as_view(pattern_name='dashboard', permanent=False)),
       # The calendar sends save and delete requests to this URL.
    path(
        'time_tracking/save/',
        save_tracking_entry,
        name='time_tracking_save'
    ),
]
