from types import SimpleNamespace
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404,redirect,render
from authentication.access import account_required
from .models import Notification
from .observers import NotificationSubject,InAppNotificationObserver
User=get_user_model()

def ensure_profile(user):
    return SimpleNamespace(
        user=user,
        employee_id=str(user.employee_id),
        preferred_name=user.get_full_name(),
        contact_number=user.contact_number or '',
        department='',
        manager=user.manager,
        account_status='Active' if user.account_status else 'Inactive'
    )

@account_required
def dashboard_view(request):return redirect('dashboard')

@account_required
def notifications_view(request):
    qs=Notification.objects.filter(user=request.user)
    unread=qs.filter(is_read=False).count();status=request.GET.get('read_status','all');kind=request.GET.get('notification_type','all')
    if status=='read':qs=qs.filter(is_read=True)
    if status=='unread':qs=qs.filter(is_read=False)
    if kind in dict(Notification.TYPE_CHOICES):qs=qs.filter(notification_type=kind)
    return render(request,'notifications.html',{'notifications':qs[:100],'unread_count':unread,'selected_read_status':status,'selected_notification_type':kind})

@account_required

@account_required
def notification_details_view(request, pk=None):

    # Get notification ID from URL
    notification_id = pk or request.GET.get('id')

    # No notification selected
    if not notification_id:
        return redirect('shared:notifications')

    # Retrieve notification belonging to logged-in user
    notification = get_object_or_404(
        Notification,
        pk=notification_id,
        user=request.user
    )

    # Mark notification as read
    if request.method == 'POST':

        if not notification.is_read:

            notification.is_read = True

            notification.save(
                update_fields=['is_read']
            )

        messages.success(
            request,
            'Notification marked as read.'
        )

        return redirect(
            'shared:notification_details',
            pk=notification.pk
        )

    # Display notification details
    return render(
        request,
        'notification_details.html',
        {
            'notification': notification
        }
    )


@account_required
def profile_view(request):return render(request,'profile.html',{'profile':ensure_profile(request.user)})

@account_required
def edit_profile_view(request):

    if request.method == 'POST':

        # Update contact number
        request.user.contact_number = (
            request.POST.get('contact_number', '').strip() or None
        )

        request.user.save(
            update_fields=['contact_number']
        )

        messages.success(
            request,
            'Your profile has been updated successfully.'
        )

        return redirect('shared:profile')

    return render(
        request,
        'edit_profile.html',
        {
            'profile': ensure_profile(request.user)
        }
    )

@account_required
def settings_view(request):
    return render(
        request,
        'settings.html'
    )

@account_required
def help_support_view(request):
    if request.method=='POST':return render(request,'help_support.html',{'error':'Support requests require a table or external delivery service.'},status=400)
    return render(request,'help_support.html')
