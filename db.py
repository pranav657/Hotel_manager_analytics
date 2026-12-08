
import sqlite3
from pathlib import Path

DB = Path(__file__).parent / "data" / "hotel_manager.db"

ROOM_TYPES = {
    "Standard": "STD",
    "Deluxe": "DLX",
    "Suite": "STE",
    "Family": "FAM"
}

DEFAULT_PRICES = {
    "Standard": 2000,
    "Deluxe": 3000,
    "Suite": 5000,
    "Family": 4000
}

BOOKING_STATUSES = [
    "Booked",
    "Checked-in",
    "Checked-out",
    "Cancelled",
    "No-show"
]


def conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init():
    with conn() as c:

        c.execute("""
        CREATE TABLE IF NOT EXISTS hotel_sales (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_date TEXT,
            room_number TEXT,
            guest_name TEXT NOT NULL,
            booking_source TEXT,
            room_type TEXT,
            nights INTEGER,
            room_revenue REAL DEFAULT 0,
            food_revenue REAL DEFAULT 0,
            other_revenue REAL DEFAULT 0,
            payment_status TEXT,
            booking_status TEXT,
            notes TEXT
        )
        """)

        existing = {
            row["name"]
            for row in c.execute(
                "PRAGMA table_info(hotel_sales)"
            ).fetchall()
        }

        migrations = {
            "checkin_date": "TEXT",
            "checkout_date": "TEXT",
            "room_rate": "REAL DEFAULT 0",
            "guest_contact": "TEXT",
            "manual_status": "INTEGER NOT NULL DEFAULT 0",
            "actual_checkout_date": "TEXT",
            "checkin_at": "TEXT",
            "checkout_at": "TEXT",
            "actual_checkout_at": "TEXT"
        }

        for column, definition in migrations.items():
            if column not in existing:
                c.execute(
                    f"ALTER TABLE hotel_sales ADD COLUMN {column} {definition}"
                )

        # Preserve data from the previous version.
        c.execute("""
        UPDATE hotel_sales
        SET
            checkin_date = COALESCE(checkin_date, entry_date),
            checkout_date = COALESCE(
                checkout_date,
                date(
                    entry_date,
                    '+' || CASE WHEN nights > 0 THEN nights ELSE 1 END || ' days'
                )
            )
        WHERE checkin_date IS NULL OR checkout_date IS NULL
        """)

        # Existing bookings had dates only. Preserve them as midnight timestamps;
        # all new bookings store their actual check-in and scheduled checkout times.
        c.execute("""
        UPDATE hotel_sales
        SET checkin_at = COALESCE(checkin_at, checkin_date || ' 00:00:00'),
            checkout_at = COALESCE(checkout_at, checkout_date || ' 00:00:00')
        WHERE checkin_at IS NULL OR checkout_at IS NULL
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS hotel_rooms (
            room_number TEXT PRIMARY KEY,
            room_type TEXT NOT NULL
        )
        """)

        for category, prefix in ROOM_TYPES.items():
            for number in range(1, 11):
                room_number = f"{prefix}-{number:02d}"

                c.execute("""
                INSERT OR IGNORE INTO hotel_rooms
                (room_number, room_type)
                VALUES (?, ?)
                """, (room_number, category))

        c.execute("""
        CREATE TABLE IF NOT EXISTS extra_revenue (
            charge_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL,
            charge_date TEXT NOT NULL,
            description TEXT NOT NULL,
            amount REAL NOT NULL,
            FOREIGN KEY(entry_id)
            REFERENCES hotel_sales(entry_id)
        )
        """)

        c.commit()


def available_rooms(room_type, checkin, checkout, exclude_entry_id=None):

    with conn() as c:

        query = """
        SELECT r.room_number
        FROM hotel_rooms r

        WHERE r.room_type = ?

        AND NOT EXISTS (

            SELECT 1
            FROM hotel_sales b

            WHERE b.room_number = r.room_number

            AND COALESCE(b.booking_status, '') NOT IN
            ('Cancelled', 'No-show', 'Checked-out')

            AND datetime(COALESCE(b.checkin_at, b.checkin_date || ' 00:00:00', b.entry_date || ' 00:00:00')) < datetime(?)

            AND datetime(COALESCE(b.checkout_at, b.checkout_date || ' 00:00:00')) > datetime(?)
        """

        params = [room_type, checkout, checkin]

        if exclude_entry_id is not None:
            query += " AND b.entry_id != ? "
            params.append(exclude_entry_id)

        query += """
        )
        ORDER BY r.room_number
        LIMIT 1
        """

        result = c.execute(query, params).fetchone()

        return result["room_number"] if result else None


def get_room_availability(room_type, today):

    with conn() as c:

        total = c.execute("""
        SELECT COUNT(*)
        FROM hotel_rooms
        WHERE room_type = ?
        """, (room_type,)).fetchone()[0]

        occupied = c.execute("""
        SELECT COUNT(*)
        FROM hotel_sales

        WHERE room_type = ?

        AND booking_status NOT IN
        ('Cancelled', 'No-show', 'Checked-out')

        AND datetime(COALESCE(checkin_at, checkin_date || ' 00:00:00', entry_date || ' 00:00:00')) <= datetime(?)

        AND datetime(COALESCE(checkout_at, checkout_date || ' 00:00:00')) > datetime(?)

        """, (room_type, today, today)).fetchone()[0]

        return {
            "total": total,
            "occupied": occupied,
            "available": total - occupied
        }


def add_booking(data):

    with conn() as c:

        c.execute("""
        INSERT INTO hotel_sales (
            entry_date,
            checkin_date,
            checkout_date,
            checkin_at,
            checkout_at,
            room_number,
            guest_name,
            guest_contact,
            booking_source,
            room_type,
            nights,
            room_rate,
            room_revenue,
            food_revenue,
            other_revenue,
            payment_status,
            booking_status,
            manual_status,
            notes
        )

        VALUES (
            :checkin_date,
            :checkin_date,
            :checkout_date,
            :checkin_at,
            :checkout_at,
            :room_number,
            :guest_name,
            :guest_contact,
            :booking_source,
            :room_type,
            :nights,
            :room_rate,
            :room_revenue,
            :food_revenue,
            :other_revenue,
            :payment_status,
            :booking_status,
            0,
            :notes
        )
        """, data)

        c.commit()


def sync_booking_statuses(now_value):
    """Update automatic booking statuses using exact check-in/checkout times."""
    with conn() as c:
        c.execute("""
        UPDATE hotel_sales
        SET booking_status = CASE
                WHEN datetime(?) < datetime(COALESCE(checkin_at, checkin_date || ' 00:00:00'))
                    THEN 'Booked'
                WHEN datetime(?) >= datetime(COALESCE(checkout_at, checkout_date || ' 00:00:00'))
                    THEN 'Checked-out'
                ELSE 'Checked-in'
            END,
            actual_checkout_at = CASE
                WHEN datetime(?) >= datetime(COALESCE(checkout_at, checkout_date || ' 00:00:00'))
                    THEN COALESCE(actual_checkout_at, checkout_at)
                ELSE NULL
            END,
            actual_checkout_date = CASE
                WHEN datetime(?) >= datetime(COALESCE(checkout_at, checkout_date || ' 00:00:00'))
                    THEN COALESCE(actual_checkout_date, date(checkout_at))
                ELSE NULL
            END
        WHERE manual_status = 0
          AND booking_status NOT IN ('Cancelled', 'No-show')
          AND checkin_date IS NOT NULL
          AND checkout_date IS NOT NULL
        """, (now_value, now_value, now_value, now_value))
        c.commit()


def checkout_guest(entry_id, checkout_timestamp):
    """Manually check out one guest and release the room immediately."""
    checkout_day = str(checkout_timestamp)[:10]
    with conn() as c:
        c.execute("""
            UPDATE hotel_sales
            SET booking_status = 'Checked-out',
                manual_status = 1,
                actual_checkout_date = ?,
                actual_checkout_at = ?
            WHERE entry_id = ?
              AND booking_status NOT IN ('Cancelled', 'No-show', 'Checked-out')
        """, (checkout_day, checkout_timestamp, entry_id))
        changed = c.execute("SELECT changes()").fetchone()[0] > 0
        c.commit()
        return changed


def update_booking(entry_id, data):

    with conn() as c:

        c.execute("""
        UPDATE hotel_sales

        SET
            guest_name = ?,
            guest_contact = ?,
            room_type = ?,
            room_number = ?,
            checkin_date = ?,
            checkout_date = ?,
            checkin_at = ?,
            checkout_at = ?,
            nights = ?,
            room_rate = ?,
            room_revenue = ?,
            payment_status = ?,
            booking_status = ?,
            manual_status = ?,
            notes = ?

        WHERE entry_id = ?

        """, (
            data["guest_name"],
            data["guest_contact"],
            data["room_type"],
            data["room_number"],
            data["checkin_date"],
            data["checkout_date"],
            data["checkin_at"],
            data["checkout_at"],
            data["nights"],
            data["room_rate"],
            data["room_revenue"],
            data["payment_status"],
            data["booking_status"],
            data["manual_status"],
            data["notes"],
            entry_id
        ))

        c.commit()


def get_bookings():

    with conn() as c:

        return c.execute("""
        SELECT *
        FROM hotel_sales
        ORDER BY checkin_date DESC, entry_id DESC
        """).fetchall()


def add_charge(entry_id, charge_date, description, amount):

    with conn() as c:

        c.execute("""
        INSERT INTO extra_revenue
        (entry_id, charge_date, description, amount)
        VALUES (?, ?, ?, ?)
        """, (entry_id, charge_date, description, amount))

        c.commit()


def get_charges():

    with conn() as c:

        return c.execute("""
        SELECT *
        FROM extra_revenue
        ORDER BY charge_date DESC, charge_id DESC
        """).fetchall()


def remove_booking(entry_id):

    with conn() as c:

        c.execute("""
        DELETE FROM extra_revenue
        WHERE entry_id = ?
        """, (entry_id,))

        c.execute("""
        DELETE FROM hotel_sales
        WHERE entry_id = ?
        """, (entry_id,))

        c.commit()


def reset_guest_ids():
    """Renumber booking IDs from 1 while preserving linked extra-revenue rows."""
    connection = conn()
    try:
        # Disable FK enforcement only for this controlled ID remapping operation.
        # It is re-enabled immediately after the transaction is committed.
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("BEGIN IMMEDIATE")

        rows = connection.execute(
            "SELECT entry_id FROM hotel_sales ORDER BY entry_id"
        ).fetchall()
        id_map = [(int(row["entry_id"]), index) for index, row in enumerate(rows, start=1)]

        if not id_map:
            connection.commit()
            return 0

        connection.execute(
            "CREATE TEMP TABLE guest_id_map (old_id INTEGER PRIMARY KEY, new_id INTEGER NOT NULL)"
        )
        connection.executemany(
            "INSERT INTO guest_id_map (old_id, new_id) VALUES (?, ?)",
            id_map
        )

        # Move both sides to negative temporary IDs first to avoid primary-key collisions.
        connection.execute("UPDATE extra_revenue SET entry_id = -entry_id")
        connection.execute("UPDATE hotel_sales SET entry_id = -entry_id")

        connection.execute("""
            UPDATE hotel_sales
            SET entry_id = (
                SELECT new_id FROM guest_id_map
                WHERE old_id = -hotel_sales.entry_id
            )
        """)
        connection.execute("""
            UPDATE extra_revenue
            SET entry_id = (
                SELECT new_id FROM guest_id_map
                WHERE old_id = -extra_revenue.entry_id
            )
        """)

        connection.execute("DROP TABLE guest_id_map")
        connection.execute("DELETE FROM sqlite_sequence WHERE name = 'hotel_sales'")
        connection.execute(
            "INSERT INTO sqlite_sequence(name, seq) VALUES ('hotel_sales', ?)",
            (len(id_map),)
        )
        connection.commit()
        return len(id_map)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.close()
