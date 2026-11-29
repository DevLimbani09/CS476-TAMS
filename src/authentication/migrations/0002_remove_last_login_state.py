from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('authentication', '0001_initial')]
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.RemoveField(model_name='user', name='last_login')],
            database_operations=[],
        ),
    ]
