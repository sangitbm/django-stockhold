import django.db.models.deletion
from django.db import migrations, models


def move_items_to_lines(apps, schema_editor):
    Hold = apps.get_model("stockhold", "Hold")
    HoldLine = apps.get_model("stockhold", "HoldLine")
    for hold in Hold.objects.all():
        HoldLine.objects.create(
            hold=hold, item_id=hold.item_id, quantity=hold.quantity
        )


class Migration(migrations.Migration):
    dependencies = [("stockhold", "0002_hold")]

    operations = [
        migrations.CreateModel(
            name="HoldLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.PositiveIntegerField()),
                ("hold", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="stockhold.hold")),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hold_lines", to="stockhold.stockitem")),
            ],
        ),
        migrations.CreateModel(
            name="StockMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reason", models.CharField(max_length=100)),
                ("on_hand_change", models.IntegerField(default=0)),
                ("reserved_change", models.IntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("hold", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="movements", to="stockhold.hold")),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="movements", to="stockhold.stockitem")),
            ],
            options={"ordering": ["-id"]},
        ),
        migrations.RunPython(move_items_to_lines, migrations.RunPython.noop),
        migrations.RemoveField(model_name="hold", name="item"),
        migrations.RemoveField(model_name="hold", name="quantity"),
        migrations.AddIndex(
            model_name="hold",
            index=models.Index(fields=["status", "expires_at"], name="stockhold_status_expiry"),
        ),
    ]
