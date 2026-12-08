# Unified Management System (UMS)

A centralized, web-based management platform developed using **Python, Django, and MySQL**. The Unified Management System brings multiple management operations together into a single application, allowing individuals and organizations to manage their activities through separate, role-based modules.

## 🚀 Project Overview

The Unified Management System (UMS) is designed to simplify and centralize different management activities. Instead of using separate applications for different departments, users can access the required management system through one unified platform.

The application supports personal workspaces and organization-based workspaces with role-based permissions and controlled module access.

## ✨ Key Features

- **User Authentication:** Secure registration, login, and user management.
- **Organization Management:** Supports personal and organization-based workspaces.
- **Role-Based Access Control:** Different roles and permissions for different users.
- **Module Switching:** Access the assigned management module.
- **Student Management:** Manage student-related academic information.
- **Employee Management:** Manage employee information and attendance.
- **Inventory Management:** Manage products, suppliers, purchases, and stock.
- **Hospital Management:** Manage patients, doctors, appointments, and medical records.
- **Business Management:** Manage customers, projects, and tasks.
- **Audit Logging:** Maintain records of important system activities.
- **Notifications:** Provide system-related notifications.
- **Reports:** Support management reporting.
- **MySQL Database:** Persistent database storage.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Django | Backend web framework |
| MySQL | Relational database |
| Django ORM | Database operations |
| HTML | Web page structure |
| CSS | Styling |
| JavaScript | Frontend interactions |
| MySQL Workbench | Database management |
| VS Code | Development environment |
| Git & GitHub | Version control |

## 📂 Project Folder Structure

```text
Unified-management-System/
│
├── .vscode/                 # VS Code configuration
│
├── accounts/                # User authentication and accounts
│
├── audit/                   # Audit logs and activity tracking
│
├── business/                # Business management module
│
├── config/                  # Main Django project configuration
│
├── core/                    # Core application functionality
│
├── employee/                # Employee management module
│
├── hospital/                # Hospital management module
│
├── inventory/               # Inventory management module
│
├── module_switcher/          # Module selection and switching
│
├── notifications/            # Notification management
│
├── organizations/            # Organization and workspace management
│
├── permissions/              # Roles and permission management
│
├── reports/                  # Reports and reporting functionality
│
├── static/                   # Static files (CSS, JS, images)
│
├── student/                  # Student management module
│
├── templates/                # Django HTML templates
│
├── .env.example              # Environment variable template
├── .gitignore                # Git ignored files
├── manage.py                 # Django management script
├── requirements.txt          # Python dependencies
└── README.md                 # Project documentation
```

## 🏗️ System Architecture

The application follows Django's Model-View-Template (MVT) architecture.

1. **Model:** Handles database structure and database operations using Django ORM.
2. **View:** Handles application logic, authentication, permissions, and requests.
3. **Template:** Displays the user interface using HTML templates.
4. **Database:** MySQL stores application data permanently.

### Management Modules

| Module | Description |
|---|---|
| Student Management | Student records, courses, departments, attendance, examinations, and marks. |
| Employee Management | Employee details, designations, attendance, leave requests, and payroll. |
| Inventory Management | Products, categories, suppliers, purchases, sales, and stock movements. |
| Hospital Management | Patients, doctors, appointments, medical records, prescriptions, and bills. |
| Business Management | Customers, projects, and tasks. |

## 🔐 Role-Based Access Control

UMS uses a role-based permission system to control access to application features.

- Platform Super Admin
- Organization Administrator
- Module-level Administrator
- Department-level or operational users

Permissions are checked on the server to ensure users can access only the resources they are authorized to use.

## ⚙️ Installation and Setup

### Prerequisites

- Python 3.12 or newer
- MySQL 8.0 or compatible MariaDB
- MySQL Workbench (optional)
- Visual Studio Code
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/arjungaja9587/Unified-management-System.git
```

Navigate into the project:

```bash
cd Unified-management-System
```

### 2. Create a Virtual Environment

```bash
py -m venv .venv
```

Activate it in Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure MySQL Database

Open MySQL Workbench and execute:

```sql
CREATE DATABASE ums_database
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;

CREATE USER 'ums_app'@'127.0.0.1'
IDENTIFIED BY 'your_strong_password';

GRANT ALL PRIVILEGES ON ums_database.*
TO 'ums_app'@'127.0.0.1';

FLUSH PRIVILEGES;
```

### 5. Configure Environment Variables

Create a local `.env` file from the example:

```powershell
Copy-Item .env.example .env
```

Update the database credentials and Django secret key in `.env`.

Keep your `.env` file private. Never upload database passwords or secret keys to GitHub.

### 6. Apply Database Migrations

```bash
python manage.py makemigrations
python manage.py migrate
```

### 7. Check Database Connection

```bash
python manage.py check --database default
```

### 8. Create Superuser

```bash
python manage.py createsuperuser
```

### 9. Run the Development Server

```bash
python manage.py runserver
```

Open the application:

http://127.0.0.1:8000/

Django Admin:

http://127.0.0.1:8000/admin/

## 🗄️ Database

**Database Name:** `ums_database`

The application uses MySQL as its permanent database and Django ORM for database operations.

The database supports:

- User accounts and authentication
- Organizations and workspaces
- Roles and permissions
- Module access assignments
- Student and employee records
- Inventory records
- Hospital records
- Business records
- Notifications and audit logs

Django migrations are used to maintain database schema changes.

## 🔄 Application Workflow

1. User registers or logs into the application.
2. The system authenticates the user.
3. The application identifies the user's workspace and assigned module.
4. Role-based permissions are checked.
5. The user is redirected to the authorized management module.
6. The user performs operations within the assigned module.
7. Relevant activities are recorded through the audit system.

## 🎯 Project Objectives

- Build a centralized management platform.
- Reduce the need for multiple independent management applications.
- Provide secure user authentication and authorization.
- Support individual and organization-based workspaces.
- Simplify management operations through separate modules.
- Maintain reliable data storage using MySQL.

## 🔮 Future Enhancements

- Advanced analytics and dashboards.
- Improved reporting and data visualization.
- Enhanced notification system.
- Additional management modules.
- Advanced administrative controls.

## 👨‍💻 Developer

**Arjun G**

MCA Student | Python | Django | MySQL | Software Development

GitHub: https://github.com/arjungaja9587

## 📄 License

This project is currently developed as an academic and software development project.
