from django.apps import AppConfig

# Configure the employee app and set its default primary key type.
class EmployeeConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'employee'
