from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("licensing", "0006_gumroad_verification")]
    operations = [
        migrations.AddField(
            model_name="licenseproduct",
            name="licence_validity_days",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                validators=[MinValueValidator(1)],
                help_text="New licences expire this many days after purchase. Blank means no author-set expiry.",
            ),
        ),
        migrations.AddField(
            model_name="licensepurchase",
            name="expires_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="licensepurchase",
            name="provider_expires_at",
            field=models.DateTimeField(blank=True, null=True, editable=False),
        ),
    ]
