from django.contrib.auth.base_user import BaseUserManager

class UserManager(BaseUserManager):

    def create_user(
        self,
        email,
        employee_id,
        password=None,
        **extra_fields
    ):
        if not email:
            raise ValueError("Email is required.")

        if employee_id is None:
            raise ValueError("Employee ID is required.")

        email = self.normalize_email(email).strip().lower()

        user = self.model(
            email=email,
            employee_id=employee_id,
            **extra_fields
        )

        user.set_password(password)
        user.save(using=self._db)

        return user