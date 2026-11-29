"""Employee workflows and template controllers."""
from .models import Timecard, LeaveRequest
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponseBadRequest
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from authentication.access import role_required
from .models import (
    Timecard,
    TimeEntry,
    LeaveRequest,
    LeaveBalance,
    TimeTrackingSession,
)
from .services import (
    create_leave,
    save_timecard,
    date_value,
    get_available_leave_hours,
    daily_leave_from_post,
    start_shift,
    end_shift,
)

PAGES = (
    'employee_dashboard','timecard_list','timecard_create','timecard_edit',
    'timecard_details','timecard_history','time_tracking',
    'leave_dashboard','leave_request_create','leave_request_details',
    'leave_history','leave_balance',
)

TRACKING_CATEGORIES = {
    'work', 'break', 'meeting', 'admin'
}


def tracking_week(request):
    selected = request.GET.get('week')

    if selected:
        selected_date = parse_date(selected)
        if selected_date is None:
            raise ValidationError('Invalid week date.')
    else:
        selected_date = timezone.localdate()

    return selected_date - timedelta(days=selected_date.weekday())


def tracking_entries(user, week_start):
    week_end = week_start + timedelta(days=7)

    return TimeTrackingSession.objects.filter(
        user=user,
        start_datetime__date__gte=week_start,
        start_datetime__date__lt=week_end,
        status='completed'
    ).order_by('start_datetime')


def tracking_entry_data(entry):
    return {
        'id': entry.pk,
        'date': timezone.localtime(entry.start_datetime).date().isoformat(),
        'start': timezone.localtime(entry.start_datetime).strftime('%H:%M'),
        'end': timezone.localtime(entry.end_datetime).strftime('%H:%M'),
        'category': entry.category,
        'description': entry.description,
        'project_name': entry.project_name or '',
    }

@role_required('employee')
def save_tracking_entry(request):
    if request.method != 'POST':
        return JsonResponse(
            {'error': 'POST required.'},
            status=405
        )

    try:
        action = request.POST.get('action', 'save')
        entry_id = request.POST.get('entry_id', '').strip()

        entry = None

        if entry_id:
            if not entry_id.isdigit():
                raise ValidationError('Invalid entry ID.')

            entry = get_object_or_404(
                TimeTrackingSession,
                pk=int(entry_id),
                user=request.user,
                status='completed'
            )

        if action == 'delete':
            if entry is None:
                raise ValidationError('Select an entry to delete.')

            entry.delete()

            return JsonResponse({
                'success': True,
                'message': 'Time entry deleted.'
            })

        if action != 'save':
            raise ValidationError('Invalid action.')

        work_date = parse_date(request.POST.get('date', ''))

        if work_date is None:
            raise ValidationError('Enter a valid date.')

        try:
            start_time = time.fromisoformat(
                request.POST.get('start_time', '')
            )
            end_time = time.fromisoformat(
                request.POST.get('end_time', '')
            )
        except ValueError:
            raise ValidationError('Enter valid start and end times.')

        if end_time <= start_time:
            raise ValidationError(
                'End time must be later than start time.'
            )

        category = request.POST.get('category', '').strip()
        description = request.POST.get('description', '').strip()
        project_name = request.POST.get('project_name', '').strip()

        if category not in TRACKING_CATEGORIES:
            raise ValidationError('Invalid activity category.')

        if not description or len(description) > 255:
            raise ValidationError(
                'Description must contain 1–255 characters.'
            )

        if len(project_name) > 255:
            raise ValidationError('Project name is too long.')

        start_datetime = timezone.make_aware(
            datetime.combine(work_date, start_time),
            timezone.get_current_timezone()
        )

        end_datetime = timezone.make_aware(
            datetime.combine(work_date, end_time),
            timezone.get_current_timezone()
        )

        if timezone.is_naive(start_datetime) or timezone.is_naive(end_datetime):
            raise ValidationError('Invalid timezone.')
        # Check for overlapping completed entries. Back-to-back entries are allowed.
        overlapping = TimeTrackingSession.objects.filter(
            user=request.user,
            status='completed',
            start_datetime__lt=end_datetime,
            end_datetime__gt=start_datetime
        )

        if entry is not None:
            overlapping = overlapping.exclude(pk=entry.pk)

        if overlapping.exists():
            raise ValidationError(
                'This time overlaps an existing entry.'
            )

        duration_hours = (
            end_datetime - start_datetime
        ).total_seconds() / 3600

        if entry is None:
            entry = TimeTrackingSession(
                user=request.user,
                created_at=timezone.now()
            )

        entry.start_datetime = start_datetime
        entry.end_datetime = end_datetime
        entry.break_minutes = 0
        entry.hours_worked = duration_hours
        entry.status = 'completed'
        entry.category = category
        entry.description = description
        entry.project_name = project_name or None

        entry.save()

        return JsonResponse({
            'success': True,
            'message': 'Time entry saved successfully.',
            'entry': tracking_entry_data(entry)
        })

    except ValidationError as exc:
        return JsonResponse({
            'success': False,
            'error': ' '.join(exc.messages)
        }, status=400)

def selected_id(request, field='id'):
    value = request.GET.get(field) or request.POST.get(field)
    try:
        return int(value) if value else None
    except (ValueError,TypeError):
        raise ValidationError('Invalid record identifier.')


@role_required('employee')
def page(request,page):
    
    if page not in PAGES:
        raise ValueError('Unsupported employee page')
    user=request.user
    context={'current_user':user}
    
    try:
        if page == 'employee_dashboard':

            # Current week: Monday through Sunday
            today = timezone.localdate()
            week_start = today - timedelta(days=today.weekday())
            week_end = week_start + timedelta(days=6)

            # Retrieve employee's timecards.
            timecards = Timecard.objects.filter(user=user)

            # Find the timecard covering the current week.
            current_timecard = (
                timecards.filter(
                    period_start__date__lte=week_start,
                    period_end__date__gte=week_end
                )
                .order_by('-period_start', '-timecard_id')
                .first()
            )

            # Weekly hours and timecard status.
            weekly_hours = 0
            timecard_status = 'No Timecard'

            if current_timecard:
                weekly_hours = current_timecard.total_hours or 0
                timecard_status = current_timecard.status.title()

            # Count pending leave requests.
            pending_requests = LeaveRequest.objects.filter(
                user=user,
                status__iexact='pending'
            ).count()

            # Recent timecards.
            recent_timecards = list(
                timecards.order_by('-created_at', '-timecard_id')[:5]
            )

            # Recent leave requests.
            recent_leaves = list(
                LeaveRequest.objects.filter(user=user)
                .order_by('-created_at', '-leave_id')[:5]
            )

            # Combine activities.
            activities = []

            for card in recent_timecards:
                activities.append({
                    'activity': 'Timecard',
                    'date': card.created_at or card.period_start,
                    'status': card.status,
                    'url_name': 'employee:timecard_details_with_id',
                    'record_id': card.pk,
                })

            for leave in recent_leaves:
                activities.append({
                    'activity': 'Leave Request',
                    'date': leave.created_at,
                    'status': leave.status,
                    'url_name': 'employee:leave_request_details',
                    'record_id': leave.pk,
                })

            # Sort newest first.
            activities.sort(
                key=lambda item: item['date'].timestamp()
                if item['date'] else 0,
                reverse=True
            )

            context.update({
                'weekly_hours': weekly_hours,
                'timecard_status': timecard_status,
                'pending_requests': pending_requests,
                'recent_activities': activities[:8],
            })

        if page in ('timecard_create','timecard_edit') and request.method=='POST':
            card=None
            if page=='timecard_edit':
                raw_id = (
                    request.POST.get('timecard_id')
                    or request.GET.get('timecard_id')
                    or ''
                ).strip()

                if not raw_id.isdigit():
                    messages.error(request, 'Please select a valid timecard.')
                    return redirect('employee:timecard_list')

                card_id = int(raw_id)

                card=get_object_or_404(Timecard,pk=card_id,user=user)
            
            data = request.POST.copy()

            if page == 'timecard_edit' and card is not None:
                data['timecard_id'] = str(card.pk)
                data['period_start'] = card.period_start.date().isoformat()
                data['period_end'] = card.period_end.date().isoformat()

            card = save_timecard(user, data, card)

            messages.success(request,'Timecard saved successfully.')
            return redirect('employee:timecard_details_with_id',pk=card.pk)

        if page=='leave_request_details' and request.method=='POST':
            pk=selected_id(request)
            if not pk:
                raise ValidationError('Select a leave request before cancelling.')
            with transaction.atomic():
                leave=get_object_or_404(LeaveRequest.objects.select_for_update(),pk=pk,user=user)
                if leave.status!='pending':
                    raise ValidationError('Only pending requests can be cancelled.')
                leave.status='cancelled'
                leave.save(update_fields=['status'])
            messages.success(request,'Leave request cancelled.')
            return redirect('employee:leave_history')

        if page in ('employee_dashboard','timecard_list','timecard_history'):
            cards=Timecard.objects.filter(user=user).prefetch_related('entries')
            if request.GET.get('status') not in ('',None,'all'):
                cards=cards.filter(status=request.GET['status'])
            if request.GET.get('period_start'):
                cards=cards.filter(period_start__date__gte=date_value(request.GET['period_start'],'Period start'))
            if request.GET.get('start_date'):
                cards=cards.filter(period_start__date__gte=date_value(request.GET['start_date'],'Start date'))
            if request.GET.get('end_date'):
                cards=cards.filter(period_end__date__lte=date_value(request.GET['end_date'],'End date'))
            context['timecards']=list(cards[:100])
            context['pending_timecards']=Timecard.objects.filter(user=user,status='submitted').count()
            context['recent_leave']=LeaveRequest.objects.filter(user=user)[:5]
            context['active_timer']=None

        if page == 'timecard_edit' and request.method == 'GET':
            
            from .services import approved_leave_for_period

            # Get the selected timecard ID from the URL
            raw_id = request.GET.get('timecard_id', '').strip()

            if not raw_id.isdigit():
                messages.error(
                    request,
                    'Please select a timecard to edit.'
                )
                return redirect('employee:timecard_list')

            pk = int(raw_id)

            # Retrieve the existing draft or rejected timecard
            card = get_object_or_404(
                Timecard.objects.prefetch_related('entries'),
                pk=pk,
                user=user,
                status__in=['draft', 'rejected']
            )

            # Get the existing pay period
            start = card.period_start.date()
            end = card.period_end.date()

            # Retrieve approved leave hours
            approved_leave = approved_leave_for_period(
                user, start, end
            )

            # Map existing time entries by date
            saved_entries = {
                entry.work_date: entry
                for entry in card.entries.all()
                if entry.work_date
            }

                        # Fill the seven form rows with saved work hours and approved leave.
            edit_rows = []

            for index in range(1, 8):
                day = start + timedelta(days=index - 1)
                entry = saved_entries.get(day)

                leave_record = approved_leave.get(
                    day.isoformat(), {}
                )

                edit_rows.append({
                    'index': index,
                    'date': day,
                    'work_hours': (
                        entry.hours_worked if entry else 0
                    ),
                    'leave_hours': float(
                        leave_record.get('hours', 0)
                    ),
                    'notes': (
                        entry.description if entry else ''
                    ),
                })

            # Pass the selected timecard and rows to HTML
            context['timecard'] = card
            context['edit_rows'] = edit_rows

        if page == 'timecard_details':
            
            from .services import approved_leave_for_period

            pk = selected_id(request)

            if pk:
                card = get_object_or_404(
                    Timecard.objects.prefetch_related('entries'),
                    pk=pk,
                    user=user
                )

                start = card.period_start.date()
                end = card.period_end.date()

                approved_leave = approved_leave_for_period(
                    user, start, end
                )

                saved_entries = {
                    entry.work_date: entry
                    for entry in card.entries.all()
                    if entry.work_date
                }

                daily_rows = []
                total_leave = 0.0

                for offset in range(7):
                    day = start + timedelta(days=offset)
                    entry = saved_entries.get(day)

                    leave_record = approved_leave.get(
                        day.isoformat(), {}
                    )

                    leave_hours = float(
                        leave_record.get('hours', 0)
                    )

                    total_leave += leave_hours

                    daily_rows.append({
                        'date': day,
                        'work_hours': (
                            entry.hours_worked if entry else 0
                        ),
                        'leave_hours': leave_hours,
                        'leave_type': leave_record.get('type', ''),
                        'notes': (
                            entry.description if entry else ''
                        ),
                    })

                context['timecard'] = card
                context['daily_rows'] = daily_rows
                context['total_leave_hours'] = total_leave
                context['combined_hours'] = (
                    float(card.stored_total_hours or 0)
                    + total_leave
                )
                context['can_edit'] = (
                    card.status in ('draft', 'rejected')
                )
                context['approver'] = (
                    user.manager
                    if user.manager
                    and user.manager.employee_id == card.approver_id
                    else None
                )

        if page == 'time_tracking':
            week_start = tracking_week(request)
            entries = tracking_entries(user, week_start)
            # Pass entries with an end time to the calendar for the selected week.
            context['tracking_entries_json'] = [
                tracking_entry_data(entry)
                for entry in entries
                if entry.end_datetime is not None
            ]

            context['tracking_week_start'] = week_start

        if page in ('leave_dashboard','leave_history'):
            leaves=LeaveRequest.objects.filter(user=user)
            if request.GET.get('status') not in (None,'','all'):
                leaves=leaves.filter(status=request.GET['status'])
            if request.GET.get('start_date'):
                leaves=leaves.filter(start_datetime__date__gte=date_value(request.GET['start_date'],'Start date'))
            if request.GET.get('end_date'):
                leaves=leaves.filter(end_datetime__date__lte=date_value(request.GET['end_date'],'End date'))
            context['leave_requests']=list(leaves[:100])
            context['pending_leave_count']=LeaveRequest.objects.filter(user=user,status='pending').count()


        if page == 'leave_request_details':
            pk = selected_id(request)

            if not pk:
                raise ValidationError(
                    'No leave request ID was provided.'
                )

            context['leave_request'] = get_object_or_404(
                LeaveRequest,
                pk=pk,
                user=user
            )

            print(
                "LEAVE DETAILS:",
                context['leave_request'].pk,
                flush=True
            )

       

        if page in ('leave_balance', 'leave_dashboard'):
            balances = LeaveBalance.objects.filter(
                employee_id=user.employee_id,
                year__year=timezone.localdate().year
            ).order_by('leave_type')

            context['leave_balances'] = [
                {
                    'leave_type': balance.leave_type,
                    'allocated_hours': balance.hour_balance,
                    'used_hours': balance.used_balance or 0,
                    'available_hours': balance.available_hours,
                }
                for balance in balances
            ]

        if page == 'leave_dashboard':

            # Get leave balances for the current year.
            balances = LeaveBalance.objects.filter(
                employee_id=user.employee_id,
                year__year=timezone.localdate().year
            )

            # Store available hours by leave type.
            context['dashboard_balances'] = {
                balance.leave_type: balance.available_hours
                for balance in balances
            }

            # Get the employee's current leave requests.
            context['current_leave_requests'] = (
                LeaveRequest.objects.filter(
                    user=user,
                    status__in=['pending', 'approved']
                )
                .order_by('-created_at')
            )

        if page == 'leave_history':

            # Read the selected filters.
            start_date = request.GET.get('start_date', '').strip()
            end_date = request.GET.get('end_date', '').strip()
            status = request.GET.get('status', 'all').strip().lower()

            # Retrieve only this employee's leave requests.
            leave_requests = LeaveRequest.objects.filter(
                user=user
            )

            # Filter by start date.
            if start_date:
                leave_requests = leave_requests.filter(
                    start_datetime__date__gte=start_date
                )

            # Filter by end date.
            if end_date:
                leave_requests = leave_requests.filter(
                    end_datetime__date__lte=end_date
                )

            # Filter by status.
            allowed_statuses = [
                'pending',
                'approved',
                'rejected',
                'cancelled'
            ]

            # The HTML originally used "submitted".
            # Our database uses "pending" for submitted requests.
            if status == 'submitted':
                status = 'pending'

            if status in allowed_statuses:
                leave_requests = leave_requests.filter(
                    status=status
                )

            # Show the newest requests first.
            leave_requests = leave_requests.order_by(
                '-created_at'
            )

            # Send data to the HTML template.
            context['leave_requests'] = leave_requests
            context['selected_start_date'] = start_date
            context['selected_end_date'] = end_date
            context['selected_status'] = status


        if page == 'leave_request_create' and request.method == 'POST':
            action = request.POST.get('action', 'preview')

            if action == 'submit':
                leave = create_leave(user, request.POST)
                messages.success(
                    request,
                    'Leave request submitted for approval.'
                )
                return redirect(
                    'employee:leave_request_details_with_id',
                    pk=leave.pk
                )

            if action != 'preview':
                raise ValidationError('Invalid leave request action.')

               # Load leave balances and build the preview. Only Submit saves the request.
        if page == 'leave_request_create':
            current_year = timezone.localdate().year

            balances = LeaveBalance.objects.filter(
                employee_id=user.employee_id,
                year__year=current_year
            ).order_by('leave_type')

            context['leave_balances'] = {
                balance.leave_type: max(
                    0,
                    float(balance.hour_balance or 0)
                    - float(balance.used_balance or 0)
                )
                for balance in balances
            }

            context['selected_leave_type'] = ''
            context['selected_start_date'] = ''
            context['selected_end_date'] = ''
            context['leave_daily_rows'] = []
            context['requested_total'] = 0
            context['available_hours'] = 0
            context['remaining_hours'] = 0
            context['leave_preview_ready'] = False
            context['leave_hours_entered'] = False
            context['insufficient_balance'] = False

            if request.method == 'POST':
                data = request.POST

                kind = data.get('leave_type', '').strip()
                print("SELECTED LEAVE TYPE:", repr(kind), flush=True)
                start_text = data.get('start_date', '')
                end_text = data.get('end_date', '')

                context['selected_leave_type'] = kind
                context['selected_start_date'] = start_text
                context['selected_end_date'] = end_text

                if kind not in context['leave_balances']:
                    raise ValidationError(
                        'Select a valid leave type with an assigned balance.'
                    )

                start = date_value(start_text, 'Start date')
                end = date_value(end_text, 'End date')

                if end < start:
                    raise ValidationError(
                        'End date must not precede start date.'
                    )

                if start.year != end.year:
                    raise ValidationError(
                        'Please submit separate requests for each calendar year.'
                    )

                if (end - start).days > 365:
                    raise ValidationError(
                        'Leave requests cannot span more than 366 days.'
                    )

                available = get_available_leave_hours(
                    user, kind, start.year
                )

                context['available_hours'] = float(available)

                current = start
                daily_rows = []
                has_daily_fields = False

                while current <= end:
                    date_string = current.isoformat()
                    field_name = f'leave_hours_{date_string}'

                    if field_name in data:
                        has_daily_fields = True

                    daily_rows.append({
                        'date': current,
                        'field_name': field_name,
                        'hours': data.get(field_name, '0'),
                    })

                    current += timedelta(days=1)

                context['leave_daily_rows'] = daily_rows
                context['leave_preview_ready'] = True
                context['leave_hours_entered'] = has_daily_fields

                if has_daily_fields:
                    daily_hours, total = daily_leave_from_post(
                        data, start, end
                    )

                    context['requested_total'] = float(total)
                    context['remaining_hours'] = float(
                        max(Decimal('0'), available - total)
                    )
                    context['insufficient_balance'] = total > available
                else:
                    context['remaining_hours'] = float(available)


        return render(request, f'{page}.html', context)
    except (ValidationError, ValueError) as exc:
        error = ' '.join(exc.messages) if isinstance(
            exc, ValidationError
        ) else str(exc)

        context['error'] = error

        if page == 'timecard_create':
            from .services import approved_leave_for_period
            

            today = timezone.localdate()
            start = today - timedelta(days=today.weekday())

            context['period_start'] = start.isoformat()

                        # Load approved leave for last year, this year, and next year.
            first_day = date(today.year - 1, 1, 1)
            last_day = date(today.year + 1, 12, 31)

            context['approved_leave_by_date'] = (
                approved_leave_for_period(
                    user,
                    first_day,
                    last_day
                )
            )

        return render(
            request,
            f'{page}.html',
            context,
            status=400
        )


def make_view(page_name):
    def handler(request):
        return page(request,page_name)
    handler.__name__=f'{page_name}_view'
    return handler

@role_required('employee')
def page_with_id(request,name,pk):
    # Put the ID from the URL where the shared page handler expects to find it.
    request.GET=request.GET.copy()
    request.GET['id']=str(pk)
    return page(request,name)
