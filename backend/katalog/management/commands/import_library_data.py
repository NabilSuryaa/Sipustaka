import csv
import re
from collections import Counter
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from katalog.models import Anggota, Buku, RiwayatPeminjaman


BOOK_FIELDS = (
    'isbn',
    'judul',
    'penulis',
    'kategori',
    'section',
    'lokasi_rak',
    'subjects',
    'thumbnail',
    'times_borrowed',
    'rating_angka',
    'year_published',
    'last_borrowed_date',
    'ratings_count',
    'price',
    'language',
    'page_count',
    'dimensions',
    'jumlah_total',
    'jumlah_tersedia',
)
MEMBER_FIELDS = (
    'nama',
    'jenis_anggota',
    'jenis_kelamin',
    'genre_favorit',
    'jumlah_kunjungan',
    'jumlah_pinjaman',
    'keterlambatan',
    'pernah_dikenai_denda',
    'kegiatan_terakhir',
    'status_aktif',
)


def _read_csv(path, required_columns):
    try:
        with path.open(encoding='utf-8-sig', newline='') as source:
            reader = csv.DictReader(source)
            missing = set(required_columns) - set(reader.fieldnames or ())
            if missing:
                raise CommandError(
                    f'{path.name}: kolom wajib tidak ditemukan: {", ".join(sorted(missing))}'
                )
            return list(reader)
    except OSError as exc:
        raise CommandError(f'Tidak dapat membaca {path}: {exc}') from exc


def _text(value):
    value = (value or '').strip()
    return value or None


def _integer(value, description, line_number, default=None):
    value = (value or '').strip()
    if not value:
        return default
    try:
        number = float(value)
        if not number.is_integer():
            raise ValueError
        return int(number)
    except ValueError as exc:
        if default is not None:
            return default
        raise CommandError(
            f'Nilai {description} tidak valid pada baris {line_number}: {value!r}'
        ) from exc


def _rating(value):
    match = re.search(r'([\d.]+)\s+out of', value or '', re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _existing_by_code(queryset, code_field, prefix):
    return {
        getattr(instance, code_field): instance
        for instance in queryset.filter(**{f'{code_field}__startswith': prefix})
    }


class Command(BaseCommand):
    help = 'Impor data buku, pengunjung, dan riwayat dari database/datasets/'

    def add_arguments(self, parser):
        default_dir = Path(__file__).resolve().parents[4] / 'database' / 'datasets'
        parser.add_argument(
            '--data-dir',
            type=Path,
            default=default_dir,
            help='Folder berisi berkas CSV sumber.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        data_dir = options['data_dir']
        clean_books = _read_csv(
            data_dir / 'buku_bersih.csv',
            ('id_buku', 'judul'),
        )
        raw_books = _read_csv(
            data_dir / 'database buku SIPUSTAKA.csv',
            (
                'catalog_position',
                'title',
                'author',
                'year_published',
                'genre',
                'section',
                'total_copies',
                'times_borrowed',
                'last_borrowed_date',
                'rating',
                'ratings_count',
                'price',
                'language',
                'page_count',
                'isbn',
                'subjects',
                'dimensions',
                'thumbnail',
            ),
        )
        raw_members = _read_csv(
            data_dir / 'database pengunjung SIPUSTAKA.csv',
            (
                'No',
                'Nama',
                'Jenis kelamin',
                'kunjungan',
                'Pinjaman',
                'Gendre',
                'Keterlambatan',
                'Denda',
                'Kegiatan',
            ),
        )
        raw_history = _read_csv(
            data_dir / 'riwayat_peminjaman.csv',
            ('id_anggota', 'id_buku', 'tanggal_pinjam'),
        )

        clean_id_by_title = {}
        for index, row in enumerate(clean_books, start=2):
            title = (row.get('judul') or '').strip()
            clean_id = _integer(row.get('id_buku'), 'id_buku', index)
            if not title or clean_id in (None, 0) or title in clean_id_by_title:
                raise CommandError(f'ID/judul buku duplikat atau kosong pada baris {index}.')
            clean_id_by_title[title] = clean_id

        clean_ids = set(clean_id_by_title.values())
        raw_title_rows = {}
        for index, row in enumerate(raw_books, start=1):
            title = (row.get('title') or '').strip()
            if title and title in clean_id_by_title:
                raw_title_rows.setdefault(title, (index, row))
        missing_titles = set(clean_id_by_title) - set(raw_title_rows)
        if missing_titles:
            raise CommandError(
                f'{len(missing_titles)} judul pada buku_bersih.csv tidak ditemukan '
                'di database buku SIPUSTAKA.csv.'
            )

        raw_isbn_counts = Counter(
            (row.get('isbn') or '').strip()
            for row in raw_books
            if (row.get('isbn') or '').strip()
        )
        existing_books = _existing_by_code(Buku.objects.all(), 'kode_buku', 'SIP-B-')
        isbn_owners = {
            isbn: code
            for code, isbn in Buku.objects.exclude(isbn__isnull=True)
            .exclude(isbn='')
            .values_list('kode_buku', 'isbn')
        }
        clean_rating_by_id = {
            _integer(row.get('id_buku'), 'id_buku', index): row.get('rating_angka')
            for index, row in enumerate(clean_books, start=2)
        }

        books_to_create = []
        books_to_update = []
        book_code_by_clean_id = {}
        for row_number, row in enumerate(raw_books, start=1):
            title = (row.get('title') or '').strip()
            if not title:
                continue
            code = f'SIP-B-{row_number:06d}'
            clean_id = clean_id_by_title.get(title)
            isbn = (row.get('isbn') or '').strip()
            if not isbn or raw_isbn_counts[isbn] > 1:
                isbn = None
            elif isbn in isbn_owners and isbn_owners[isbn] != code:
                isbn = None
            else:
                isbn_owners[isbn] = code

            total_copies = _integer(
                row.get('total_copies'),
                'total_copies',
                row_number + 1,
                default=5,
            )
            total_copies = max(0, total_copies)
            borrowed = _integer(
                row.get('times_borrowed'),
                'times_borrowed',
                row_number + 1,
                default=0,
            )
            rating = _rating(row.get('rating'))
            if clean_id is not None:
                clean_rating = clean_rating_by_id.get(clean_id)
                if clean_rating not in (None, ''):
                    rating = float(clean_rating)
                book_code_by_clean_id[clean_id] = code

            defaults = {
                'kode_buku': code,
                'isbn': isbn,
                'judul': title,
                'penulis': _text(row.get('author')),
                'kategori': _text(row.get('genre')),
                'section': _text(row.get('section')),
                'lokasi_rak': _text(row.get('catalog_position')),
                'subjects': _text(row.get('subjects')),
                'thumbnail': _text(row.get('thumbnail')),
                'times_borrowed': borrowed,
                'rating_angka': rating,
                'year_published': _text(row.get('year_published')),
                'last_borrowed_date': _text(row.get('last_borrowed_date')),
                'ratings_count': _text(row.get('ratings_count')),
                'price': _text(row.get('price')),
                'language': _text(row.get('language')),
                'page_count': _text(row.get('page_count')),
                'dimensions': _text(row.get('dimensions')),
                'jumlah_total': total_copies,
                'jumlah_tersedia': total_copies,
            }
            book = existing_books.get(code)
            if book is None:
                books_to_create.append(Buku(**defaults))
            else:
                for field in BOOK_FIELDS:
                    setattr(book, field, defaults[field])
                books_to_update.append(book)

        if set(book_code_by_clean_id) != clean_ids:
            raise CommandError('Tidak semua ID buku bersih dapat dipetakan ke katalog sumber.')

        Buku.objects.bulk_create(books_to_create, batch_size=500)
        if books_to_update:
            Buku.objects.bulk_update(books_to_update, BOOK_FIELDS, batch_size=500)
        books_by_code = {
            book.kode_buku: book.id_buku
            for book in Buku.objects.filter(kode_buku__in=book_code_by_clean_id.values())
        }
        book_id_by_clean_id = {
            clean_id: books_by_code[code]
            for clean_id, code in book_code_by_clean_id.items()
        }

        existing_members = _existing_by_code(Anggota.objects.all(), 'kode_anggota', 'DATA-M-')
        members_to_create = []
        members_to_update = []
        member_code_by_source_id = {}
        for row_number, row in enumerate(raw_members, start=2):
            source_id = _integer(row.get('No'), 'No', row_number)
            if source_id is None or source_id <= 0:
                raise CommandError(f'ID pengunjung tidak valid pada baris {row_number}.')
            code = f'DATA-M-{source_id:04d}'
            penalty = (row.get('Denda') or '').strip().lower()
            if penalty not in {'yes', 'no'}:
                raise CommandError(f'Nilai Denda tidak valid pada baris {row_number}: {penalty!r}')
            defaults = {
                'kode_anggota': code,
                'nama': (row.get('Nama') or '').strip(),
                'jenis_anggota': 'Pengunjung',
                'jenis_kelamin': _text(row.get('Jenis kelamin')),
                'genre_favorit': _text(row.get('Gendre')),
                'jumlah_kunjungan': _integer(row.get('kunjungan'), 'kunjungan', row_number),
                'jumlah_pinjaman': _integer(row.get('Pinjaman'), 'Pinjaman', row_number),
                'keterlambatan': _integer(
                    row.get('Keterlambatan'), 'Keterlambatan', row_number
                ),
                'pernah_dikenai_denda': penalty == 'yes',
                'kegiatan_terakhir': (row.get('Kegiatan') or '').strip(),
                'status_aktif': 1,
            }
            if not defaults['nama']:
                raise CommandError(f'Nama pengunjung kosong pada baris {row_number}.')
            if any(defaults[field] is None for field in (
                'jumlah_kunjungan',
                'jumlah_pinjaman',
                'keterlambatan',
            )):
                raise CommandError(f'Statistik pengunjung tidak valid pada baris {row_number}.')
            member_code_by_source_id[source_id] = code
            member = existing_members.get(code)
            if member is None:
                members_to_create.append(Anggota(**defaults))
            else:
                for field in MEMBER_FIELDS:
                    setattr(member, field, defaults[field])
                members_to_update.append(member)

        Anggota.objects.bulk_create(members_to_create, batch_size=500)
        if members_to_update:
            Anggota.objects.bulk_update(members_to_update, MEMBER_FIELDS, batch_size=500)
        members_by_code = {
            member.kode_anggota: member.id_anggota
            for member in Anggota.objects.filter(
                kode_anggota__in=member_code_by_source_id.values()
            )
        }
        member_id_by_source_id = {
            source_id: members_by_code[code]
            for source_id, code in member_code_by_source_id.items()
        }

        existing_history = _existing_by_code(
            RiwayatPeminjaman.objects.all(), 'kode_sumber', 'DATA-H-'
        )
        history_to_create = []
        history_to_update = []
        for row_number, row in enumerate(raw_history, start=2):
            source_member_id = _integer(
                row.get('id_anggota'), 'id_anggota', row_number
            )
            source_book_id = _integer(row.get('id_buku'), 'id_buku', row_number)
            try:
                member_id = member_id_by_source_id[source_member_id]
                book_id = book_id_by_clean_id[source_book_id]
                loan_date = date.fromisoformat((row.get('tanggal_pinjam') or '').strip())
            except (KeyError, TypeError, ValueError) as exc:
                raise CommandError(
                    f'Riwayat peminjaman tidak valid pada baris {row_number}.'
                ) from exc
            code = f'DATA-H-{row_number - 1:06d}'
            history = existing_history.get(code)
            if history is None:
                history_to_create.append(
                    RiwayatPeminjaman(
                        kode_sumber=code,
                        id_anggota_id=member_id,
                        id_buku_id=book_id,
                        tanggal_pinjam=loan_date,
                    )
                )
            else:
                history.id_anggota_id = member_id
                history.id_buku_id = book_id
                history.tanggal_pinjam = loan_date
                history_to_update.append(history)

        RiwayatPeminjaman.objects.bulk_create(history_to_create, batch_size=500)
        if history_to_update:
            RiwayatPeminjaman.objects.bulk_update(
                history_to_update,
                ('id_anggota', 'id_buku', 'tanggal_pinjam'),
                batch_size=500,
            )

        self.stdout.write(
            self.style.SUCCESS(
                'Impor selesai: '
                f'{len(books_to_create) + len(books_to_update)} buku, '
                f'{len(members_to_create) + len(members_to_update)} pengunjung, '
                f'{len(history_to_create) + len(history_to_update)} riwayat simulasi '
                'diproses.'
            )
        )
