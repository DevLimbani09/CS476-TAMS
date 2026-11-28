"""Manager operations backed only by supplied Supabase tables."""
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from authentication.access import role_required
from employee.models import Timecard,TimeEntry,LeaveRequest,LeaveBalance
from employee.services import (
    date_value,
    save_timecard,
    post_notification,
    start_of,
    end_of,
    approved_leave_for_period,
)
from .models import Delegation

User=get_user_model()
PAGES=('manager_dashboard','assigned_employees','pending_timecards','pending_time_entries','pending_leave_requests','timecard_review','time_entry_review','leave_request_review','delegation_management','proxy_timecard_create','reports','report_details')


def team(manager, scope='all', include_inactive=False):
    now = timezone.now()

    delegated_ids = Delegation.objects.filter(
        delegate=manager,
        active_status=True,
        start_datetime__lte=now,
        end_datetime__gte=now
    ).values_list(
        'delegator__employee_id',
        flat=True
    )

    employees = User.objects.filter(
        Q(manager=manager) |
        Q(manager__employee_id__in=delegated_ids)
    ).distinct()

    # Existing manager operations continue to use
    # active employees only.
    if not include_inactive:
        employees = employees.filter(
            account_status=True
        )

    return employees

def record_id(request):
    raw=request.GET.get('id') or request.POST.get('id')
    if not raw:return None
    try:return int(raw)
    except ValueError:raise ValidationError('Invalid record ID.')


def prepare_proxy_timecard(manager, data, people):
    """
    Build the seven-day proxy timecard using the
    existing employee and leave-request models.

    Does not save anything to the database.
    """

    raw_employee = str(
        data.get('employee', '')
    ).strip()

    raw_start = str(
        data.get('period_start', '')
    ).strip()

    context = {
        'selected_employee': raw_employee,
        'period_start': raw_start,
        'period_end': None,
        'timecard_loaded': False,
        'daily_entries': [],
        'work_total': Decimal('0.00'),
        'leave_total': Decimal('0.00'),
        'combined_total': Decimal('0.00'),
        'reason': str(data.get('reason', '')).strip(),
    }

    # No employee or period selected yet.
    if not raw_employee and not raw_start:
        return context

    if not raw_employee or not raw_start:
        raise ValidationError(
            'Select both an employee and a pay-period start date.'
        )

    # Only employees assigned to this manager
    # or covered by an active delegation.
    employee_filter = (
        Q(employee_id=int(raw_employee))
        if raw_employee.isdigit()
        else Q(email__iexact=raw_employee)
    )

    target = people.filter(employee_filter).first()

    if target is None:
        raise ValidationError(
            'The selected employee is not in your active team.'
        )

    start = date_value(
        raw_start,
        'Pay period start'
    )

    end = start + timedelta(days=6)

    # Retrieve real approved leave from Supabase.
    approved_leave = approved_leave_for_period(
        target,
        start,
        end
    )

    daily_entries = []
    work_total = Decimal('0.00')
    leave_total = Decimal('0.00')

    for number in range(1, 8):

        work_date = start + timedelta(
            days=number - 1
        )

        date_key = work_date.isoformat()

        leave_record = approved_leave.get(
            date_key, {}
        )

        leave_hours = Decimal(
            str(leave_record.get('hours', 0))
        )

        raw_hours = str(
            data.get(
                f'work_hours_{number}', '0'
            )
        ).strip()

        try:
            worked = Decimal(raw_hours or '0')
        except InvalidOperation:
            raise ValidationError(
                f'Day {number}: work hours must be numeric.'
            )

        if not worked.is_finite():
            raise ValidationError(
                f'Day {number}: invalid work hours.'
            )

        if worked < 0 or worked > 24:
            raise ValidationError(
                f'Day {number}: work hours must be '
                'between 0 and 24.'
            )

        # Require quarter-hour increments.
        if worked % Decimal('0.25') != 0:
            raise ValidationError(
                f'Day {number}: use 0.25-hour increments.'
            )

        if worked + leave_hours > 24:
            raise ValidationError(
                f'Day {number}: worked hours and approved '
                'leave cannot exceed 24 hours combined.'
            )

        daily_entries.append({
            'number': number,
            'date': work_date,
            'work_hours': str(worked),
            'leave_hours': leave_hours,
            'leave_type': leave_record.get(
                'type', ''
            ),
        })

        work_total += worked
        leave_total += leave_hours

    context.update({
        'selected_employee': str(target.employee_id),
        'period_start': start.isoformat(),
        'period_end': end,
        'timecard_loaded': True,
        'daily_entries': daily_entries,
        'work_total': work_total,
        'leave_total': leave_total,
        'combined_total': work_total + leave_total,
    })

    return context


@role_required('manager')
def page(request,page):
    if page not in PAGES:raise ValueError('Unsupported manager page')
    user=request.user;context={'current_user':user}
    try:
        if page == 'delegation_management' and request.method == 'POST':

            intent = request.POST.get('intent', 'create')

            if intent == 'revoke':

                delegation = get_object_or_404(
                    Delegation,
                    pk=record_id(request),
                    delegator=user
                )

                if not delegation.active_status:
                    raise ValidationError(
                        'This delegation has already been revoked.'
                    )

                delegation.active_status = False
                delegation.save(
                    update_fields=['active_status']
                )

                messages.success(
                    request,
                    'Delegation revoked successfully.'
                )

            elif intent == 'create':

                raw = request.POST.get(
                    'delegate_employee', ''
                ).strip()

                if not raw:
                    raise ValidationError(
                        'Select a delegate manager.'
                    )

                delegate_filter = (
                    Q(employee_id=int(raw))
                    if raw.isdigit()
                    else Q(email__iexact=raw)
                )

                delegate = User.objects.filter(
                    delegate_filter,
                    role='manager',
                    account_status=True
                ).first()

                if delegate is None:
                    raise ValidationError(
                        'Select a valid, active manager.'
                    )

                if delegate.pk == user.pk:
                    raise ValidationError(
                        'You cannot delegate responsibilities to yourself.'
                    )

                start = date_value(
                    request.POST.get('start_date'),
                    'Delegation start'
                )

                end = date_value(
                    request.POST.get('end_date'),
                    'Delegation end'
                )

                today = timezone.localdate()

                if start < today:
                    raise ValidationError(
                        'Delegation cannot start in the past.'
                    )

                if end < start:
                    raise ValidationError(
                        'End date cannot be before start date.'
                    )

                if (end - start).days > 90:
                    raise ValidationError(
                        'Delegation cannot exceed 90 days.'
                    )

                start_datetime = timezone.make_aware(
                    datetime.combine(start, time.min),
                    timezone.get_current_timezone()
                )

                end_datetime = timezone.make_aware(
                    datetime.combine(end, time.max),
                    timezone.get_current_timezone()
                )

                # Prevent overlapping active delegations
                # issued by this manager.
                overlap = Delegation.objects.filter(
                    delegator=user,
                    active_status=True,
                    start_datetime__lte=end_datetime,
                    end_datetime__gte=start_datetime
                ).exists()

                if overlap:
                    raise ValidationError(
                        'You already have an active or scheduled '
                        'delegation covering these dates.'
                    )

                Delegation.objects.create(
                    delegator=user,
                    delegate=delegate,
                    start_datetime=start_datetime,
                    end_datetime=end_datetime,
                    active_status=True
                )

                messages.success(
                    request,
                    'Delegation created successfully.'
                )

            else:
                raise ValidationError(
                    'Invalid delegation action.'
                )

            return redirect(
                'manager:delegation_management'
            )

        
        
        if page in ('timecard_review','time_entry_review','leave_request_review') and request.method=='POST':
            pk=record_id(request);action=request.POST.get('intent')
            if not pk or action not in ('approve','reject'):raise ValidationError('Select a record and decision.')
            
            with transaction.atomic():
                if page=='timecard_review':
                    obj=get_object_or_404(Timecard.objects.select_for_update(),pk=pk,user__in=team(user),status='submitted')
                    obj.status='approved' if action=='approve' else 'rejected';obj.approver_id=user.employee_id;obj.approved_time=timezone.now()
                    obj.save(update_fields=['status','approver_id','approved_time'])
                    obj.entries.update(status=obj.status)
                    post_notification(obj.user,'timecard','Timecard reviewed',f'Timecard #{obj.pk} was {obj.status}.')
                elif page=='time_entry_review':
                    obj=get_object_or_404(TimeEntry.objects.select_for_update(),pk=pk,timecard__user__in=team(user),timecard__status='submitted',status='submitted')
                    obj.status='approved' if action=='approve' else 'rejected';obj.save(update_fields=['status'])
                    post_notification(obj.timecard.user,'timecard','Time entry reviewed',f'Time entry #{obj.pk} was {obj.status}.')                
                else:
                    # Retrieve only pending requests belonging to
                    # employees this manager is authorized to manage.
                    obj = get_object_or_404(
                        LeaveRequest.objects.select_for_update(),
                        pk=pk,
                        user__in=team(user),
                        status='pending'
                    )

                    if action == 'approve':

                        # Validate requested hours.
                        if obj.requested_hours <= 0:
                            raise ValidationError(
                                'Requested leave hours must be greater than zero.'
                            )

                        # Prevent approval of overlapping leave.
                        overlapping_leave = LeaveRequest.objects.filter(
                            user=obj.user,
                            status='approved',
                            start_datetime__lt=obj.end_datetime,
                            end_datetime__gt=obj.start_datetime
                        ).exclude(pk=obj.pk)

                        if overlapping_leave.exists():
                            raise ValidationError(
                                'This employee already has approved leave '
                                'overlapping the requested dates.'
                            )

                        # Retrieve the employee's balance for the
                        # requested leave type and calendar year.
                        balance = (
                            LeaveBalance.objects
                            .select_for_update()
                            .filter(
                                employee=obj.user,
                                leave_type=obj.leave_type,
                                year__year=obj.start_date.year
                            )
                            .first()
                        )

                        if balance is None:
                            raise ValidationError(
                                'No leave balance is allocated for '
                                'this employee, leave type, and year.'
                            )

                        # Calculate remaining leave.
                        available_hours = (
                            balance.hour_balance -
                            (balance.used_balance or 0)
                        )

                        if available_hours < obj.requested_hours:
                            raise ValidationError(
                                'Insufficient leave balance. '
                                f'Available: {available_hours:.2f} hours. '
                                f'Requested: {obj.requested_hours:.2f} hours.'
                            )

                        # Deduct the approved leave hours.
                        balance.used_balance = (
                            balance.used_balance or 0
                        ) + obj.requested_hours

                        balance.save(
                            update_fields=['used_balance']
                        )

                    # Update the leave request.
                    obj.status = (
                        'approved' if action == 'approve'
                        else 'rejected'
                    )

                    obj.reviewed_at = timezone.now()

                    obj.save(
                        update_fields=[
                            'status',
                            'reviewed_at'
                        ]
                    )

                    post_notification(
                        obj.user,
                        'leave',
                        'Leave reviewed',
                        f'Leave #{obj.pk} was {obj.status}.'
                    )

            return redirect('manager:'+{'timecard_review':'pending_timecards','time_entry_review':'pending_time_entries','leave_request_review':'pending_leave_requests'}[page])
        people=team(user);context['employees']=people[:100];context['team_count']=people.count()

        if page == 'proxy_timecard_create':

                    if request.method == 'GET':

                        if (
                            request.GET.get('employee') or
                            request.GET.get('period_start')
                        ):
                            context.update(
                                prepare_proxy_timecard(
                                    user,
                                    request.GET,
                                    people
                                )
                            )
                        else:
                            context['timecard_loaded'] = False

                    elif request.method == 'POST':

                        try:
                            # Recalculate dates and leave from
                            # the database, not from hidden fields.
                            proxy_context = prepare_proxy_timecard(
                                user,
                                request.POST,
                                people
                            )

                            if not proxy_context['timecard_loaded']:
                                raise ValidationError(
                                    'Load a timecard before submitting.'
                                )

                            reason = request.POST.get(
                                'reason', ''
                            ).strip()

                            if not reason:
                                raise ValidationError(
                                    'A reason for proxy submission is required.'
                                )

                            if len(reason) > 2000:
                                raise ValidationError(
                                    'The reason cannot exceed 2000 characters.'
                                )

                            if proxy_context['combined_total'] <= 0:
                                raise ValidationError(
                                    'A submitted timecard must contain '
                                    'worked hours or approved leave.'
                                )

                            raw_employee = proxy_context[
                                'selected_employee'
                            ]

                            target = people.filter(
                                employee_id=int(raw_employee)
                            ).first()

                            if target is None:
                                raise ValidationError(
                                    'Employee is not in your active team.'
                                )

                            # Use the existing timecard service.
                            data = request.POST.copy()
                            data['intent'] = 'submit'

                            card = save_timecard(
                                target,
                                data,
                                proxy=True
                            )

                            messages.success(
                                request,
                                f'Timecard #{card.pk} was submitted '
                                'successfully.'
                            )

                            return redirect(
                                'manager:pending_timecards'
                            )

                        except ValidationError as exc:

                            context['error'] = ' '.join(
                                exc.messages
                            )

                            # Preserve valid entered values
                            # when a submission is rejected.
                            try:
                                context.update(
                                    prepare_proxy_timecard(
                                        user,
                                        request.POST,
                                        people
                                    )
                                )
                            except ValidationError:
                                context['timecard_loaded'] = False
                                context['selected_employee'] = (
                                    request.POST.get('employee', '')
                                )
                                context['period_start'] = (
                                    request.POST.get('period_start', '')
                                )

                            context['reason'] = request.POST.get(
                                'reason', ''
                            )

                            return render(
                                request,
                                'proxy_timecard_create.html',
                                context,
                                status=400
                            )


        if page == 'assigned_employees':

            # Include inactive employees for this page.
            employees = team(
                user,
                include_inactive=True
            )

            search_query = request.GET.get(
                'search', ''
            ).strip()

            status_filter = request.GET.get(
                'status', 'active'
            ).strip()

            # Validate the account status filter.
            if status_filter not in (
                'active',
                'inactive',
                'all'
            ):
                raise ValidationError(
                    'Invalid employee status filter.'
                )

            # Search by employee name, email or ID.
            if search_query:

                search_condition = (
                    Q(first_name__icontains=search_query) |
                    Q(last_name__icontains=search_query) |
                    Q(email__icontains=search_query)
                )

                if search_query.isdigit():
                    search_condition |= Q(
                        employee_id=int(search_query)
                    )

                employees = employees.filter(
                    search_condition
                )

            # Apply account status filter.
            if status_filter == 'active':
                employees = employees.filter(
                    account_status=True
                )

            elif status_filter == 'inactive':
                employees = employees.filter(
                    account_status=False
                )

            employees = employees.order_by(
                'employee_id'
            )

            context['employees'] = employees[:100]
            context['team_count'] = employees.count()

            context['search_filter'] = search_query
            context['status_filter'] = status_filter


        if page in ('manager_dashboard', 'pending_timecards'):

            qs = Timecard.objects.filter(
                user__in=people,
                status='submitted'
            ).select_related('user')

            # Filters apply only to Pending Timecards.
            if page == 'pending_timecards':

                employee_search = request.GET.get(
                    'employee', ''
                ).strip()

                period_start_input = request.GET.get(
                    'period_start', ''
                ).strip()

                # Search employees by email or employee ID.
                if employee_search:
                    employee_filter = Q(
                        user__email__icontains=employee_search
                    )

                    if employee_search.isdigit():
                        employee_filter |= Q(
                            user__employee_id=int(employee_search)
                        )

                    qs = qs.filter(employee_filter)

                # Show timecards whose period includes this date.
                if period_start_input:
                    selected_date = date_value(
                        period_start_input,
                        'Period From'
                    )

                    qs = qs.filter(
                        period_start__date__lte=selected_date,
                        period_end__date__gte=selected_date
                    )

                context['employee_filter'] = employee_search
                context['period_start_filter'] = period_start_input

            qs = qs.order_by('-submitted_at', '-timecard_id')

            context['timecards'] = qs[:100]
            context['pending_count'] = qs.count()

        if page in ('manager_dashboard', 'pending_leave_requests'):

            qs = LeaveRequest.objects.filter(
                user__in=people,
                status='pending'
            ).select_related('user')

            if page == 'pending_leave_requests':

                employee_search = request.GET.get(
                    'employee', ''
                ).strip()

                leave_type_filter = request.GET.get(
                    'leave_type', 'all'
                ).strip()

                # Filter by employee email or employee ID.
                if employee_search:
                    employee_query = Q(
                        user__email__icontains=employee_search
                    )

                    if employee_search.isdigit():
                        employee_query |= Q(
                            user__employee_id=int(employee_search)
                        )

                    qs = qs.filter(employee_query)

                # Filter by leave type.
                if leave_type_filter and leave_type_filter != 'all':
                    qs = qs.filter(
                        leave_type=leave_type_filter
                    )

                context['employee_filter'] = employee_search
                context['leave_type_filter'] = leave_type_filter

            qs = qs.order_by('-start_datetime')

            context['leave_requests'] = qs[:100]
            context['pending_leave_count'] = qs.count()
  
        if page == 'manager_dashboard':

            # Pending individual time entries.
            pending_entries = TimeEntry.objects.filter(
                timecard__user__in=people,
                timecard__status='submitted',
                status='submitted'
            )

            context['pending_entry_count'] = pending_entries.count()

            # Recently updated team timecards.
            recent_timecards = (
                Timecard.objects
                .filter(user__in=people)
                .select_related('user')
                .order_by('-timecard_id')[:10]
            )

            # Recently created team leave requests.
            recent_leaves = (
                LeaveRequest.objects
                .filter(user__in=people)
                .select_related('user')
                .order_by('-created_at', '-leave_id')[:10]
            )

            activities = []

            for card in recent_timecards:
                activities.append({
                    'employee': card.user,
                    'activity': 'Timecard',
                    'date': (
                        card.submitted_at
                        or card.created_at
                        or card.period_start
                    ),
                    'status': card.status,
                    'record_id': card.pk,
                    'type': 'timecard',
                })

            for leave in recent_leaves:
                activities.append({
                    'employee': leave.user,
                    'activity': 'Leave Request',
                    'date': leave.created_at,
                    'status': leave.status,
                    'record_id': leave.pk,
                    'type': 'leave',
                })

            # Normalize only for sorting; do not change
            # the stored database timestamps.
            from datetime import timezone as dt_timezone

            def activity_sort_key(item):
                value = item['date']

                if value is None:
                    return float('-inf')

                if timezone.is_naive(value):
                    value = timezone.make_aware(
                        value,
                        dt_timezone.utc
                    )

                return value.timestamp()

            activities.sort(
                key=activity_sort_key,
                reverse=True
            )

            context['recent_activities'] = activities[:10]

        if page=='pending_time_entries':context['time_entries']=TimeEntry.objects.filter(timecard__user__in=people,status='submitted')[:100]
        
        if page == 'timecard_review':
            pk = record_id(request)

            if pk:
                card = get_object_or_404(
                    Timecard.objects.select_related('user'),
                    pk=pk,
                    user__in=people
                )

                context['timecard'] = card

                context['daily_entries'] = (
                    TimeEntry.objects
                    .filter(timecard=card)
                    .order_by('work_date', 'time_entry_id')
                )


        if page=='time_entry_review' and record_id(request):context['entry']=get_object_or_404(TimeEntry,pk=record_id(request),timecard__user__in=people)
        
        if page == 'leave_request_review':

            pk = record_id(request)

            if pk:
                leave = get_object_or_404(
                    LeaveRequest.objects.select_related('user'),
                    pk=pk,
                    user__in=people
                )

                context['leave_request'] = leave

                balance = LeaveBalance.objects.filter(
                    employee=leave.user,
                    leave_type=leave.leave_type,
                    year__year=leave.start_date.year
                ).first()

                context['available_balance'] = (
                    balance.available_hours if balance else None
                )

                # Check for other approved leave requests
                # overlapping the selected request.
                overlapping_leaves = LeaveRequest.objects.filter(
                    user=leave.user,
                    status='approved',
                    start_datetime__lt=leave.end_datetime,
                    end_datetime__gt=leave.start_datetime
                ).exclude(pk=leave.pk)

                context['other_approved_leave'] = (
                    overlapping_leaves.count()
                )


        if page == 'delegation_management':
            context['delegations'] = (
                Delegation.objects
                .filter(delegator=user)
                .select_related('delegate')
                .order_by('-start_datetime')[:100]
            )

            context['eligible_managers'] = (
                User.objects
                .filter(
                    role='manager',
                    account_status=True
                )
                .exclude(pk=user.pk)
                .order_by('first_name', 'last_name')
            )

            context['current_time'] = timezone.now()

        if page == 'reports':

            context['report_rows'] = []
            context['report_generated'] = False

            if request.method == 'POST':

                report_type = request.POST.get(
                    'report_type', 'timecards'
                )

                start = date_value(
                    request.POST.get('date_from'),
                    'Start date'
                )

                end = date_value(
                    request.POST.get('date_to'),
                    'End date'
                )

                employee_search = request.POST.get(
                    'employee', ''
                ).strip()

                status_filter = request.POST.get(
                    'status', 'all'
                )

                allowed_types = (
                    'timecards',
                    'hours',
                    'leave',
                    'approvals'
                )

                allowed_statuses = (
                    'all',
                    'approved',
                    'submitted',
                    'rejected',
                    'pending'
                )

                if report_type not in allowed_types:
                    raise ValidationError(
                        'Invalid report type.'
                    )

                if status_filter not in allowed_statuses:
                    raise ValidationError(
                        'Invalid status filter.'
                    )

                if end < start:
                    raise ValidationError(
                        'End date cannot be before start date.'
                    )

                # Restrict all reports to authorized employees.
                report_people = people

                if employee_search:

                    employee_query = Q(
                        email__icontains=employee_search
                    )

                    if employee_search.isdigit():
                        employee_query |= Q(
                            employee_id=int(employee_search)
                        )

                    report_people = report_people.filter(
                        employee_query
                    )

                rows = []

                # -------------------------------------
                # Timecard Summary / Approval Status
                # -------------------------------------
                if report_type in ('timecards', 'approvals'):

                    cards = Timecard.objects.filter(
                        user__in=report_people,
                        period_start__date__lte=end,
                        period_end__date__gte=start
                    ).select_related('user')

                    if status_filter != 'all':
                        cards = cards.filter(
                            status=status_filter
                        )

                    for card in cards:

                        rows.append({
                            'employee': card.user,
                            'period': (
                                f'{card.period_start:%b %d, %Y} - '
                                f'{card.period_end:%b %d, %Y}'
                            ),
                            'work_hours': card.total_hours,
                            'leave_hours': None,
                            'status': card.status,
                        })

                # -------------------------------------
                # Hours Worked
                # -------------------------------------
                elif report_type == 'hours':

                    entries = TimeEntry.objects.filter(
                        timecard__user__in=report_people,
                        work_date__gte=start,
                        work_date__lte=end
                    ).select_related(
                        'timecard__user'
                    )

                    if status_filter != 'all':
                        entries = entries.filter(
                            status=status_filter
                        )

                    for entry in entries:

                        rows.append({
                            'employee': entry.timecard.user,
                            'period': entry.work_date,
                            'work_hours': entry.hours_worked,
                            'leave_hours': None,
                            'status': entry.status,
                        })

                # -------------------------------------
                # Leave Summary
                # -------------------------------------
                elif report_type == 'leave':

                    leaves = LeaveRequest.objects.filter(
                        user__in=report_people,
                        start_datetime__date__lte=end,
                        end_datetime__date__gte=start
                    ).select_related('user')

                    if status_filter != 'all':
                        leaves = leaves.filter(
                            status=status_filter
                        )

                    for leave in leaves:

                        rows.append({
                            'employee': leave.user,
                            'period': (
                                f'{leave.start_datetime:%b %d, %Y} - '
                                f'{leave.end_datetime:%b %d, %Y}'
                            ),
                            'work_hours': None,
                            'leave_hours': leave.requested_hours,
                            'status': leave.status,
                        })

                context['report_rows'] = rows
                context['report_generated'] = True

                context['report_type'] = report_type
                context['date_from'] = str(start)
                context['date_to'] = str(end)
                context['employee_filter'] = employee_search
                context['status_filter'] = status_filter

                context['report_count'] = len(rows)

                context['total_work_hours'] = sum(
                    row['work_hours'] or 0
                    for row in rows
                )

                context['total_leave_hours'] = sum(
                    row['leave_hours'] or 0
                    for row in rows
                )

            context['reports'] = []

        if page=='report_details':context['error']='Saved reports are not supported by the supplied database schema.'
        return render(request,f'{page}.html',context)
    except (ValidationError,ValueError) as exc:
        context['error']=' '.join(exc.messages) if isinstance(exc,ValidationError) else str(exc)
        return render(request,f'{page}.html',context,status=400)

def make_view(name):
    def handler(request):return page(request,name)
    handler.__name__=f'{name}_view';return handler

@role_required('manager')
def page_with_id(request,name,pk):
    request.GET=request.GET.copy();request.GET['id']=str(pk);return page(request,name)
