from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("aasubsidy", "0008_alter_doctrinematchresult_match_status"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UnreadReview",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("subsidy", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="aasubsidy.corporatecontractsubsidy")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("user", "subsidy"), name="unique_unread_review")],
            },
        ),
    ]