import uuid

from django.db import migrations, models


def populate_product_image_public_ids(apps, schema_editor):
    ProductImage = apps.get_model("products", "ProductImage")
    db_alias = schema_editor.connection.alias

    for image in ProductImage.objects.using(db_alias).filter(public_id__isnull=True).iterator():
        image.public_id = uuid.uuid4()
        image.save(update_fields=["public_id"])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("products", "0002_remove_product_products_pr_status_36c7aa_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="productimage",
            name="public_id",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.RunPython(populate_product_image_public_ids, noop_reverse),
        migrations.AlterField(
            model_name="productimage",
            name="public_id",
            field=models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
