from django.db import models
from django.utils import timezone
from django.contrib.auth.models import AbstractBaseUser
from .managers import UserManager


class User(AbstractBaseUser):
    last_login = None
    user_id = models.BigAutoField(primary_key=True)
    employee_id = models.BigIntegerField(unique=True)
    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255)
    contact_number = models.CharField(max_length=255, null=True, blank=True)
    role = models.CharField(max_length=255, null=True, blank=True, default="employee")
    employement_type = models.CharField(max_length=255, null=True, blank=True)
    # DB manager_id is an employee_id, NOT a user_id; no SQL FK declared.
    manager = models.ForeignKey(
        "self",
        to_field="employee_id",
        db_column="manager_id",
        related_name="employees",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
    )
    account_status = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    must_change_password = models.BooleanField(null=True, blank=True, default=False)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["employee_id"]
    objects = UserManager()

    @property
    def is_active(self):
        return self.account_status

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def get_short_name(self):
        return self.first_name or self.email

    def __str__(self):
        return self.email

    class Meta:
        managed = False
        db_table = "users"
