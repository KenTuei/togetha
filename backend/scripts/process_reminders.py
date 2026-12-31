from app.db.session import SessionLocal
from app.services.reminder_processor import process_due_reminders


def main() -> None:
    with SessionLocal() as db:
        result = process_due_reminders(db)
    print(
        "Reminder batch: "
        f"{result['delivered']} delivered, "
        f"{result['failed']} failed, "
        f"{result['cancelled']} cancelled."
    )


if __name__ == "__main__":
    main()
