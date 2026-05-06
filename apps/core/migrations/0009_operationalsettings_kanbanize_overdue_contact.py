from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_operationalsettings_kanbanize_person_name_field_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="operationalsettings",
            name="kanbanize_overdue_contact",
            field=models.CharField(
                blank=True,
                help_text="Numero da pessoa a ser mencionada no WhatsApp para cobranca de devolucao pendente.",
                max_length=40,
            ),
        ),
    ]
