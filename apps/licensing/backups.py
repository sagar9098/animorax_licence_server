"""Versioned full logical DB snapshots. Restore only onto a clean licence setup."""

import gzip
import hashlib
import io
import json
from collections import Counter

import django
from cryptography.hazmat.primitives import serialization
from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.core.management.color import no_style
from django.core.serializers.base import DeserializationError
from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

from .crypto import _public_key
from .exceptions import LicenseError

LIMIT = 50 * 1024 * 1024


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _models():
    return sorted(apps.get_models(), key=lambda model: model._meta.label_lower)


def _keys():
    public = _public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return {
        "signing_public": hashlib.sha256(public).hexdigest(),
        "purchase_encryption": hashlib.sha256(
            settings.LICENSE_PURCHASE_ENCRYPTION_KEY.encode()
        ).hexdigest(),
        "purchase_hash": hashlib.sha256(
            (settings.LICENSE_PURCHASE_HASH_KEY or settings.SECRET_KEY).encode()
        ).hexdigest(),
    }


def export_backup():
    # Repeatable-read keeps all model tables on one consistent snapshot.
    nested = connection.in_atomic_block
    if not nested and connection.vendor == "mysql":
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    with transaction.atomic():
        if not nested and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        records = []
        for model in _models():
            records.extend(
                json.loads(
                    serializers.serialize(
                        "json", model._base_manager.all().order_by(model._meta.pk.name)
                    )
                )
            )
        payload = {
            "format": "animorax-licence-db-v1",
            "django": django.get_version(),
            "created_at": timezone.now().isoformat(),
            "models": [m._meta.label_lower for m in _models()],
            "migrations": sorted(
                [list(v) for v in MigrationRecorder(connection).applied_migrations()]
            ),
            "key_fingerprints": _keys(),
            "records": records,
        }
    encoded = _json(payload)
    if len(encoded) > LIMIT:
        raise ValueError(
            "Database exceeds the 50 MB console limit. Use a database-native backup for this installation."
        )
    envelope = _json(
        {"sha256": hashlib.sha256(encoded).hexdigest(), "payload": payload}
    )
    if len(envelope) > LIMIT:
        raise ValueError("Database exceeds the console backup limit.")
    return gzip.compress(envelope)


def inspect_backup(raw):
    if len(raw) > LIMIT:
        raise ValueError("Backup is too large.")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            encoded = stream.read(LIMIT + 1)
        if len(encoded) > LIMIT:
            raise ValueError("Expanded backup is too large.")
        envelope = json.loads(encoded)
        payload = envelope["payload"]
        if envelope["sha256"] != hashlib.sha256(_json(payload)).hexdigest():
            raise ValueError("Backup checksum does not match.")
        if payload["format"] != "animorax-licence-db-v1":
            raise ValueError("Unsupported backup format.")
        if payload["models"] != [m._meta.label_lower for m in _models()]:
            raise ValueError(
                "Model/schema mismatch. Deploy the same licence-server version first."
            )
        current = sorted(
            [list(v) for v in MigrationRecorder(connection).applied_migrations()]
        )
        if payload["migrations"] != current:
            raise ValueError(
                "Migration history differs. Deploy and migrate the matching application version first."
            )
        if payload["key_fingerprints"] != _keys():
            raise ValueError(
                "Author keys differ. Restore the original signing, purchase encryption and purchase hash configuration first."
            )
        if not isinstance(payload["records"], list):
            raise TypeError("Invalid backup records.")
        seen = set()
        for row in payload["records"]:
            identity = (row["model"], str(row["pk"]))
            if (
                row["model"] not in payload["models"]
                or identity in seen
                or row["pk"] is None
            ):
                raise ValueError("Unknown model or duplicate/missing primary key.")
            seen.add(identity)
        # Field types and model names are validated before any target writes.
        list(serializers.deserialize("json", json.dumps(payload["records"])))
        return payload
    except ValueError:
        raise
    except (OSError, EOFError, KeyError, TypeError, DeserializationError, LicenseError):
        raise ValueError("The backup is corrupt or incompatible.") from None


def backup_counts(payload):
    return sorted(Counter(row["model"] for row in payload["records"]).items())


def restore_backup(raw):
    payload = inspect_backup(raw)
    models = _models()
    # Never wipe a running licence database. Migration into a new setup is the
    # supported restore flow; existing source data remains available for rollback.
    if any(
        m._base_manager.exists() for m in models if m._meta.app_label == "licensing"
    ):
        raise ValueError(
            "Restore requires a clean destination with no licence records. Use a new migrated database; the existing database will not be overwritten."
        )
    tables = {m._meta.db_table for m in models}
    tables.update(
        field.remote_field.through._meta.db_table
        for m in models
        for field in m._meta.local_many_to_many
        if field.remote_field.through._meta.auto_created
    )
    if connection.vendor == "mysql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT TABLE_NAME, ENGINE FROM information_schema.tables WHERE TABLE_SCHEMA = DATABASE()"
            )
            if any(
                name in tables and engine != "InnoDB"
                for name, engine in cursor.fetchall()
            ):
                raise ValueError(
                    "All destination tables must use InnoDB for atomic restore."
                )
    # DELETE is transactional; TRUNCATE/flush would implicitly commit on MySQL.
    with connection.constraint_checks_disabled(), transaction.atomic():
        if any(
            m._base_manager.exists() for m in models if m._meta.app_label == "licensing"
        ):
            raise ValueError("Destination changed while restoring. Restore cancelled.")
        with connection.cursor() as cursor:
            for table in sorted(tables):
                cursor.execute(f"DELETE FROM {connection.ops.quote_name(table)}")
        for obj in serializers.deserialize("json", json.dumps(payload["records"])):
            obj.save()
        connection.check_constraints(table_names=list(tables))
        with connection.cursor() as cursor:
            for sql in connection.ops.sequence_reset_sql(no_style(), models):
                cursor.execute(sql)
    return backup_counts(payload)
