from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("licensing", "0005_licenceemaildelivery")]
    operations = [
        migrations.AddField(
            model_name="licenseproduct",
            name="gumroad_product_id",
            field=models.CharField(blank=True, max_length=128, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name="licensepurchase",
            name="verification_source",
            field=models.CharField(
                choices=[
                    ("envato", "Envato purchase"),
                    ("gumroad", "Gumroad verified purchase"),
                    ("owner_demo", "Owner demo grant"),
                    ("issued", "Author-issued licence"),
                ],
                default="envato",
                max_length=16,
            ),
        ),
    ]
