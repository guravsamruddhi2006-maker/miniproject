"""
SQLite Database Layer for Financial Filing Auditor.
Manages connection, table creation, append-only audit trail logs, document storage, and queries.
Includes connection reuse and 30s lock timeout to prevent SQLite concurrency deadlocks.
"""
import json
import math
import sqlite3
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from app.core.config import DATABASE_FILE
from app.models.user import User
from app.models.audit import FilingAudit, ExtractedMetricModel, AuditLogModel, DocumentModel
from app.schemas.audit import AuditStatus, MetricStatus


def get_db_connection(timeout: float = 30.0):
    """
    Returns a configured SQLite connection with row factory and timeout.
    """
    conn = sqlite3.connect(DATABASE_FILE, timeout=timeout, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _correction_context_note(
    context: Dict[str, Any], old_value: float, new_value: float
) -> str:
    """
    Builds the immutable SEC/variance context stored with a correction.

    ``context`` comes from the genuine reconciliation report (never invented).
    When no comparable SEC fact exists, the note says so explicitly instead of
    printing a misleading zero variance.
    """
    xbrl_value = context.get("xbrl_value")
    if xbrl_value is None:
        return "No comparable SEC XBRL fact was available for this metric."

    def variance(value: float) -> Optional[float]:
        try:
            reference = float(xbrl_value)
            if reference == 0:
                return None
            return round(((float(value) - reference) / abs(reference)) * 100, 2)
        except (TypeError, ValueError):
            return None

    before = variance(old_value)
    after = variance(new_value)
    if before is None or after is None:
        return f"SEC XBRL value: {xbrl_value}; variance could not be computed."
    return (
        f"SEC XBRL value: {xbrl_value}; "
        f"variance before correction: {before:.2f}%; "
        f"variance after correction: {after:.2f}%."
    )


def init_db():
    """
    Initializes database tables for users, audits, extracted metrics, documents, and append-only audit logs.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    # Users Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        hashed_password TEXT NOT NULL,
        full_name TEXT,
        role TEXT DEFAULT 'auditor',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Documents Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        audit_id INTEGER,
        filename TEXT NOT NULL,
        file_path TEXT NOT NULL,
        file_size INTEGER NOT NULL,
        mime_type TEXT DEFAULT 'application/pdf',
        page_count INTEGER,
        text_preview TEXT,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Filing Audits Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS filing_audits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        ticker TEXT NOT NULL,
        year INTEGER NOT NULL,
        filing_type TEXT NOT NULL,
        status TEXT NOT NULL,
        requires_human_review BOOLEAN NOT NULL,
        confidence_overall REAL NOT NULL,
        -- NULL means "no SEC reconciliation is available". Never default to a
        -- fabricated accuracy score.
        xbrl_accuracy REAL,
        document_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        reviewed_at TIMESTAMP,
        reviewer_id INTEGER,
        FOREIGN KEY (user_id) REFERENCES users (id),
        FOREIGN KEY (document_id) REFERENCES documents (id)
    )
    """)

    # Extracted Metrics Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS extracted_metrics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        audit_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        value REAL NOT NULL,
        original_value REAL,
        unit TEXT DEFAULT 'USD',
        period TEXT,
        confidence_score REAL NOT NULL,
        source_snippet TEXT,
        status TEXT NOT NULL,
        validation_notes TEXT,
        FOREIGN KEY (audit_id) REFERENCES filing_audits (id) ON DELETE CASCADE
    )
    """)

    # Append-Only Audit Logs Table (Immutable Decision Trail)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        audit_id INTEGER NOT NULL,
        metric_name TEXT,
        action TEXT NOT NULL,
        previous_value REAL,
        new_value REAL,
        previous_status TEXT,
        new_status TEXT,
        reviewer_id INTEGER,
        reviewer_email TEXT,
        comments TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (audit_id) REFERENCES filing_audits (id) ON DELETE CASCADE
    )
    """)

    # Safely migrate columns if an existing table lacked document_id or
    # xbrl_accuracy. New columns are nullable: NULL means unknown/unavailable.
    try:
        cursor.execute("ALTER TABLE filing_audits ADD COLUMN xbrl_accuracy REAL")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE filing_audits ADD COLUMN document_id INTEGER")
    except Exception:
        pass
    # Phase 4 additive migrations: preserve extracted values and document text.
    for migration in (
        "ALTER TABLE extracted_metrics ADD COLUMN original_value REAL",
        "ALTER TABLE extracted_metrics ADD COLUMN period TEXT",
        "ALTER TABLE documents ADD COLUMN page_count INTEGER",
        "ALTER TABLE documents ADD COLUMN text_preview TEXT",
        "ALTER TABLE documents ADD COLUMN identity_json TEXT",
    ):
        try:
            cursor.execute(migration)
        except Exception:
            pass

    # Stabilisation migration (B5): earlier phases stored the schema default
    # 95.0 for every filing even when no SEC reconciliation had happened.
    # Those legacy rows are provable by two facts:
    #   * their extracted metrics predate reporting periods (period IS NULL);
    #   * they have no uploaded document.
    # Genuine reconciliations always store a reporting period on every metric,
    # so this only resets the fabricated placeholders to "unknown" (NULL).
    # It is idempotent and does not delete audits, metrics or logs.
    cursor.execute(
        """
        UPDATE filing_audits
           SET xbrl_accuracy = NULL
         WHERE xbrl_accuracy = 95.0
           AND document_id IS NULL
           AND NOT EXISTS (
                 SELECT 1
                   FROM extracted_metrics m
                  WHERE m.audit_id = filing_audits.id
                    AND m.period IS NOT NULL
           )
        """
    )

    conn.commit()
    conn.close()


# Ensure tables are created immediately when database module loads
init_db()


class UserRepository:
    @staticmethod
    def create(email: str, hashed_password: str, full_name: Optional[str] = None, role: str = "auditor") -> User:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (email, hashed_password, full_name, role) VALUES (?, ?, ?, ?)",
            (email.lower(), hashed_password, full_name, role),
        )
        user_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return User(id=user_id, email=email.lower(), hashed_password=hashed_password, full_name=full_name, role=role)

    @staticmethod
    def get_by_email(email: str) -> Optional[User]:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email = ?", (email.lower(),))
        row = cursor.fetchone()
        conn.close()
        if not row:
            return None
        return User(
            id=row["id"],
            email=row["email"],
            hashed_password=row["hashed_password"],
            full_name=row["full_name"],
            role=row["role"],
            created_at=datetime.fromisoformat(row["created_at"]) if isinstance(row["created_at"], str) else row["created_at"],
        )

    @staticmethod
    def get_by_id(user_id: int) -> Optional[User]:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        conn.close()
        if not row:
            return None
        return User(
            id=row["id"],
            email=row["email"],
            hashed_password=row["hashed_password"],
            full_name=row["full_name"],
            role=row["role"],
            created_at=datetime.fromisoformat(row["created_at"]) if isinstance(row["created_at"], str) else row["created_at"],
        )


class DocumentRepository:
    @staticmethod
    def create_document(
        filename: str,
        file_path: str,
        file_size: int,
        mime_type: str = "application/pdf",
        audit_id: Optional[int] = None,
        page_count: Optional[int] = None,
        text_preview: Optional[str] = None,
        identity: Optional[Dict[str, Any]] = None,
    ) -> DocumentModel:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO documents
            (filename, file_path, file_size, mime_type, audit_id, page_count, text_preview, identity_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                filename,
                file_path,
                file_size,
                mime_type,
                audit_id,
                page_count,
                text_preview,
                json.dumps(identity) if identity else None,
            ),
        )
        doc_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return DocumentModel(
            id=doc_id,
            filename=filename,
            file_path=file_path,
            file_size=file_size,
            mime_type=mime_type,
            audit_id=audit_id,
            page_count=page_count,
            text_preview=text_preview,
            identity=identity,
        )

    @staticmethod
    def delete_document(doc_id: int) -> None:
        """Removes a document row when processing fails before an audit exists."""
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()
        conn.close()

    @staticmethod
    def get_document(doc_id: int) -> Optional[DocumentModel]:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,))
        row = cursor.fetchone()
        conn.close()
        if not row:
            return None
        identity = None
        if "identity_json" in row.keys() and row["identity_json"]:
            try:
                identity = json.loads(row["identity_json"])
            except (TypeError, ValueError):
                identity = None
        return DocumentModel(
            id=row["id"],
            filename=row["filename"],
            file_path=row["file_path"],
            file_size=row["file_size"],
            mime_type=row["mime_type"],
            audit_id=row["audit_id"],
            uploaded_at=datetime.fromisoformat(row["uploaded_at"]) if isinstance(row["uploaded_at"], str) else row["uploaded_at"],
            page_count=row["page_count"] if "page_count" in row.keys() else None,
            text_preview=row["text_preview"] if "text_preview" in row.keys() else None,
            identity=identity,
        )


class AuditLogRepository:
    @staticmethod
    def append_log(
        audit_id: int,
        action: str,
        metric_name: Optional[str] = None,
        previous_value: Optional[float] = None,
        new_value: Optional[float] = None,
        previous_status: Optional[str] = None,
        new_status: Optional[str] = None,
        reviewer_id: Optional[int] = None,
        reviewer_email: Optional[str] = None,
        comments: Optional[str] = None,
        conn: Optional[sqlite3.Connection] = None,
    ) -> AuditLogModel:
        should_close = False
        if conn is None:
            conn = get_db_connection()
            should_close = True

        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO audit_logs 
            (audit_id, metric_name, action, previous_value, new_value, previous_status, new_status, reviewer_id, reviewer_email, comments)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                metric_name,
                action,
                previous_value,
                new_value,
                previous_status,
                new_status,
                reviewer_id,
                reviewer_email,
                comments,
            ),
        )
        log_id = cursor.lastrowid
        if should_close:
            conn.commit()
            conn.close()

        return AuditLogModel(
            id=log_id,
            audit_id=audit_id,
            action=action,
            metric_name=metric_name,
            previous_value=previous_value,
            new_value=new_value,
            previous_status=previous_status,
            new_status=new_status,
            reviewer_id=reviewer_id,
            reviewer_email=reviewer_email,
            comments=comments,
            created_at=datetime.now(timezone.utc),
        )

    @staticmethod
    def get_logs_for_audit(audit_id: int) -> List[AuditLogModel]:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM audit_logs WHERE audit_id = ? ORDER BY id ASC", (audit_id,))
        rows = cursor.fetchall()
        conn.close()

        logs = []
        for r in rows:
            logs.append(
                AuditLogModel(
                    id=r["id"],
                    audit_id=r["audit_id"],
                    action=r["action"],
                    metric_name=r["metric_name"],
                    previous_value=float(r["previous_value"]) if r["previous_value"] is not None else None,
                    new_value=float(r["new_value"]) if r["new_value"] is not None else None,
                    previous_status=r["previous_status"],
                    new_status=r["new_status"],
                    reviewer_id=r["reviewer_id"],
                    reviewer_email=r["reviewer_email"],
                    comments=r["comments"],
                    created_at=datetime.fromisoformat(r["created_at"]) if isinstance(r["created_at"], str) else r["created_at"],
                )
            )
        return logs


class AuditRepository:
    @staticmethod
    def create_audit(
        user_id: int,
        ticker: str,
        year: int,
        filing_type: str,
        status: str,
        requires_human_review: bool,
        confidence_overall: float,
        metrics: List[dict],
        document_id: Optional[int] = None,
        xbrl_accuracy: Optional[float] = None,
        document_identity: Optional[Dict[str, Any]] = None,
        validation_flagged: bool = False,
    ) -> FilingAudit:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO filing_audits 
            (user_id, ticker, year, filing_type, status, requires_human_review, confidence_overall, xbrl_accuracy, document_id) 
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, ticker.upper(), year, filing_type, status, requires_human_review, confidence_overall, xbrl_accuracy, document_id),
        )
        audit_id = cursor.lastrowid

        created_metrics = []
        for m in metrics:
            original_value = m.get("original_value")
            if original_value is None:
                original_value = m["value"]
            cursor.execute(
                """
                INSERT INTO extracted_metrics
                (audit_id, name, value, original_value, unit, period,
                 confidence_score, source_snippet, status, validation_notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    m["name"],
                    m["value"],
                    original_value,
                    m.get("unit", "USD"),
                    m.get("period"),
                    m["confidence_score"],
                    m.get("source_snippet"),
                    m.get("status", MetricStatus.AUTO_VERIFIED.value),
                    m.get("validation_notes"),
                ),
            )
            metric_id = cursor.lastrowid
            created_metrics.append(
                ExtractedMetricModel(
                    id=metric_id,
                    audit_id=audit_id,
                    name=m["name"],
                    value=m["value"],
                    original_value=original_value,
                    unit=m.get("unit", "USD"),
                    period=m.get("period"),
                    confidence_score=m["confidence_score"],
                    source_snippet=m.get("source_snippet"),
                    status=m.get("status", MetricStatus.AUTO_VERIFIED.value),
                    validation_notes=m.get("validation_notes"),
                )
            )

        # Append initial immutable audit log using the same connection before
        # commit. Every intake is queued for mandatory human review: the engine
        # never records an automatic approval, regardless of confidence, SEC
        # availability, or a zero variance.
        user = UserRepository.get_by_id(user_id)
        action_name = "AUDIT_PENDING_REVIEW"
        review_note = (
            "Filing queued for mandatory human review. No automatic approval "
            "was applied."
        )
        if validation_flagged:
            review_note += " Validation flags were raised during extraction."
        AuditLogRepository.append_log(
            audit_id=audit_id,
            action=action_name,
            reviewer_id=user_id,
            reviewer_email=user.email if user else "system@agent",
            comments=(
                f"Automated filing intake and validation completed with "
                f"confidence {confidence_overall * 100:.0f}%. {review_note}"
            ),
            conn=conn,
        )

        document_filename = None
        document_page_count = None
        document_text_preview = None
        stored_identity = document_identity
        if document_id:
            cursor.execute(
                "SELECT filename, page_count, text_preview, identity_json "
                "FROM documents WHERE id = ?",
                (document_id,),
            )
            doc_row = cursor.fetchone()
            if doc_row:
                document_filename = doc_row["filename"]
                document_page_count = (
                    doc_row["page_count"]
                    if "page_count" in doc_row.keys()
                    else None
                )
                document_text_preview = (
                    doc_row["text_preview"]
                    if "text_preview" in doc_row.keys()
                    else None
                )
                if (
                    stored_identity is None
                    and "identity_json" in doc_row.keys()
                    and doc_row["identity_json"]
                ):
                    try:
                        stored_identity = json.loads(doc_row["identity_json"])
                    except (TypeError, ValueError):
                        stored_identity = None

        conn.commit()
        conn.close()

        audit = FilingAudit(
            id=audit_id,
            user_id=user_id,
            ticker=ticker.upper(),
            year=year,
            filing_type=filing_type,
            status=status,
            requires_human_review=requires_human_review,
            confidence_overall=confidence_overall,
            xbrl_accuracy=xbrl_accuracy,
            document_id=document_id,
            document_filename=document_filename,
            document_page_count=document_page_count,
            document_text_preview=document_text_preview,
            document_identity=stored_identity,
        )
        audit.metrics = created_metrics
        audit.logs = AuditLogRepository.get_logs_for_audit(audit_id)
        return audit

    @staticmethod
    def get_audit(audit_id: int) -> Optional[FilingAudit]:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM filing_audits WHERE id = ?", (audit_id,))
        audit_row = cursor.fetchone()
        if not audit_row:
            conn.close()
            return None

        cursor.execute("SELECT * FROM extracted_metrics WHERE audit_id = ?", (audit_id,))
        metric_rows = cursor.fetchall()

        doc_filename = None
        doc_page_count = None
        doc_text_preview = None
        doc_identity = None
        doc_id = audit_row["document_id"] if "document_id" in audit_row.keys() else None
        if doc_id:
            cursor.execute(
                "SELECT filename, page_count, text_preview, identity_json "
                "FROM documents WHERE id = ?",
                (doc_id,),
            )
            doc_row = cursor.fetchone()
            if doc_row:
                doc_filename = doc_row["filename"]
                doc_page_count = (
                    doc_row["page_count"]
                    if "page_count" in doc_row.keys()
                    else None
                )
                doc_text_preview = (
                    doc_row["text_preview"]
                    if "text_preview" in doc_row.keys()
                    else None
                )
                if "identity_json" in doc_row.keys() and doc_row["identity_json"]:
                    try:
                        doc_identity = json.loads(doc_row["identity_json"])
                    except (TypeError, ValueError):
                        doc_identity = None

        conn.close()

        xbrl_acc = None
        if (
            "xbrl_accuracy" in audit_row.keys()
            and audit_row["xbrl_accuracy"] is not None
        ):
            xbrl_acc = float(audit_row["xbrl_accuracy"])

        audit = FilingAudit(
            id=audit_row["id"],
            user_id=audit_row["user_id"],
            ticker=audit_row["ticker"],
            year=audit_row["year"],
            filing_type=audit_row["filing_type"],
            status=audit_row["status"],
            requires_human_review=bool(audit_row["requires_human_review"]),
            confidence_overall=float(audit_row["confidence_overall"]),
            xbrl_accuracy=xbrl_acc,
            document_id=doc_id,
            document_filename=doc_filename,
            document_page_count=doc_page_count,
            document_text_preview=doc_text_preview,
            document_identity=doc_identity,
            created_at=datetime.fromisoformat(audit_row["created_at"]) if isinstance(audit_row["created_at"], str) else audit_row["created_at"],
            reviewed_at=datetime.fromisoformat(audit_row["reviewed_at"]) if audit_row["reviewed_at"] else None,
            reviewer_id=audit_row["reviewer_id"],
        )
        for r in metric_rows:
            audit.metrics.append(
                ExtractedMetricModel(
                    id=r["id"],
                    audit_id=r["audit_id"],
                    name=r["name"],
                    value=float(r["value"]),
                    original_value=(
                        float(r["original_value"])
                        if "original_value" in r.keys()
                        and r["original_value"] is not None
                        else None
                    ),
                    unit=r["unit"],
                    period=r["period"] if "period" in r.keys() else None,
                    confidence_score=float(r["confidence_score"]),
                    source_snippet=r["source_snippet"],
                    status=r["status"],
                    validation_notes=r["validation_notes"],
                )
            )
        audit.logs = AuditLogRepository.get_logs_for_audit(audit_id)
        return audit

    @staticmethod
    def update_review(
        audit_id: int,
        reviewer_id: int,
        overall_decision: str,
        metric_updates: List[dict],
        comments: Optional[str] = None,
        sec_context: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Optional[FilingAudit]:
        """
        Applies an authorised human review decision.

        ``overall_decision`` is one of ``APPROVE``, ``REJECT``, ``SAVE`` (or the
        legacy ``EDIT`` alias). ``SAVE``/``EDIT`` persist corrections while
        leaving the audit in ``PENDING_REVIEW``; only ``APPROVE`` and ``REJECT``
        finalise it. The audit trail is append-only and every write happens in
        a single SQLite transaction, so a validation failure leaves the audit
        and its metrics untouched.
        """
        existing = AuditRepository.get_audit(audit_id)
        if not existing:
            return None

        decision = (overall_decision or "").strip().upper()
        status_map = {
            "APPROVE": AuditStatus.APPROVED.value,
            "REJECT": AuditStatus.REJECTED.value,
            "SAVE": AuditStatus.PENDING_REVIEW.value,
            "EDIT": AuditStatus.PENDING_REVIEW.value,
        }
        if decision not in status_map:
            raise ValueError(f"Unsupported review decision: {overall_decision!r}.")

        terminal_statuses = {
            AuditStatus.APPROVED.value,
            AuditStatus.COMPLETED.value,
            AuditStatus.REJECTED.value,
        }
        if existing.status in terminal_statuses:
            raise ValueError(
                f"Audit #{audit_id} is already {existing.status} and can no "
                "longer be modified."
            )

        reason = (comments or "").strip()
        if decision == "REJECT" and not reason:
            raise ValueError("A rejection reason is required.")

        target_status = status_map[decision]
        finalised = decision in {"APPROVE", "REJECT"}

        user = UserRepository.get_by_id(reviewer_id)
        reviewer_email = user.email if user else f"user:{reviewer_id}"

        metric_dict = {m.name: m for m in existing.metrics}
        conn = get_db_connection()
        cursor = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()

        try:
            if finalised:
                cursor.execute(
                    """
                    UPDATE filing_audits
                    SET status = ?, requires_human_review = 0,
                        reviewed_at = ?, reviewer_id = ?
                    WHERE id = ?
                    """,
                    (target_status, now, reviewer_id, audit_id),
                )
            else:
                # Saving corrections never approves the filing. It stays in the
                # human-review queue until an auditor makes a final decision.
                cursor.execute(
                    """
                    UPDATE filing_audits
                    SET status = ?, requires_human_review = 1
                    WHERE id = ?
                    """,
                    (target_status, audit_id),
                )

            for update in metric_updates:
                name = update.get("metric_name")
                corrected = update.get("corrected_value")
                notes = (update.get("reviewer_notes") or "").strip()
                item_decision = (update.get("decision") or "").upper()
                orig_m = metric_dict.get(name)

                if not orig_m:
                    # Unknown metric names are rejected by the API before the
                    # repository is called. Ignore defensively in case of a
                    # legacy client.
                    continue

                if corrected is not None:
                    try:
                        numeric_corrected = float(corrected)
                    except (TypeError, ValueError):
                        raise ValueError(
                            f"The corrected value for {name} must be numeric."
                        )
                    if not math.isfinite(numeric_corrected):
                        raise ValueError(
                            f"The corrected value for {name} must be a finite number."
                        )
                    if not notes:
                        raise ValueError(
                            f"A reason is required when correcting {name}."
                        )

                    context = (sec_context or {}).get(name) or {}
                    context_note = _correction_context_note(
                        context, orig_m.value, numeric_corrected
                    )
                    log_comment = f"{notes}. {context_note}".strip()

                    # Preserve the first extracted value forever. Subsequent
                    # corrections keep the same original while previous_value
                    # records the value that was just replaced.
                    cursor.execute(
                        """
                        UPDATE extracted_metrics
                        SET value = ?,
                            status = ?,
                            validation_notes = ?,
                            original_value = COALESCE(original_value, ?)
                        WHERE audit_id = ? AND name = ?
                        """,
                        (
                            numeric_corrected,
                            MetricStatus.MANUALLY_EDITED.value,
                            notes,
                            orig_m.value,
                            audit_id,
                            name,
                        ),
                    )
                    AuditLogRepository.append_log(
                        audit_id=audit_id,
                        action="METRIC_CORRECTED",
                        metric_name=name,
                        previous_value=orig_m.value,
                        new_value=numeric_corrected,
                        previous_status=orig_m.status,
                        new_status=MetricStatus.MANUALLY_EDITED.value,
                        reviewer_id=reviewer_id,
                        reviewer_email=reviewer_email,
                        comments=log_comment or f"Manual override for {name}",
                        conn=conn,
                    )
                elif item_decision == "APPROVE":
                    cursor.execute(
                        """
                        UPDATE extracted_metrics
                        SET status = ?
                        WHERE audit_id = ? AND name = ?
                        """,
                        (MetricStatus.APPROVED.value, audit_id, name),
                    )
                    AuditLogRepository.append_log(
                        audit_id=audit_id,
                        action="METRIC_APPROVED",
                        metric_name=name,
                        previous_value=orig_m.value,
                        new_value=orig_m.value,
                        previous_status=orig_m.status,
                        new_status=MetricStatus.APPROVED.value,
                        reviewer_id=reviewer_id,
                        reviewer_email=reviewer_email,
                        comments=notes or "Metric verified against filing evidence.",
                        conn=conn,
                    )
                elif item_decision == "REJECT":
                    cursor.execute(
                        """
                        UPDATE extracted_metrics
                        SET status = ?
                        WHERE audit_id = ? AND name = ?
                        """,
                        (MetricStatus.FLAGGED.value, audit_id, name),
                    )
                    AuditLogRepository.append_log(
                        audit_id=audit_id,
                        action="METRIC_REJECTED",
                        metric_name=name,
                        previous_value=orig_m.value,
                        new_value=orig_m.value,
                        previous_status=orig_m.status,
                        new_status=MetricStatus.FLAGGED.value,
                        reviewer_id=reviewer_id,
                        reviewer_email=reviewer_email,
                        comments=notes or f"Metric rejected during human review: {name}",
                        conn=conn,
                    )

            action_by_decision = {
                "APPROVE": "AUDIT_APPROVED",
                "REJECT": "AUDIT_REJECTED",
                "SAVE": "AUDIT_CORRECTIONS_SAVED",
                "EDIT": "AUDIT_CORRECTIONS_SAVED",
            }
            default_comments = {
                "APPROVE": "Filing approved after human review.",
                "REJECT": "Filing rejected after human review.",
                "SAVE": "Auditor corrections saved; filing remains pending review.",
                "EDIT": "Auditor corrections saved; filing remains pending review.",
            }
            AuditLogRepository.append_log(
                audit_id=audit_id,
                action=action_by_decision[decision],
                previous_status=existing.status,
                new_status=target_status,
                reviewer_id=reviewer_id,
                reviewer_email=reviewer_email,
                comments=reason or default_comments[decision],
                conn=conn,
            )

            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return AuditRepository.get_audit(audit_id)

    @staticmethod
    def list_history(limit: int = 50, user_id: Optional[int] = None) -> List[FilingAudit]:
        """
        Returns recent audits, newest first.

        When ``user_id`` is provided the result is restricted to that owner.
        Passing ``None`` returns the global review queue and is reserved for
        privileged callers (senior auditors/administrators).
        """
        conn = get_db_connection()
        cursor = conn.cursor()
        if user_id is None:
            cursor.execute("SELECT id FROM filing_audits ORDER BY id DESC LIMIT ?", (limit,))
        else:
            cursor.execute(
                "SELECT id FROM filing_audits WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
        ids = [row["id"] for row in cursor.fetchall()]
        conn.close()

        audits = []
        for a_id in ids:
            audit = AuditRepository.get_audit(a_id)
            if audit:
                audits.append(audit)
        return audits
