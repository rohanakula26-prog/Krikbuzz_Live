from app.main import db

email = input("Enter your registered account email: ").strip().lower()

connection = db()

user = connection.execute(
    "SELECT id, username, email, role FROM users WHERE lower(email)=?",
    (email,)
).fetchone()

if user is None:
    print("Account not found. Check your email.")
else:
    print("Account found:", dict(user))
    confirm = input("Promote this account to ADMIN? (yes/no): ")

    if confirm.lower() == "yes":
        connection.execute(
            "UPDATE users SET role='admin' WHERE id=?",
            (user["id"],)
        )
        connection.commit()
        print("SUCCESS: Admin role assigned.")
    else:
        print("No changes made.")

connection.close()
