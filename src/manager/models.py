from django.conf import settings
from django.db import models

# To represent temporary delegation of approval/rejection responsibilities between managers.
class Delegation(models.Model):
    delegation_id = models.BigAutoField(primary_key=True)
    delegator = models.ForeignKey(settings.AUTH_USER_MODEL, to_field='employee_id', db_column='manager_id', related_name='delegations_given', on_delete=models.DO_NOTHING)
    delegate = models.ForeignKey(settings.AUTH_USER_MODEL, to_field='employee_id', db_column='delegate_id', related_name='delegations_received', on_delete=models.DO_NOTHING)
    # Set delegation validity and activation status.
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    active_status = models.BooleanField()
    @property
    def start_date(self): return self.start_datetime.date()
    @property
    def end_date(self): return self.end_datetime.date()
    class Meta:
        # Map to the existing Supabase table without Django managing its schema.
        managed=False
        db_table='delegations'
        ordering=['-start_datetime']
