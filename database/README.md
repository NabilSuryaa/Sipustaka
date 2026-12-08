# Database and datasets

- `datasets/` contains the source CSV files used by the importer and recommendation model.
- Django schema migrations stay with the application in `backend/katalog/migrations/`.
- The active application database is configured through environment variables in
  `backend/sipustaka_project/settings.py`; database dumps and credentials should
  not be committed here.

Run `python manage.py migrate` from the repository root, then
`python manage.py import_library_data` to load the CSV dataset.
