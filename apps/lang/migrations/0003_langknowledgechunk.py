from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lang", "0002_langsessionstate"),
    ]

    operations = [
        migrations.CreateModel(
            name="LangKnowledgeChunk",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source", models.CharField(db_index=True, max_length=500)),
                ("title", models.CharField(blank=True, db_index=True, default="", max_length=255)),
                ("text", models.TextField()),
                ("source_type", models.CharField(blank=True, db_index=True, default="", max_length=80)),
                ("tags_json", models.JSONField(blank=True, default=list)),
                ("checksum", models.CharField(db_index=True, max_length=64, unique=True)),
                ("chunk_index", models.PositiveIntegerField(default=0)),
                ("embedding_model", models.CharField(blank=True, default="", max_length=255)),
                ("embedding_json", models.JSONField(blank=True, default=list)),
                ("metadata_json", models.JSONField(blank=True, default=dict)),
                ("source_updated_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
            ],
            options={"db_table": "lang_knowledge_chunks", "ordering": ["source", "chunk_index"]},
        ),
    ]
