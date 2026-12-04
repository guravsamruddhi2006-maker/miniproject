"""
Demo Data Seeder for Financial Filing Auditor.

Creates the documented demo senior-auditor account plus three sample 10-K
audits in different states (approved, approved, pending review).

The script is idempotent and safe to re-run:
* an existing demo account is reused, never overwritten;
* a demo filing that already exists for that account is skipped, so repeated
  runs do not create duplicate audits;
* the database is never reset or deleted.

Console output is ASCII-only so the script also runs in a Windows PowerShell
console using the default code page.
"""
import sys
import os

# Add backend directory to sys.path so app imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.database import UserRepository, AuditRepository, init_db
from app.core.security import hash_password
from app.services.audit_service import execute_audit


def _existing_filings(user_id: int) -> set:
    """Returns the (ticker, year) pairs already present for this user."""
    return {
        (audit.ticker.upper(), int(audit.year))
        for audit in AuditRepository.list_history(limit=200, user_id=user_id)
    }


def seed():
    print("[1/3] Initializing database schema...")
    init_db()

    print("[2/3] Preparing demo auditor account...")
    auditor_email = "auditor@example.com"
    existing_user = UserRepository.get_by_email(auditor_email)
    if existing_user:
        user = existing_user
        print(f"      Account already exists: {user.email} (role={user.role})")
    else:
        user = UserRepository.create(
            email=auditor_email,
            hashed_password=hash_password("Password123!"),
            full_name="Lead Financial Auditor",
            role="senior_auditor",
        )
        print(f"      Created account: {user.email} (role=senior_auditor)")

    print("[3/3] Seeding sample corporate filings...")
    seeded = _existing_filings(user.id)
    created = 0

    # 1. Microsoft 2023 10-K (approved)
    if ("MSFT", 2023) not in seeded:
        msft_audit = execute_audit(
            user_id=user.id, ticker="MSFT", year=2023, filing_type="10-K"
        )
        AuditRepository.update_review(
            audit_id=msft_audit.id,
            reviewer_id=user.id,
            overall_status="APPROVED",
            metric_updates=[
                {"metric_name": "Net Income", "decision": "APPROVE"}
            ],
        )
        created += 1
        print(f"      [Approved] MSFT 2023 10-K (audit #{msft_audit.id})")
    else:
        print("      [Skip] MSFT 2023 10-K already exists")

    # 2. Tesla 2023 10-K (approved)
    if ("TSLA", 2023) not in seeded:
        tsla_audit = execute_audit(
            user_id=user.id, ticker="TSLA", year=2023, filing_type="10-K"
        )
        AuditRepository.update_review(
            audit_id=tsla_audit.id,
            reviewer_id=user.id,
            overall_status="APPROVED",
            metric_updates=[
                {"metric_name": "Net Income", "decision": "APPROVE"}
            ],
        )
        created += 1
        print(f"      [Approved] TSLA 2023 10-K (audit #{tsla_audit.id})")
    else:
        print("      [Skip] TSLA 2023 10-K already exists")

    # 3. Apple 2023 10-K (pending human review with flagged items)
    if ("AAPL", 2023) not in seeded:
        aapl_audit = execute_audit(
            user_id=user.id, ticker="AAPL", year=2023, filing_type="10-K"
        )
        created += 1
        print(
            f"      [Pending Review] AAPL 2023 10-K (audit #{aapl_audit.id})"
        )
    else:
        print("      [Skip] AAPL 2023 10-K already exists")

    print("")
    print("Seeding finished successfully.")
    print(f"   New audits created: {created}")
    print("   Demo login: auditor@example.com / Password123!")


if __name__ == "__main__":
    seed()
