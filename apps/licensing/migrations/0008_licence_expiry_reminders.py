import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("licensing", "0007_licence_expiry")]
    operations = [
        migrations.CreateModel(
            name="LicenceExpiryReminder",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("expiry_on", models.DateField()),
                ("scheduled_for", models.DateField()),
                ("expires_at", models.DateTimeField()),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("sending", "Sending / outcome pending"),
                            ("sent", "Sent"),
                            ("failed", "Rejected / retryable"),
                            ("uncertain", "Delivery uncertain / review needed"),
                            ("cancelled", "Cancelled"),
                        ],
                        default="pending",
                        max_length=12,
                    ),
                ),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("last_attempt_at", models.DateTimeField(blank=True, null=True)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "purchase",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="expiry_reminders",
                        to="licensing.licensepurchase",
                    ),
                ),
            ],
            options={
                "ordering": ("-scheduled_for",),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("purchase", "expiry_on", "scheduled_for"),
                        name="licence_expiry_reminder_unique",
                    )
                ],
            },
        ),
    ]
