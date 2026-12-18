from django.db import migrations, models


def add_must_change_password_column(apps, schema_editor):
    connection = schema_editor.connection
    Users = apps.get_model('katalog', 'Users')
    table = Users._meta.db_table
    if table not in connection.introspection.table_names():
        return

    with connection.cursor() as cursor:
        columns = {
            column.name
            for column in connection.introspection.get_table_description(cursor, table)
        }
    if 'must_change_password' not in columns:
        field = models.BooleanField(default=False)
        field.set_attributes_from_name('must_change_password')
        schema_editor.add_field(Users, field)


def remove_must_change_password_column(apps, schema_editor):
    connection = schema_editor.connection
    Users = apps.get_model('katalog', 'Users')
    table = Users._meta.db_table
    if table not in connection.introspection.table_names():
        return

    with connection.cursor() as cursor:
        columns = {
            column.name
            for column in connection.introspection.get_table_description(cursor, table)
        }
    if 'must_change_password' in columns:
        field = models.BooleanField(default=False)
        field.set_attributes_from_name('must_change_password')
        schema_editor.remove_field(Users, field)


class Migration(migrations.Migration):

    dependencies = [
        ('katalog', '0011_pembayarandenda'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    add_must_change_password_column,
                    remove_must_change_password_column,
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name='users',
                    name='must_change_password',
                    field=models.BooleanField(default=False),
                ),
            ],
        ),
    ]
