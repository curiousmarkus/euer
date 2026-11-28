"""Abgleich der Auszugsseiten beim Import interner Umbuchungen."""

import uuid as uuid_lib

from .errors import ValidationError
from .internal_transfers import UNSET, create_internal_transfer, update_internal_transfer
from .utils import validate_business_account, validate_cent_amount, validate_iso_date


def _resolve_transfer_fee_id(conn, normalized: dict) -> int | None:
    fee_id = normalized.get("_parsed_fee_expense_id")
    fee_uuid_raw = normalized.get("fee_expense_uuid_raw")
    fee_uuid = str(fee_uuid_raw).strip() if fee_uuid_raw is not None else None
    if fee_uuid:
        row = conn.execute(
            "SELECT id, deleted_at FROM expenses WHERE uuid = ?",
            (fee_uuid,),
        ).fetchone()
        if not row or row["deleted_at"] is not None:
            raise ValidationError(
                f"Gebührenausgabe mit UUID '{fee_uuid}' nicht gefunden oder gelöscht.",
                code="fee_expense_not_found",
            )
        resolved_from_uuid = int(row["id"])
        if fee_id is not None and fee_id != resolved_from_uuid:
            raise ValidationError(
                f"Widerspruch zwischen fee_expense_id ({fee_id}) und fee_expense_uuid ('{fee_uuid}').",
                code="fee_expense_reference_conflict",
            )
        fee_id = resolved_from_uuid
    return fee_id


def _complement_or_conflict(
    conn,
    existing_row,
    *,
    norm_source: str,
    norm_target: str,
    valid_amount: float,
    norm_source_date: str | None,
    norm_target_date: str | None,
    norm_ref: str | None,
    fee_id: int | None,
    norm_notes: str | None,
    private_accounts: list[str],
    audit_user: str,
) -> str:
    """Prüft bestehenden Transfer gegen Importzeile; ergänzt fehlende Felder oder überspringt."""
    ex_cents = round(float(existing_row["amount_eur"]) * 100)
    in_cents = round(float(valid_amount) * 100)
    if (
        existing_row["source_account"] != norm_source
        or existing_row["target_account"] != norm_target
        or ex_cents != in_cents
    ):
        raise ValidationError(
            f"Konflikt bei Transfer #{existing_row['id']}: Konto oder Betrag stimmt nicht überein.",
            code="transfer_import_conflict",
            details={"transfer_id": existing_row["id"]},
        )

    ex_ref = existing_row["reference"]
    if norm_ref is not None and ex_ref is not None and norm_ref != ex_ref:
        raise ValidationError(
            f"Konflikt bei Transfer #{existing_row['id']}: Referenz '{ex_ref}' != '{norm_ref}'.",
            code="transfer_import_conflict",
            details={"transfer_id": existing_row["id"]},
        )

    ex_source_date = existing_row["source_date"]
    if (
        norm_source_date is not None
        and ex_source_date is not None
        and norm_source_date != ex_source_date
    ):
        raise ValidationError(
            f"Konflikt bei Transfer #{existing_row['id']}: Quelldatum '{ex_source_date}' != '{norm_source_date}'.",
            code="transfer_import_conflict",
            details={"transfer_id": existing_row["id"]},
        )

    ex_target_date = existing_row["target_date"]
    if (
        norm_target_date is not None
        and ex_target_date is not None
        and norm_target_date != ex_target_date
    ):
        raise ValidationError(
            f"Konflikt bei Transfer #{existing_row['id']}: Zieldatum '{ex_target_date}' != '{norm_target_date}'.",
            code="transfer_import_conflict",
            details={"transfer_id": existing_row["id"]},
        )

    ex_fee = existing_row["fee_expense_id"]
    if fee_id is not None and ex_fee is not None and fee_id != ex_fee:
        raise ValidationError(
            f"Konflikt bei Transfer #{existing_row['id']}: fee_expense_id {ex_fee} != {fee_id}.",
            code="transfer_import_conflict",
            details={"transfer_id": existing_row["id"]},
        )

    ex_notes = existing_row["notes"]
    if norm_notes is not None and ex_notes is not None and norm_notes != ex_notes:
        raise ValidationError(
            f"Konflikt bei Transfer #{existing_row['id']}: Bemerkung unterscheidet sich.",
            code="transfer_import_conflict",
            details={"transfer_id": existing_row["id"]},
        )

    update_kwargs: dict[str, object] = {}
    if ex_source_date is None and norm_source_date is not None:
        update_kwargs["source_date"] = norm_source_date
    if ex_target_date is None and norm_target_date is not None:
        update_kwargs["target_date"] = norm_target_date
    if ex_ref is None and norm_ref is not None:
        update_kwargs["reference"] = norm_ref
    if ex_fee is None and fee_id is not None:
        update_kwargs["fee_expense_id"] = fee_id
    if ex_notes is None and norm_notes is not None:
        update_kwargs["notes"] = norm_notes

    if not update_kwargs:
        return "duplicate"

    update_internal_transfer(
        conn,
        int(existing_row["id"]),
        source_date=update_kwargs.get("source_date", UNSET),  # type: ignore[arg-type]
        target_date=update_kwargs.get("target_date", UNSET),  # type: ignore[arg-type]
        reference=update_kwargs.get("reference", UNSET),  # type: ignore[arg-type]
        fee_expense_id=update_kwargs.get("fee_expense_id", UNSET),  # type: ignore[arg-type]
        notes=update_kwargs.get("notes", UNSET),  # type: ignore[arg-type]
        private_accounts=private_accounts,
        audit_user=audit_user,
        auto_commit=False,
    )
    return "updated"


def import_transfer_row(
    conn,
    normalized: dict,
    *,
    private_accounts: list[str],
    audit_user: str,
) -> str:
    """Importiert oder ergänzt einen internen Transfer. Gibt 'inserted', 'updated' oder 'duplicate' zurück."""
    norm_source = validate_business_account(
        normalized["source_account"],
        private_accounts=private_accounts,
        field_label="Quellkonto",
        required=True,
    )
    norm_target = validate_business_account(
        normalized["target_account"],
        private_accounts=private_accounts,
        field_label="Zielkonto",
        required=True,
    )
    assert norm_source is not None and norm_target is not None
    if norm_source == norm_target:
        raise ValidationError(
            f"Quellkonto und Zielkonto dürfen nicht identisch sein ('{norm_source}').",
            code="identical_transfer_accounts",
        )
    valid_amount = validate_cent_amount(
        normalized["amount_eur"],
        field_label="Betrag",
        positive_only=True,
    )
    norm_source_date = validate_iso_date(
        normalized["source_date"], field_label="Quell-Wertstellung"
    )
    norm_target_date = validate_iso_date(normalized["target_date"], field_label="Ziel-Wertstellung")
    if norm_source_date is None and norm_target_date is None:
        raise ValidationError(
            "Mindestens eines von Quell- oder Ziel-Wertstellung muss gesetzt sein.",
            code="missing_transfer_dates",
        )
    raw_ref = normalized.get("reference")
    norm_ref = str(raw_ref).strip() or None if raw_ref is not None else None
    raw_notes = normalized.get("notes")
    norm_notes = str(raw_notes).strip() or None if raw_notes is not None else None
    fee_id = _resolve_transfer_fee_id(conn, normalized)

    explicit_id = normalized.get("_parsed_transfer_id")
    raw_uuid = normalized.get("uuid_raw")
    explicit_uuid: str | None = None
    if raw_uuid is not None and str(raw_uuid).strip():
        try:
            explicit_uuid = str(uuid_lib.UUID(str(raw_uuid).strip()))
        except ValueError as exc:
            raise ValidationError(
                f"Ungültige Transfer-UUID: {raw_uuid}",
                code="invalid_uuid",
            ) from exc

    target_cents = round(float(valid_amount) * 100)

    # Alle gelieferten Schlüssel müssen dieselbe aktive Buchung bezeichnen.
    matches = []
    if explicit_id is not None:
        row = conn.execute(
            "SELECT * FROM internal_transfers WHERE id = ?", (explicit_id,)
        ).fetchone()
        if row is None:
            raise ValidationError(
                f"Transfer #{explicit_id} nicht gefunden.", code="internal_transfer_not_found"
            )
        matches.append(row)
    if explicit_uuid is not None:
        matches.extend(
            conn.execute("SELECT * FROM internal_transfers WHERE uuid = ?", (explicit_uuid,))
        )
    if norm_ref is not None:
        matches.extend(
            conn.execute(
                "SELECT * FROM internal_transfers WHERE source_account = ? AND target_account = ? AND reference = ?",
                (norm_source, norm_target, norm_ref),
            )
        )
    for row in matches:
        if row["deleted_at"] is not None:
            raise ValidationError(
                f"Transfer #{row['id']} ist gelöscht.", code="internal_transfer_deleted"
            )
        if row["id"] != matches[0]["id"] or (explicit_uuid and row["uuid"] != explicit_uuid):
            raise ValidationError(
                f"Transfer #{row['id']}: ID, UUID und Referenz widersprechen sich.",
                code="transfer_identity_conflict",
            )
    if matches:
        return _complement_or_conflict(
            conn,
            matches[0],
            norm_source=norm_source,
            norm_target=norm_target,
            valid_amount=valid_amount,
            norm_source_date=norm_source_date,
            norm_target_date=norm_target_date,
            norm_ref=norm_ref,
            fee_id=fee_id,
            norm_notes=norm_notes,
            private_accounts=private_accounts,
            audit_user=audit_user,
        )

    # 3. Duplikat- oder Ergänzungssuche ohne explizite ID/UUID/Referenz
    if explicit_id is None and explicit_uuid is None and norm_ref is None:
        candidates = conn.execute(
            """
            SELECT * FROM internal_transfers
            WHERE source_account = ? AND target_account = ? AND deleted_at IS NULL
            ORDER BY id ASC
            """,
            (norm_source, norm_target),
        ).fetchall()
        same_amount = [
            row for row in candidates if round(float(row["amount_eur"]) * 100) == target_cents
        ]

        # Exakte Übereinstimmung (oder identisch bereits bekannte Seite) -> Duplikat
        exact_matches = []
        for row in same_amount:
            if (
                norm_source_date is not None
                and norm_target_date is not None
                and row["source_date"] == norm_source_date
                and row["target_date"] == norm_target_date
            ):
                exact_matches.append(row)
            elif (
                norm_source_date is not None
                and norm_target_date is None
                and row["source_date"] == norm_source_date
            ):
                exact_matches.append(row)
            elif (
                norm_target_date is not None
                and norm_source_date is None
                and row["target_date"] == norm_target_date
            ):
                exact_matches.append(row)

        if len(exact_matches) == 1:
            return _complement_or_conflict(
                conn,
                exact_matches[0],
                norm_source=norm_source,
                norm_target=norm_target,
                valid_amount=valid_amount,
                norm_source_date=norm_source_date,
                norm_target_date=norm_target_date,
                norm_ref=norm_ref,
                fee_id=fee_id,
                norm_notes=norm_notes,
                private_accounts=private_accounts,
                audit_user=audit_user,
            )
        if len(exact_matches) > 1:
            ids = ", ".join(f"#{int(r['id'])}" for r in exact_matches)
            raise ValidationError(
                f"Transfer-Duplikatprüfung mehrdeutig ({ids}). Bitte transfer_id, uuid oder reference angeben.",
                code="ambiguous_transfer",
                details={"candidate_ids": [int(r["id"]) for r in exact_matches]},
            )

        complementary = [
            row
            for row in same_amount
            if (row["source_date"] is None or row["target_date"] is None)
            and (
                not row["source_date"]
                or not norm_source_date
                or row["source_date"] == norm_source_date
            )
            and (
                not row["target_date"]
                or not norm_target_date
                or row["target_date"] == norm_target_date
            )
        ]
        if complementary:
            ids = ", ".join(f"#{int(r['id'])}" for r in complementary)
            raise ValidationError(
                f"Explizite Zuordnung erforderlich — offene Gegenbuchungen gefunden ({ids}). "
                "Bitte transfer_id, uuid oder reference angeben.",
                code="ambiguous_transfer",
                details={"candidate_ids": [int(r["id"]) for r in complementary]},
            )

    create_internal_transfer(
        conn,
        source_account=norm_source,
        target_account=norm_target,
        amount_eur=valid_amount,
        source_date=norm_source_date,
        target_date=norm_target_date,
        reference=norm_ref,
        fee_expense_id=fee_id,
        notes=norm_notes,
        record_uuid=explicit_uuid,
        private_accounts=private_accounts,
        audit_user=audit_user,
        auto_commit=False,
    )
    return "inserted"
