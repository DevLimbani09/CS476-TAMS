"""Handle timecard saves, leave requests, and shift tracking."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Timecard, TimeEntry, LeaveRequest, LeaveBalance, TimeTrackingSession
from shared.models import Notification
from django.db.models import Q

def date_value(value, field):
    try: return date.fromisoformat(str(value))
    except (ValueError, TypeError): raise ValidationError(f'{field} must be YYYY-MM-DD.')

def as_datetime(value, field):
    try:
        dt=datetime.fromisoformat(str(value))
        return dt
    except (ValueError, TypeError): raise ValidationError(f'{field} must be a valid date/time.')

def start_of(day): return datetime.combine(day,time.min)
def end_of(day): return datetime.combine(day,time.max.replace(microsecond=0))

def hours_value(value, field, maximum=24):
    try: result=Decimal(str(value or '0'))
    except InvalidOperation: raise ValidationError(f'{field} must be numeric.')
    if not result.is_finite() or not 0 <= result <= maximum: raise ValidationError(f'{field} must be between 0 and {maximum}.')
    return result

def post_notification(user,kind,title,message):
    if not user or not user.account_status:return
    def send():
        Notification.objects.create(user=user,title=str(title)[:255],message=str(message)[:255],notification_type=kind,is_read=False,created_at=timezone.now())
        # Send the notification only after the database changes are saved.
    transaction.on_commit(send)


def approved_leave_for_period(user, start, end):
    """
    Return approved leave hours grouped by calendar date.
    """
    leave_by_date = {}

    requests = LeaveRequest.objects.filter(
        user=user,
        status='approved',
        start_datetime__date__lte=end,
        end_datetime__date__gte=start
    )

    for leave in requests:
        daily = leave.daily_leave_hours or {}

        for day, raw_hours in daily.items():
            leave_date = date_value(day, 'Approved leave date')

            if not start <= leave_date <= end:
                continue

            hours = hours_value(
                raw_hours,
                f'Approved leave for {day}'
            )

            record = leave_by_date.setdefault(
                day,
                {
                    'hours': 0.0,
                    'type': leave.leave_type
                }
            )

            record['hours'] += float(hours)

    return leave_by_date


def entries_from_post(data, start, end, approved_leave=None):
    """
    Read seven daily work-hour entries without requiring
    shift start and end timestamps.
    """
    approved_leave = approved_leave or {}
    entries = []

    if (end - start).days != 6:
        raise ValidationError(
            'A weekly timecard must cover exactly seven days.'
        )

    for n in range(1, 8):
        expected_day = start + timedelta(days=n - 1)

        posted_day = date_value(
            data.get(f'work_date_{n}'),
            f'Work date {n}'
        )

        if posted_day != expected_day:
            raise ValidationError(
                f'Day {n} must be {expected_day.isoformat()}.'
            )

        worked = hours_value(
            data.get(f'work_hours_{n}'),
            f'Work hours {n}'
        )

        if worked != worked.quantize(Decimal('0.01')):
            raise ValidationError(
                f'Work hours for Day {n} must have '
                'at most two decimal places.'
            )

        leave_record = approved_leave.get(
            expected_day.isoformat(),
            {}
        )

        leave_hours = Decimal(
            str(leave_record.get('hours', 0))
        )

        if worked + leave_hours > 24:
            raise ValidationError(
                f'Day {n}: work hours and approved leave '
                'cannot exceed 24 hours combined.'
            )

        entries.append({
            'work_date': expected_day,
            'start_datetime': None,
            'end_datetime': None,
            'break_minutes': 0,
            'hours_worked': float(worked),
            'description': (
                data.get(f'entry_notes_{n}') or ''
            )[:255],
            'status': 'draft'
        })

    return entries

@transaction.atomic
def save_timecard(user, data, timecard=None, proxy=False):
    start = date_value(
        data.get('period_start'),
        'Period start'
    )

    end = start + timedelta(days=6)

    posted_end = data.get('period_end')

    if posted_end and date_value(
        posted_end, 'Period end'
    ) != end:
        raise ValidationError(
            'Pay period end must be exactly six days after the start.'
        )

    intent = data.get('intent', 'draft')

    if intent not in ('draft', 'submit'):
        raise ValidationError('Invalid timecard action.')

    status = 'submitted' if intent == 'submit' else 'draft'

    approved_leave = approved_leave_for_period(
        user, start, end
    )

    entries = entries_from_post(
        data, start, end, approved_leave
    )

    work_total = sum(
        Decimal(str(entry['hours_worked']))
        for entry in entries
    )

    leave_total = sum(
        Decimal(str(record['hours']))
        for record in approved_leave.values()
    )

    if status == 'submitted' and work_total + leave_total <= 0:
        raise ValidationError(
            'A submitted timecard must contain worked '
            'hours or approved leave.'
        )

    approver = user.manager

    if approver is None:
        raise ValidationError(
            'A manager must be assigned before '
            'saving a timecard.'
        )

    now = timezone.now()

    if timecard:
        card = Timecard.objects.select_for_update().get(
            pk=timecard.pk,
            user=user
        )

        if card.status not in ('draft', 'rejected'):
            raise ValidationError(
                'Only draft or rejected timecards can be edited.'
            )

    else:
        if Timecard.objects.filter(
            user=user,
            period_start=start_of(start),
            period_end=end_of(end)
        ).exists():
            raise ValidationError(
                'A timecard already exists for this period.'
            )

        card = Timecard(user=user)
        card.created_at = now

    card.period_start = start_of(start)
    card.period_end = end_of(end)

    card.status = status
    card.stored_total_hours = work_total
    card.approver_id = approver.employee_id

    if status == 'submitted':
        card.submitted_at = now
        card.submission_date = now
    else:
        card.submitted_at = None
        card.submission_date = None

    card.approved_time = None

    card.save()
    # Replace the old daily entries with the seven rows from the form.
    card.entries.all().delete()

    for entry in entries:
        entry['status'] = status

    TimeEntry.objects.bulk_create([
        TimeEntry(timecard=card, **entry)
        for entry in entries
    ])

    if status == 'submitted':
        post_notification(
            approver,
            'timecard',
            'Timecard submitted',
            f'Timecard #{card.pk} needs review.'
        )

    return card


def daily_leave_from_post(data, start, end):
    """
    Read and validate individual leave hours for every
    calendar date in the requested leave period.
    """
    if (end - start).days > 365:
        raise ValidationError(
            'Leave requests cannot span more than 366 days.'
        )

    daily_hours = {}
    total = Decimal('0.00')

    current = start

    while current <= end:
        key = current.isoformat()
        field = f'leave_hours_{key}'

        if field not in data:
            raise ValidationError(
                f'Leave hours are missing for {key}.'
            )

        hours = hours_value(
            data.get(field),
            f'Leave hours for {key}'
        )

        # Match the database's two-decimal precision.
        if hours != hours.quantize(Decimal('0.01')):
            raise ValidationError(
                f'Leave hours for {key} must have at most '
                'two decimal places.'
            )

        daily_hours[key] = float(hours)
        total += hours

        current += timedelta(days=1)

    if total <= 0:
        raise ValidationError(
            'Enter leave hours for at least one day.'
        )

    return daily_hours, total



def get_available_leave_hours(user, leave_type, year):
    """
    Return the employee's available paid leave hours,
    excluding hours already reserved by pending requests.
    """

    balance = LeaveBalance.objects.filter(
        employee_id=user.employee_id,
        leave_type=leave_type,
        year__year=year
    ).first()

    if balance is None:
        return Decimal('0.00')

    allocated = Decimal(str(balance.hour_balance))
    used = Decimal(str(balance.used_balance or 0))

    available = allocated - used

    # Reserve hours already requested but awaiting approval.
    pending_requests = LeaveRequest.objects.filter(
        user=user,
        leave_type=leave_type,
        status='pending',
        start_datetime__year=year
    )

    pending_hours = sum(
        (
            Decimal(str(request.requested_hours or 0))
            for request in pending_requests
        ),
        Decimal('0.00')
    )

    return max(
        Decimal('0.00'),
        available - pending_hours
    )



def calculate_leave_allocation(requested, available):
    """
    Calculate paid and unpaid hours without changing
    the employee's actual leave balance.
    """
    paid = min(requested, available)
    unpaid = requested - paid

    return {
        'requested_hours': requested,
        'paid_hours': paid,
        'unpaid_hours': unpaid,
        'remaining_balance': max(
            Decimal('0.00'),
            available - paid
        ),
    }

@transaction.atomic
def create_leave(user, data):
    """
    Create a leave request only when the employee
    has sufficient available leave hours.
    """

    kind = (data.get('leave_type') or '').strip()

    valid_types = (
        'Vacation',
        'Sick',
        'Personal',
    )

    if kind not in valid_types:
        raise ValidationError('Invalid leave type.')


    start = date_value(
        data.get('start_date'),
        'Start date'
    )

    end = date_value(
        data.get('end_date'),
        'End date'
    )

    if end < start:
        raise ValidationError(
            'End date must not precede start date.'
        )

    if start.year != end.year:
        raise ValidationError(
            'Leave requests cannot cross calendar years. '
            'Please submit separate requests for each year.'
        )

    # Validate daily leave hours and calculate the total.
    daily_hours, total_hours = daily_leave_from_post(
        data,
        start,
        end
    )

      # Lock the balance so two requests for the same leave type can't both use the same hours.
    balance = LeaveBalance.objects.select_for_update().filter(
        employee_id=user.employee_id,
        leave_type=kind,
        year__year=start.year
    ).first()

    if balance is None:
        raise ValidationError(
            f'No {kind} leave balance has been assigned for {start.year}.'
        )

    available_hours = get_available_leave_hours(
        user,
        kind,
        start.year
    )

    # Block requests that exceed the available balance.
    if total_hours > available_hours:
        raise ValidationError(
            f'Insufficient leave balance. '
            f'Available: {available_hours:.2f} hours. '
            f'Requested: {total_hours:.2f} hours. '
            f'Please reduce your requested leave hours.'
        )

    # Prevent overlapping pending or approved leave.
    overlapping = LeaveRequest.objects.filter(
        user=user,
        status__in=['pending', 'approved'],
        start_datetime__lte=end_of(end),
        end_datetime__gte=start_of(start)
    ).exists()

    if overlapping:
        raise ValidationError(
            'An overlapping leave request already exists.'
        )

    now = timezone.now()

    leave = LeaveRequest.objects.create(
        user=user,
        leave_type=kind,
        start_datetime=start_of(start),
        end_datetime=end_of(end),
        requested_hours=float(total_hours),
        daily_leave_hours=daily_hours,
        paid_hours=None,
        unpaid_hours=None,
        status='pending',
        reviewed_at=None,
        created_at=now
    )

    post_notification(
        user.manager,
        'leave',
        'Leave requested',
        f'Leave request #{leave.pk} needs review.'
    )

    return leave


from django.db import IntegrityError


@transaction.atomic
def start_shift(user):
    """
    Start a new tracking session for the employee.
    """

    # Check whether an active session already exists.
    active_session = TimeTrackingSession.objects.filter(
        user=user,
        status='running'
    ).first()

    if active_session:
        raise ValidationError(
            'You already have an active shift.'
        )

    now = timezone.now()

    try:
     
        session = TimeTrackingSession.objects.create(
            user=user,
            start_datetime=now,
            end_datetime=None,
            break_minutes=0,
            hours_worked=0,
            status='running',
            created_at=now
        )

    except IntegrityError:
        raise ValidationError(
            'You already have an active shift.'
        )

    return session


@transaction.atomic
def end_shift(user):
    """
    End the employee's currently running shift.
    """

    session = (
        TimeTrackingSession.objects
        .select_for_update()
        .filter(
            user=user,
            status='running'
        )
        .first()
    )

    if session is None:
        raise ValidationError(
            'You do not have an active shift.'
        )

    now = timezone.now()

    # Calculate the duration using server timestamps.
    duration = now - session.start_datetime

    total_minutes = duration.total_seconds() / 60

    worked_minutes = total_minutes - session.break_minutes

    if worked_minutes < 0:
        raise ValidationError(
            'Break duration cannot exceed shift duration.'
        )

    hours = round(worked_minutes / 60, 2)

    session.end_datetime = now
    session.hours_worked = hours
    session.status = 'completed'

    session.save(
        update_fields=[
            'end_datetime',
            'hours_worked',
            'status'
        ]
    )

    return session
