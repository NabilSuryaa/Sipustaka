from django.db import migrations


def create_missing_legacy_tables(apps, schema_editor):
    from katalog.models import Anggota, Buku, Peminjaman, Users

    connection = schema_editor.connection
    models_to_create = (Buku, Users, Anggota, Peminjaman)
    existing_tables = set(connection.introspection.table_names())
    original_engine = None

    if connection.vendor == 'mysql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT @@SESSION.default_storage_engine')
            original_engine = cursor.fetchone()[0]
            cursor.execute("SET SESSION default_storage_engine = 'InnoDB'")
            for table in ('buku', 'users', 'anggota'):
                if table in existing_tables:
                    cursor.execute(
                        'SELECT ENGINE FROM information_schema.TABLES '
                        'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s',
                        (table,),
                    )
                    row = cursor.fetchone()
                    if row and row[0] != 'InnoDB':
                        cursor.execute(f'ALTER TABLE `{table}` ENGINE=InnoDB')

    try:
        for model in models_to_create:
            if model._meta.db_table not in existing_tables:
                schema_editor.create_model(model)
                existing_tables.add(model._meta.db_table)
    finally:
        if original_engine:
            with connection.cursor() as cursor:
                cursor.execute(
                    'SET SESSION default_storage_engine = %s',
                    (original_engine,),
                )


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('katalog', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_missing_legacy_tables, migrations.RunPython.noop),
    ]
