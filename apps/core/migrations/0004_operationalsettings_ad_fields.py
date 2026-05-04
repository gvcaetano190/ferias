from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_operationalsettings_ninja_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="operationalsettings",
            name="ad_server",
            field=models.CharField(
                blank=True,
                help_text="Servidor/controlador de dominio usado pelos scripts do Active Directory. Exemplo: dc01.empresa.local",
                max_length=255,
            ),
        ),
        migrations.AddField(
            model_name="operationalsettings",
            name="ad_vpn_group",
            field=models.CharField(
                default="Printi_Acesso",
                help_text="Nome do grupo AD usado para identificar o acesso VPN.",
                max_length=255,
            ),
        ),
    ]
