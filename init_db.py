from app import app
from models import db, User

ADMIN_EMAIL = 'admin@example.com'
ADMIN_PASSWORD = 'admin123'
ADMIN_NAME = 'Admin'

with app.app_context():
    db.create_all()
    print('DB URL:', db.engine.url)

    existing = User.query.filter_by(email=ADMIN_EMAIL).first()
    if existing:
        print(f'Admin {ADMIN_EMAIL} already exists. Resetting password.')
        existing.set_password(ADMIN_PASSWORD)
        existing.role = 'admin'
    else:
        print(f'Creating admin {ADMIN_EMAIL}...')
        admin = User(name=ADMIN_NAME, email=ADMIN_EMAIL, role='admin')
        admin.set_password(ADMIN_PASSWORD)
        db.session.add(admin)

    db.session.commit()

    check = User.query.filter_by(email=ADMIN_EMAIL).first()
    print('Verified:', check is not None,
          '| id=', check.id if check else None,
          '| pw_ok=', check.check_password(ADMIN_PASSWORD) if check else None)