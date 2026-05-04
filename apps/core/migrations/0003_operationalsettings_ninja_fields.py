from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_operationalsettings_auto_start_scheduler_with_server"),
    ]

    operations = [
        migrations.AddField(
            model_name="operationalsettings",
            name="ninja_base_url",
            field=models.URLField(blank=True, default="https://app.ninjarmm.com"),
        ),
        migrations.AddField(
            model_name="operationalsettings",
            name="ninja_credential_key",
            field=models.CharField(blank=True, max_length=120, unique=True),
        ),
    ]
