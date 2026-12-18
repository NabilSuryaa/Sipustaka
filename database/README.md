# Database and datasets

- `datasets/` contains the source CSV files used by the importer and recommendation model.
- Django schema migrations stay with the application in `backend/katalog/migrations/`.
- The active application database is configured through environment variables in
  `backend/sipustaka_project/settings.py`; database dumps and credentials should
  not be committed here.
- `users.password_hash` stores Django-encoded password hashes. Create or change passwords
  with Django's password APIs; never write plaintext passwords to the database.
- The `users.must_change_password` flag marks an account that must replace a temporary
  password before accessing other application pages; migration `0012` adds it with a
  default of `false` for existing accounts.
- Seeded demo member accounts have unusable passwords until an administrator assigns
  an initial password through account management.
- Password-reset requests with a registered member email send a one-time reset link.
  An administrator can also email a generated temporary password to an active member;
  that account must change it before accessing other application pages. Requests without
  email access must be identity-verified by an administrator, who can set a temporary
  password from the reset-request queue. For a uniquely matched active imported visitor,
  this also creates and links a login account using the member code as the username.
  Ambiguous names or conflicting usernames need administrator review.
- The default development email backend prints reset links to the server console; set
  `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
  and the TLS/SSL settings to deliver email to users.
- `notifikasi_anggota` stores member-specific approval, rejection, return, fine, and
  reservation-status notices. Due-date reminders and ready-to-pick-up reservations are
  also shown from their current transaction state.
- Role access is enforced by application views: `anggota` uses member services;
  `pustakawan` manages books, members, transactions, reservations, and operational
  reports; `administrator` manages those operations plus accounts, system settings,
  activity logs, and overall reports; `kepala_perpustakaan` can view overall reports.

Run `python manage.py migrate` from the repository root, then
`python manage.py import_library_data` to load the CSV dataset.
