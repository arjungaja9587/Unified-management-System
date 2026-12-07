# Unified Management System (UMS)

UMS is a free Django management platform. MySQL is the configured application database. The data model is scoped to workspaces, allowing a personal workspace without an organization and organization workspaces with memberships and roles.

## Database foundation

- Custom Django `accounts.User` model; passwords remain handled by Django's authentication hashers.
- Organizations, workspaces, memberships, scoped roles and permissions.
- Five seeded management modules and one assigned system per user/workspace. Administrators change assignments through the audited access workflow; old grants remain as revoked history.
- Module-scoped roles are attached to a workspace access grant. A role can grant permissions only from its assigned system; organization membership roles remain for organization-wide permissions.
- Workspace-scoped models and querysets for student, employee, inventory, hospital, business, notifications, audit logs, and uploads.
- Indexed lookup fields, UUID identifiers for domain records, database uniqueness/check constraints, and `DecimalField` values for amounts.
- Module-scoped access uses `Model.objects.for_user(user)`. Hospital medical-record and prescription querysets require their respective read permission; use the audited access service in `audit.services` for medical record views.
- Inventory stock changes are recorded with an atomic transaction by `inventory.models.record_stock_movement`.

The manager method `.for_user(user)` is the supported query path for request-facing data access. Continue applying permission checks in views/services; unrestricted ORM operations such as `.objects.all()` are for trusted administrative/system code only.

## Requirements

- Python 3.12 or newer
- MySQL 8.0 or a compatible MariaDB server
- MySQL Workbench (optional GUI for executing SQL and inspecting tables)
- Python packages in `requirements.txt`

## Setup on Windows PowerShell

### 1. Create the MySQL database and application user

In MySQL Workbench, connect as a database administrator, open a SQL tab, replace the sample password, and execute:

```sql
CREATE DATABASE ums_database
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER 'ums_app'@'127.0.0.1' IDENTIFIED BY 'replace-with-a-strong-local-password';
GRANT ALL PRIVILEGES ON ums_database.* TO 'ums_app'@'127.0.0.1';
FLUSH PRIVILEGES;
```

Do not use the example password in a real environment. The Django application user only needs access to `ums_database`.

### 2. Create the virtual environment and install dependencies

From the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3. Configure the local `.env`

Copy the example and edit it locally; `.env` is ignored by Git:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set `DJANGO_SECRET_KEY` to a locally generated random secret and set the MySQL values to match the database user created above. Keep `MYSQL_DATABASE=ums_database`. Do not commit `.env`.

Generate a secret key locally, then copy its output into `DJANGO_SECRET_KEY` in `.env`:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### 4. Generate and apply migrations

The custom user migration already exists. Generate migrations for the added database models and apply them:

```powershell
python manage.py makemigrations
python manage.py migrate
```

### 5. Verify the actual MySQL connection

This command opens Django's configured database connection and reports whether it succeeds:

```powershell
python manage.py check --database default
```

The project is configured for MySQL, but a successful connection is not assumed until this command succeeds with your MySQL server and `.env` credentials.

### 6. Create an administrator and run locally

```powershell
python manage.py createsuperuser
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. Django admin is at <http://127.0.0.1:8000/admin/>.

## MySQL Workbench

After migrations succeed, refresh the `ums_database` schema in Workbench and inspect the generated tables, indexes, foreign keys, and constraints. Django migrations are the schema source of truth; do not make manual table changes that are not represented in migrations.

## Access-control behavior

Module access is checked on the server for dashboards and workspace-owned records. Existing organization roles are migrated into system-scoped role templates where their permissions map to a module; module grants are backfilled to a matching role when possible. Platform Super Admin is separate from workspace roles, and legacy global Super Admin permissions do not authorize workspace records. Sensitive hospital permissions must be explicitly granted.

Apply migrations only after confirming the configured MySQL server is compatible with the Django version installed from `requirements.txt`. Keep the existing database and `.env` credentials; migrations update the schema and role assignments without deleting user, workspace, or module-grant rows.
