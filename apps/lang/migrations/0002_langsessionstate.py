from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lang", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="LangSessionState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_key", models.CharField(db_index=True, max_length=255)),
                ("session_key", models.CharField(blank=True, db_index=True, default="", max_length=255)),
                ("pending_tool", models.CharField(blank=True, default="", max_length=100)),
                ("pending_arguments_json", models.JSONField(blank=True, default=dict)),
                ("pending_candidates_json", models.JSONField(blank=True, default=list)),
                ("prompt_text", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "lang_session_states", "ordering": ["-updated_at"]},
        ),
    ]
