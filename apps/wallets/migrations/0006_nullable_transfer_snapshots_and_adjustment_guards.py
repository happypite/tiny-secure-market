from django.conf import settings
from django.db import migrations, models

import apps.wallets.models


def mark_legacy_zero_snapshots_unknown(apps, schema_editor):
    Transfer = apps.get_model("wallets", "Transfer")
    db_alias = schema_editor.connection.alias

    Transfer.objects.using(db_alias).filter(
        sender_balance_after=0,
        receiver_balance_after=0,
    ).update(
        sender_balance_after=None,
        receiver_balance_after=None,
    )


def restore_unknown_snapshots_to_zero(apps, schema_editor):
    Transfer = apps.get_model("wallets", "Transfer")
    db_alias = schema_editor.connection.alias

    Transfer.objects.using(db_alias).filter(
        sender_balance_after__isnull=True,
        receiver_balance_after__isnull=True,
    ).update(
        sender_balance_after=0,
        receiver_balance_after=0,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("wallets", "0005_remove_walletadjustment_valid_wallet_adjustment_amount_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="transfer",
            name="receiver_balance_after",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="transfer",
            name="sender_balance_after",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.RunPython(mark_legacy_zero_snapshots_unknown, restore_unknown_snapshots_to_zero),
        migrations.AddConstraint(
            model_name="transfer",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("receiver_balance_after__isnull", True), ("sender_balance_after__isnull", True)),
                    models.Q(("receiver_balance_after__isnull", False), ("sender_balance_after__isnull", False)),
                    _connector="OR",
                ),
                name="transfer_balance_snapshots_consistent",
            ),
        ),
        migrations.AddConstraint(
            model_name="transfer",
            constraint=models.CheckConstraint(
                condition=models.Q(("sender_balance_after__isnull", True))
                | models.Q(("sender_balance_after__lte", apps.wallets.models.MAX_WALLET_BALANCE)),
                name="valid_sender_balance_snapshot",
            ),
        ),
        migrations.AddConstraint(
            model_name="transfer",
            constraint=models.CheckConstraint(
                condition=models.Q(("receiver_balance_after__isnull", True))
                | models.Q(("receiver_balance_after__lte", apps.wallets.models.MAX_WALLET_BALANCE)),
                name="valid_receiver_balance_snapshot",
            ),
        ),
        migrations.AddConstraint(
            model_name="walletadjustment",
            constraint=models.CheckConstraint(
                condition=~models.Q(("actor", models.F("user"))),
                name="prevent_self_wallet_adjustment",
            ),
        ),
        migrations.AddConstraint(
            model_name="walletadjustment",
            constraint=models.CheckConstraint(
                condition=models.Q(("balance_after__lte", apps.wallets.models.MAX_WALLET_BALANCE)),
                name="valid_wallet_adjustment_balance_snapshot",
            ),
        ),
    ]
