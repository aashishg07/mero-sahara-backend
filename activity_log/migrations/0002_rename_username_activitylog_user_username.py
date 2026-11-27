from django.db import migrations, models


def sync_user_username_column(apps, schema_editor):
    ActivityLog = apps.get_model("activity_log", "ActivityLog")
    table_name = ActivityLog._meta.db_table
    connection = schema_editor.connection

    with connection.cursor() as cursor:
        columns = {
            column.name
            for column in connection.introspection.get_table_description(cursor, table_name)
        }

    if "user_username" in columns:
        return

    if "username" in columns:
        schema_editor.execute(
            f'ALTER TABLE "{table_name}" RENAME COLUMN "username" TO "user_username";'
        )
        return

    field = models.CharField(max_length=150, blank=True, default="")
    field.set_attributes_from_name("user_username")
    schema_editor.add_field(ActivityLog, field)


class Migration(migrations.Migration):

    dependencies = [
        ("activity_log", "0001_initial"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(sync_user_username_column, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.RenameField(
                    model_name="activitylog",
                    old_name="username",
                    new_name="user_username",
                ),
            ],
        ),
    ]
