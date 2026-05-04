from django.db import migrations, models


def add_login_totvs_column(apps, schema_editor):
    table_name = "colaboradores"
    connection = schema_editor.connection
    existing_tables = set(connection.introspection.table_names())
    if table_name not in existing_tables:
        return

    with connection.cursor() as cursor:
        columns = {
            row[1].lower()
            for row in connection.introspection.get_table_description(cursor, table_name)
        }
        if "login_totvs" not in columns:
            schema_editor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN login_totvs varchar(150)"
            )


def copy_login_ad_to_login_totvs(apps, schema_editor):
    existing_tables = set(schema_editor.connection.introspection.table_names())
    if "colaboradores" not in existing_tables:
        return
    schema_editor.execute(
        """
        UPDATE colaboradores
        SET login_totvs = login_ad
        WHERE (login_totvs IS NULL OR TRIM(login_totvs) = '')
          AND login_ad IS NOT NULL
          AND TRIM(login_ad) <> ''
        """
    )


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(add_login_totvs_column, migrations.RunPython.noop),
                migrations.RunPython(copy_login_ad_to_login_totvs, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="Colaborador",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("nome", models.CharField(max_length=255)),
                        ("email", models.EmailField(blank=True, max_length=254, null=True)),
                        ("login_ad", models.CharField(blank=True, max_length=150, null=True)),
                        ("login_totvs", models.CharField(blank=True, max_length=150, null=True)),
                        ("departamento", models.CharField(blank=True, max_length=255, null=True)),
                        ("gestor", models.CharField(blank=True, max_length=255, null=True)),
                        ("ativo", models.BooleanField(default=True)),
                        ("created_at", models.DateTimeField(blank=True, null=True)),
                        ("updated_at", models.DateTimeField(blank=True, null=True)),
                    ],
                    options={
                        "verbose_name": "Colaborador",
                        "verbose_name_plural": "Colaboradores",
                        "db_table": "colaboradores",
                        "ordering": ["nome"],
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="Ferias",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("data_saida", models.DateField(blank=True, null=True)),
                        ("data_retorno", models.DateField(blank=True, null=True)),
                        ("mes_ref", models.IntegerField(blank=True, null=True)),
                        ("ano_ref", models.IntegerField(blank=True, null=True)),
                        ("created_at", models.DateTimeField(blank=True, null=True)),
                        ("updated_at", models.DateTimeField(blank=True, null=True)),
                        (
                            "colaborador",
                            models.ForeignKey(
                                db_column="colaborador_id",
                                on_delete=models.DO_NOTHING,
                                related_name="ferias_registros",
                                to="people.colaborador",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Evento de ferias",
                        "verbose_name_plural": "Eventos de ferias",
                        "db_table": "ferias",
                        "ordering": ["-ano_ref", "-mes_ref", "-data_saida"],
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="Acesso",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("sistema", models.CharField(max_length=150)),
                        ("status", models.CharField(blank=True, max_length=50, null=True)),
                        ("created_at", models.DateTimeField(blank=True, null=True)),
                        ("updated_at", models.DateTimeField(blank=True, null=True)),
                        (
                            "colaborador",
                            models.ForeignKey(
                                db_column="colaborador_id",
                                on_delete=models.DO_NOTHING,
                                related_name="acessos_registros",
                                to="people.colaborador",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Acesso",
                        "verbose_name_plural": "Acessos",
                        "db_table": "acessos",
                        "ordering": ["colaborador__nome", "sistema"],
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="SyncLog",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("tipo_sync", models.CharField(max_length=100)),
                        ("status", models.CharField(max_length=30)),
                        ("total_registros", models.IntegerField(blank=True, null=True)),
                        ("total_abas", models.IntegerField(blank=True, null=True)),
                        ("mensagem", models.TextField(blank=True, null=True)),
                        ("arquivo_hash", models.CharField(blank=True, max_length=64, null=True)),
                        ("detalhes", models.TextField(blank=True, null=True)),
                        ("created_at", models.DateTimeField(blank=True, null=True)),
                    ],
                    options={
                        "verbose_name": "Log de sincronizacao",
                        "verbose_name_plural": "Logs de sincronizacao",
                        "db_table": "sync_logs",
                        "ordering": ["-created_at"],
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
