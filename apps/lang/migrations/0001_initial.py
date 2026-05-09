from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="LangMemory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_key", models.CharField(db_index=True, max_length=255)),
                ("session_key", models.CharField(blank=True, db_index=True, default="", max_length=255)),
                ("memory_type", models.CharField(choices=[("semantic", "Semantica"), ("episodic", "Episodica"), ("procedural", "Procedural"), ("preference", "Preferencia")], db_index=True, default="semantic", max_length=40)),
                ("category", models.CharField(db_index=True, max_length=100)),
                ("content", models.TextField()),
                ("normalized_content", models.TextField(blank=True, default="")),
                ("importance", models.PositiveSmallIntegerField(default=3)),
                ("confidence", models.FloatField(default=1.0)),
                ("source_message", models.TextField(blank=True, default="")),
                ("metadata_json", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("last_accessed_at", models.DateTimeField(blank=True, null=True)),
                ("access_count", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"db_table": "lang_memories", "ordering": ["-importance", "-confidence", "-updated_at"]},
        ),
        migrations.CreateModel(
            name="LangConversationLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_key", models.CharField(db_index=True, max_length=255)),
                ("session_key", models.CharField(blank=True, db_index=True, default="", max_length=255)),
                ("input_text", models.TextField()),
                ("retrieved_memories_json", models.JSONField(blank=True, default=list)),
                ("retrieved_docs_json", models.JSONField(blank=True, default=list)),
                ("model_response_json", models.JSONField(blank=True, default=dict)),
                ("tool_calls_json", models.JSONField(blank=True, default=list)),
                ("final_answer", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"db_table": "lang_conversation_logs", "ordering": ["-created_at"]},
        ),
    ]
