"""Map employee records to the existing tables in Supabase."""
from django.db import models
from django.conf import settings

class Timecard(models.Model):
    timecard_id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, to_field='employee_id', db_column='employee_id', related_name='timecards', on_delete=models.DO_NOTHING)
    submitted_at = models.DateTimeField(null=True)
    stored_total_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        db_column='total_hours'
    )

    approved_time = models.DateTimeField(null=True)
    # The database column is spelled "submisson_date".
    submission_date = models.DateTimeField(
        db_column='submisson_date',
        null=True
    )
    period_start = models.DateTimeField(db_column='start_period')
    period_end = models.DateTimeField(db_column='end_period')
        # The database column is spelled "satus", so keep that spelling in db_column.
    status = models.CharField(max_length=255, db_column='satus')
  
    approver_id = models.BigIntegerField()
    
    created_at = models.DateTimeField(db_column='creation_date', null=True)
    @property
    def total_hours(self): return self.stored_total_hours
    @property
    def reviewed_at(self): return self.approved_time
    @property
    def reviewed_by(self):
        from authentication.models import User
        return User.objects.filter(employee_id=self.approver_id).first()
    class Meta:
        managed = False
        db_table = 'timecards'
        ordering = ['-period_start', '-timecard_id']

class TimeEntry(models.Model):
    time_entry_id = models.BigAutoField(primary_key=True)
    timecard = models.ForeignKey(Timecard, db_column='timecard_id', related_name='entries', on_delete=models.DO_NOTHING)
    work_date = models.DateField(null=True)
    start_datetime = models.DateTimeField(null=True)
    end_datetime = models.DateTimeField(null=True)
    break_minutes = models.FloatField()
    hours_worked = models.FloatField()
    description = models.CharField(max_length=255)
    status = models.CharField(max_length=255)
    @property
    def work_hours(self): return self.hours_worked
    @property
    def leave_hours(self): return 0
    @property
    def notes(self): return self.description
    class Meta:
        managed = False
        db_table = 'time_entries'
        ordering = ['work_date', 'time_entry_id']

class LeaveRequest(models.Model):
    leave_id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, to_field='employee_id', db_column='employee_id', related_name='leave_requests', on_delete=models.DO_NOTHING)
    leave_type = models.CharField(max_length=255)
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    requested_hours = models.FloatField(db_column='leave_hours')
    status = models.CharField(max_length=255)
    reviewed_at = models.DateTimeField(db_column='approved_datetime')
        # Store the hours for each date so one request can cover several days.
    daily_leave_hours = models.JSONField(
        null=True,
        blank=True
    )

    paid_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    unpaid_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )
    @property
    def start_date(self): return self.start_datetime.date()
    @property
    def end_date(self): return self.end_datetime.date()
    class Meta:
        managed=False
        db_table='leave_requests'
        ordering=['-created_at','-leave_id']



class LeaveBalance(models.Model):
    balance_id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column='employee_id',
        to_field='employee_id',
        related_name='time_off_balances',
    )
    leave_type = models.CharField(max_length=100)
    year = models.DateTimeField(null=True, blank=True)
    hour_balance = models.FloatField()
    used_balance = models.FloatField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'time_off_balances'

    @property
    def available_hours(self):
        return self.hour_balance - (self.used_balance or 0)


class TimeTrackingSession(models.Model):
    session_id = models.BigAutoField(primary_key=True)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        to_field='employee_id',
        db_column='employee_id',
        related_name='tracking_sessions',
        on_delete=models.DO_NOTHING
    )

    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField(null=True, blank=True)

    break_minutes = models.FloatField(default=0)
    hours_worked = models.FloatField(default=0)

    status = models.CharField(
        max_length=50,
        default='running'
    )

    created_at = models.DateTimeField()
    
    category = models.CharField(
        max_length=50,
        default='work'
    )

    description = models.CharField(
        max_length=255,
        default=''
    )

    project_name = models.CharField(
        max_length=255,
        null=True,
        blank=True
    )

    class Meta:
        managed = False
        db_table = 'time_tracking_sessions'
        ordering = ['-start_datetime', '-session_id']
