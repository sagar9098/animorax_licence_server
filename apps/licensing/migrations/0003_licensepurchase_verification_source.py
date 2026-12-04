import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("licensing", "0002_alter_licenseproduct_maximum_production_activations"),
    ]

    operations = [
        migrations.AlterField(
            model_name="licenseproduct",
            name="envato_item_id",
            field=models.PositiveBigIntegerField(
                blank=True,
                null=True,
                unique=True,
                validators=[django.core.validators.MinValueValidator(1)],
            ),
        ),
        migrations.AddField(
            model_name="licensepurchase",
            name="verification_source",
            field=models.CharField(
                choices=[("envato", "Envato purchase"), ("owner_demo", "Owner demo grant")],
                default="envato",
                max_length=16,
            ),
        ),
    ]
