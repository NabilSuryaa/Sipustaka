from django.db import migrations, models


def widen_year_published_column(apps, schema_editor):
    if schema_editor.connection.vendor != 'mysql':
        return

    table = schema_editor.quote_name('buku')
    column = schema_editor.quote_name('year_published')
    schema_editor.execute(
        f'ALTER TABLE {table} MODIFY {column} VARCHAR(32) NULL'
    )


def restore_year_published_column(apps, schema_editor):
    if schema_editor.connection.vendor != 'mysql':
        return

    table = schema_editor.quote_name('buku')
    column = schema_editor.quote_name('year_published')
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            f'SELECT COUNT(*) FROM {table} '
            f'WHERE CHAR_LENGTH({column}) > 10'
        )
        if cursor.fetchone()[0]:
            raise RuntimeError(
                'Cannot restore year_published to 10 characters while longer values exist.'
            )
    schema_editor.execute(
        f'ALTER TABLE {table} MODIFY {column} VARCHAR(10) NULL'
    )


class Migration(migrations.Migration):

    dependencies = [
        ('katalog', '0009_feedback_ulasanbuku'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    widen_year_published_column,
                    restore_year_published_column,
                ),
            ],
            state_operations=[
                migrations.AlterField(
                    model_name='buku',
                    name='year_published',
                    field=models.CharField(
                        blank=True,
                        max_length=32,
                        null=True,
                    ),
                ),
            ],
        ),
    ]
