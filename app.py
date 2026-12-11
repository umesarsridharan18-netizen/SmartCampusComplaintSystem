import os
import uuid
from io import BytesIO
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import mysql.connector

from dotenv import load_dotenv
from werkzeug.utils import secure_filename
from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, jsonify, flash, send_file
)

from flask_mail import Mail, Message

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
)

from services.ai_service import generate_ai_response


# ---------------- LOAD ENVIRONMENT VARIABLES ----------------

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)


# ---------------- FLASK CONFIGURATION ----------------

app = Flask(__name__)

app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "local-development-key"
)


# ---------------- IMAGE UPLOAD CONFIGURATION ----------------

UPLOAD_FOLDER = os.path.join(
    app.root_path, "static", "uploads"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {
    "png", "jpg", "jpeg", "webp"
}


def allowed_image(filename):
    return (
        bool(filename)
        and "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_IMAGE_EXTENSIONS
    )


# ---------------- GMAIL SMTP CONFIGURATION ----------------

app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USE_SSL"] = False
app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.getenv("MAIL_DEFAULT_SENDER")

mail = Mail(app)


# ---------------- EMAIL NOTIFICATION HELPER ----------------

def send_notification_email(recipient, subject, body):

    try:
        if not recipient:
            print("Email not sent: recipient is missing.")
            return False

        if (
            not app.config["MAIL_USERNAME"]
            or not app.config["MAIL_PASSWORD"]
        ):
            print("Email not sent: Gmail configuration is missing.")
            return False

        message = Message(
            subject=subject,
            recipients=[recipient],
            body=body
        )

        mail.send(message)

        print("Email sent successfully to:", recipient)
        return True

    except Exception as error:
        print("Email notification failed:", str(error))
        return False


# ---------------- DATABASE CONNECTION ----------------

def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME")
    )


# ---------------- HOME PAGE ----------------
def get
@app.route("/")
def home():
    return render_template("index.html")


# ---------------- DATABASE TEST ----------------

@app.route("/test-db")
def test_db():

    connection = None

    try:
        connection = get_db_connection()
        return "Database connected successfully!"

    except mysql.connector.Error as error:
        print("Database test error:", error)
        return "Database connection failed."

    finally:
        if connection and connection.is_connected():
            connection.close()


# ---------------- STUDENT REGISTRATION ----------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        department = request.form.get("department", "").strip()
        year = request.form.get("year")

        if not all([name, email, password, department, year]):
            flash("Please fill in all fields.")
            return render_template("register.html")

        try:
            year = int(year)

            if year < 1 or year > 6:
                raise ValueError

        except ValueError:
            flash("Please enter a valid academic year.")
            return render_template("register.html")

        hashed_password = generate_password_hash(password)

        connection = None
        cursor = None

        try:
            connection = get_db_connection()
            cursor = connection.cursor()

            cursor.execute("""
                INSERT INTO students
                (name, email, password, department, year)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                name,
                email,
                hashed_password,
                department,
                year
            ))

            connection.commit()

            flash("Registration successful! Please login.")
            return redirect(url_for("login"))

        except mysql.connector.IntegrityError:
            flash("This email is already registered.")

        except mysql.connector.Error as error:
            print("Registration error:", error)
            flash("Registration failed. Please try again.")

        finally:
            if cursor:
                cursor.close()

            if connection and connection.is_connected():
                connection.close()

    return render_template("register.html")



# ---------------- STUDENT LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    next_page = request.args.get("next") or request.form.get("next")

    if request.method == "POST":

        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        connection = None
        cursor = None

        try:
            connection = get_db_connection()
            cursor = connection.cursor(dictionary=True)

            cursor.execute("""
                SELECT *
                FROM students
                WHERE email = %s
            """, (email,))

            student = cursor.fetchone()

            if student and check_password_hash(
                student["password"], password
            ):

                session.clear()
                session["student_id"] = student["id"]
                session["student_name"] = student["name"]
                session["role"] = "student"

                if next_page == "settings":
                    return redirect(url_for("settings"))

                return redirect(url_for("student_dashboard"))

            flash("Invalid email or password.")

        except mysql.connector.Error as error:
            print("Student login error:", error)
            flash("Unable to login. Please try again.")

        finally:
            if cursor:
                cursor.close()

            if connection and connection.is_connected():
                connection.close()

    return render_template(
        "login.html",
        next_page=next_page
    )


# ---------------- STUDENT PROFILE MANAGEMENT ----------------

@app.route("/student-profile", methods=["GET", "POST"])
def student_profile():

    if (
        session.get("role") != "student"
        or "student_id" not in session
    ):
        flash("Please login first.")
        return redirect(url_for("login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        student_id = session["student_id"]

        if request.method == "POST":

            name = request.form.get("name", "").strip()
            department = request.form.get("department", "").strip()
            year_value = request.form.get("year", "").strip()

            current_password = request.form.get(
                "current_password", ""
            )
            new_password = request.form.get(
                "new_password", ""
            )
            confirm_password = request.form.get(
                "confirm_password", ""
            )

            if not name or not department or not year_value:
                flash(
                    "Please fill in your name, department "
                    "and academic year."
                )
                return redirect(url_for("student_profile"))

            try:
                year = int(year_value)

                if year < 1 or year > 6:
                    raise ValueError

            except ValueError:
                flash("Please enter a valid academic year (1 to 6).")
                return redirect(url_for("student_profile"))

            changing_password = bool(
                current_password
                or new_password
                or confirm_password
            )

            if changing_password:

                if not all([
                    current_password,
                    new_password,
                    confirm_password
                ]):
                    flash(
                        "Fill in all three password fields "
                        "to change your password."
                    )
                    return redirect(url_for("student_profile"))

                if len(new_password) < 8:
                    flash(
                        "Your new password must contain "
                        "at least 8 characters."
                    )
                    return redirect(url_for("student_profile"))

                if new_password != confirm_password:
                    flash("The new passwords do not match.")
                    return redirect(url_for("student_profile"))

                cursor.execute("""
                    SELECT password
                    FROM students
                    WHERE id = %s
                """, (student_id,))

                password_record = cursor.fetchone()

                if not password_record or not check_password_hash(
                    password_record["password"],
                    current_password
                ):
                    flash("Your current password is incorrect.")
                    return redirect(url_for("student_profile"))

                updated_password = generate_password_hash(
                    new_password
                )

                cursor.execute("""
                    UPDATE students
                    SET name = %s,
                        department = %s,
                        year = %s,
                        password = %s
                    WHERE id = %s
                """, (
                    name,
                    department,
                    year,
                    updated_password,
                    student_id
                ))

            else:

                cursor.execute("""
                    UPDATE students
                    SET name = %s,
                        department = %s,
                        year = %s
                    WHERE id = %s
                """, (
                    name,
                    department,
                    year,
                    student_id
                ))

            connection.commit()

            session["student_name"] = name

            flash("Your profile was updated successfully!")
            return redirect(url_for("student_profile"))

        cursor.execute("""
            SELECT id, name, email, department, year
            FROM students
            WHERE id = %s
        """, (student_id,))

        student = cursor.fetchone()

        if not student:
            session.clear()
            flash("Student account not found. Please login again.")
            return redirect(url_for("login"))

        return render_template(
            "student_profile.html",
            student=student
        )

    except mysql.connector.Error as error:

        if connection and connection.is_connected():
            connection.rollback()

        print("Student profile database error:", str(error))

        flash(
            "Unable to load or update your profile. Please try again."
        )
        return redirect(url_for("student_dashboard"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- STUDENT DASHBOARD ----------------

@app.route("/student-dashboard")
def student_dashboard():

    if (
        session.get("role") != "student"
        or "student_id" not in session
    ):
        return redirect(url_for("login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(status = 'Pending'), 0) AS pending,
                COALESCE(SUM(status = 'In Progress'), 0) AS in_progress,
                COALESCE(SUM(status = 'Resolved'), 0) AS resolved
            FROM complaints
            WHERE student_id = %s
        """, (session["student_id"],))

        stats = cursor.fetchone()

        return render_template(
            "student_dashboard.html",
            total_complaints=stats["total"] or 0,
            pending_complaints=stats["pending"] or 0,
            progress_complaints=stats["in_progress"] or 0,
            resolved_complaints=stats["resolved"] or 0
        )

    except mysql.connector.Error as error:
        print("Student dashboard error:", error)
        flash("Unable to load dashboard.")
        return redirect(url_for("login"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- SUBMIT COMPLAINT ----------------

@app.route("/submit-complaint", methods=["GET", "POST"])
def submit_complaint():

    if (
        session.get("role") != "student"
        or "student_id" not in session
    ):
        return redirect(url_for("login"))

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()

        image = request.files.get("complaint_image")

        image_path = None
        saved_image_path = None

        if not title or not description:
            flash("Please enter the complaint title and description.")
            return render_template("submit_complaint.html")

        if image and image.filename:

            if not allowed_image(image.filename):
                flash("Only PNG, JPG, JPEG and WEBP images are allowed.")
                return render_template("submit_complaint.html")

            original_filename = secure_filename(image.filename)
            extension = original_filename.rsplit(".", 1)[1].lower()

            unique_filename = f"{uuid.uuid4().hex}.{extension}"

            image_path = "uploads/" + unique_filename

            saved_image_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                unique_filename
            )

        connection = None
        cursor = None

        try:
            if image_path:
                image.save(saved_image_path)

            connection = get_db_connection()
            cursor = connection.cursor(dictionary=True)

            cursor.execute("""
                SELECT name, email
                FROM students
                WHERE id = %s
            """, (session["student_id"],))

            student = cursor.fetchone()

            if not student:

                if saved_image_path and os.path.exists(saved_image_path):
                    os.remove(saved_image_path)

                flash("Student account not found.")
                return redirect(url_for("login"))

            cursor.execute("""
                INSERT INTO complaints
                (
                    student_id,
                    title,
                    category,
                    description,
                    location,
                    image_path
                )
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                session["student_id"],
                title,
                category,
                description,
                location,
                image_path
            ))

            complaint_id = cursor.lastrowid

            # Save initial complaint status
            cursor.execute("""
                INSERT INTO complaint_status_history
                (complaint_id, status)
                VALUES (%s, %s)
            """, (complaint_id, "Pending"))

            connection.commit()

            # Student confirmation email

            student_subject = "Complaint Submitted Successfully"

            student_body = f"""
Hello {student['name']},

Your complaint has been submitted successfully.

Complaint ID: {complaint_id}
Title: {title}
Category: {category}
Location: {location}
Status: Pending

You can log in to the Smart Campus Complaint System
to track your complaint.

Thank you,
Smart Campus Complaint Management System
"""

            send_notification_email(
                student["email"],
                student_subject,
                student_body
            )

            # Admin notification email

            admin_email = os.getenv("ADMIN_NOTIFICATION_EMAIL")

            admin_subject = "New Campus Complaint Received"

            admin_body = f"""
Hello Admin,

A new complaint has been submitted.

Complaint ID: {complaint_id}
Student Name: {student['name']}
Student Email: {student['email']}
Title: {title}
Category: {category}
Location: {location}

Please log in to the Admin Dashboard to review it.

Smart Campus Complaint Management System
"""

            send_notification_email(
                admin_email,
                admin_subject,
                admin_body
            )

            flash("Complaint submitted successfully!")
            return redirect(url_for("my_complaints"))

        except Exception as error:

            if connection and connection.is_connected():
                connection.rollback()

            if saved_image_path and os.path.exists(saved_image_path):
                os.remove(saved_image_path)

            print("Complaint submission error:", str(error))
            flash("Unable to submit complaint.")

        finally:
            if cursor:
                cursor.close()

            if connection and connection.is_connected():
                connection.close()

    return render_template("submit_complaint.html")

# ---------------- REMOVE STUDENT COMPLAINT ----------------

@app.route("/remove-complaint/<int:complaint_id>", methods=["POST"])
def remove_complaint(complaint_id):

    if (
        session.get("role") != "student"
        or "student_id" not in session
    ):
        return redirect(url_for("login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        student_id = session["student_id"]

        # Verify that this complaint belongs to the logged-in student

        cursor.execute("""
            SELECT
                complaints.id,
                complaints.title,
                complaints.student_id,
                students.name AS student_name,
                students.email AS student_email
            FROM complaints
            JOIN students
                ON complaints.student_id = students.id
            WHERE complaints.id = %s
              AND complaints.student_id = %s
        """, (complaint_id, student_id))

        complaint = cursor.fetchone()

        if not complaint:
            flash("Complaint not found or you are not allowed to remove it.")
            return redirect(url_for("my_complaints"))

        # Save removal details for the admin before deleting the complaint

        cursor.execute("""
            INSERT INTO complaint_removal_notifications
            (
                complaint_id,
                complaint_title,
                student_id,
                student_name,
                student_email
            )
            VALUES (%s, %s, %s, %s, %s)
        """, (
            complaint["id"],
            complaint["title"],
            complaint["student_id"],
            complaint["student_name"],
            complaint["student_email"]
        ))

        # Delete only this student's complaint

        cursor.execute("""
            DELETE FROM complaints
            WHERE id = %s
              AND student_id = %s
        """, (complaint_id, student_id))

        connection.commit()

        flash("Your complaint has been removed successfully.")

    except mysql.connector.Error as error:

        if connection:
            connection.rollback()

        print("Remove complaint error:", error)

        flash("Unable to remove complaint. Please try again.")

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("my_complaints"))

    # ---------------- MY COMPLAINTS ----------------

@app.route("/my-complaints")
def my_complaints():

    if (
        session.get("role") != "student"
        or "student_id" not in session
    ):
        return redirect(url_for("login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Fetch student's complaints
        cursor.execute("""
            SELECT *
            FROM complaints
            WHERE student_id = %s
            ORDER BY created_at DESC
        """, (session["student_id"],))

        complaints = cursor.fetchall()

        # Fetch status history for each complaint
        for complaint in complaints:

            # Add the initial Pending entry for older complaints
            # if it is missing. Use the complaint creation date.
            if complaint["status"] in ("In Progress", "Resolved"):

                cursor.execute("""
                    INSERT INTO complaint_status_history
                        (complaint_id, status, updated_at)
                    SELECT %s, 'Pending', %s
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM complaint_status_history
                        WHERE complaint_id = %s
                          AND status = 'Pending'
                    )
                """, (
                    complaint["id"],
                    complaint["created_at"],
                    complaint["id"]
                ))

            cursor.execute("""
                SELECT status, updated_at
                FROM complaint_status_history
                WHERE complaint_id = %s
                ORDER BY updated_at ASC, id ASC
            """, (complaint["id"],))

            complaint["history"] = cursor.fetchall()

        connection.commit()

        return render_template(
            "my_complaints.html",
            complaints=complaints
        )

    except mysql.connector.Error as error:
        print("My complaints error:", error)
        flash("Unable to load complaints.")
        return redirect(url_for("student_dashboard"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- ADMIN LOGIN ----------------

@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():

    if request.method == "POST":

        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        admin_email = os.getenv("ADMIN_EMAIL")
        admin_password = os.getenv("ADMIN_PASSWORD")

        if (
            admin_email
            and admin_password
            and email == admin_email
            and password == admin_password
        ):

            session.clear()
            session["role"] = "admin"

            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin email or password.")

    return render_template("admin_login.html")



# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin-dashboard")
def admin_dashboard():

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # 1. Complaint statistics

        cursor.execute("""
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(status = 'Pending'), 0) AS pending,
                COALESCE(SUM(status = 'In Progress'), 0) AS in_progress,
                COALESCE(SUM(status = 'Resolved'), 0) AS resolved
            FROM complaints
        """)

        stats = cursor.fetchone() or {}

        total_complaints = stats.get("total") or 0
        pending_complaints = stats.get("pending") or 0
        progress_complaints = stats.get("in_progress") or 0
        resolved_complaints = stats.get("resolved") or 0

        # 2. Status chart data

        status_labels = [
            "Pending",
            "In Progress",
            "Resolved"
        ]

        status_values = [
            pending_complaints,
            progress_complaints,
            resolved_complaints
        ]

        # 3. Fetch all complaints

        cursor.execute("""
            SELECT
                complaints.*,
                students.name AS student_name,
                students.email AS email
            FROM complaints
            JOIN students
                ON complaints.student_id = students.id
            ORDER BY complaints.created_at DESC
        """)

        complaints = cursor.fetchall()

        # 4. Category chart data

        cursor.execute("""
            SELECT
                category,
                COUNT(*) AS total
            FROM complaints
            GROUP BY category
            ORDER BY category
        """)

        category_data = cursor.fetchall()

        category_labels = [
            row["category"] or "Uncategorized"
            for row in category_data
        ]

        category_values = [
            row["total"] or 0
            for row in category_data
        ]

        # 5. Monthly chart data

        cursor.execute("""
            SELECT
                DATE_FORMAT(created_at, '%b %Y') AS month_label,
                DATE_FORMAT(created_at, '%Y-%m') AS month_order,
                COUNT(*) AS total
            FROM complaints
            WHERE created_at IS NOT NULL
            GROUP BY month_order, month_label
            ORDER BY month_order
        """)

        monthly_data = cursor.fetchall()

        monthly_labels = [
            row["month_label"]
            for row in monthly_data
        ]

        monthly_values = [
            row["total"] or 0
            for row in monthly_data
        ]

        # 6. Fetch student complaint removal notifications

        cursor.execute("""
            SELECT
                id,
                complaint_id,
                complaint_title,
                student_id,
                student_name,
                student_email,
                removed_at
            FROM complaint_removal_notifications
            ORDER BY removed_at DESC
        """)

        removal_notifications = cursor.fetchall()

        # 7. Render admin dashboard

        return render_template(
            "admin_dashboard.html",

            complaints=complaints,
            removal_notifications=removal_notifications,

            stats=stats,

            total_complaints=total_complaints,
            pending_complaints=pending_complaints,
            progress_complaints=progress_complaints,
            resolved_complaints=resolved_complaints,

            category_labels=category_labels,
            category_values=category_values,

            status_labels=status_labels,
            status_values=status_values,

            monthly_labels=monthly_labels,
            monthly_values=monthly_values
        )

    except mysql.connector.Error as error:

        print("Admin dashboard error:", error)

        flash("Unable to load admin dashboard.")

        return redirect(url_for("admin_login"))

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- COMPLAINT DETAILS ----------------

@app.route("/complaint-details/<int:complaint_id>")
def complaint_details(complaint_id):

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                complaints.*,
                students.name AS student_name,
                students.email AS student_email,
                students.department,
                students.year
            FROM complaints
            JOIN students
                ON complaints.student_id = students.id
            WHERE complaints.id = %s
        """, (complaint_id,))

        complaint = cursor.fetchone()

        if not complaint:
            flash("Complaint not found.")
            return redirect(url_for("admin_dashboard"))

        return render_template(
            "complaint_details.html",
            complaint=complaint
        )

    except mysql.connector.Error as error:
        print("Complaint details error:", error)
        flash("Unable to load complaint details.")
        return redirect(url_for("admin_dashboard"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- UPDATE COMPLAINT STATUS ----------------

@app.route("/update-status/<int:complaint_id>", methods=["POST"])
def update_status(complaint_id):

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    new_status = request.form.get("status", "").strip()

    allowed_statuses = [
        "Pending",
        "In Progress",
        "Resolved"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid complaint status.")
        return redirect(url_for("admin_dashboard"))

    connection = None
    cursor = None
    status_changed = False
    complaint = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                complaints.title,
                complaints.status AS current_status,
                complaints.created_at,
                students.name,
                students.email
            FROM complaints
            JOIN students
                ON complaints.student_id = students.id
            WHERE complaints.id = %s
        """, (complaint_id,))

        complaint = cursor.fetchone()

        if not complaint:
            flash("Complaint not found.")
            return redirect(url_for("admin_dashboard"))

        # Update only when the status is different
        if complaint["current_status"] != new_status:

            # Ensure old complaints have an initial Pending entry
            if complaint["current_status"] in ("In Progress", "Resolved"):

                cursor.execute("""
                    INSERT INTO complaint_status_history
                        (complaint_id, status, updated_at)
                    SELECT %s, 'Pending', %s
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM complaint_status_history
                        WHERE complaint_id = %s
                          AND status = 'Pending'
                    )
                """, (
                    complaint_id,
                    complaint["created_at"],
                    complaint_id
                ))

            cursor.execute("""
                UPDATE complaints
                SET status = %s
                WHERE id = %s
            """, (new_status, complaint_id))

            # Record the new status and timestamp
            cursor.execute("""
                INSERT INTO complaint_status_history
                (complaint_id, status)
                VALUES (%s, %s)
            """, (complaint_id, new_status))

            status_changed = True

        connection.commit()

        if status_changed:

            subject = "Complaint Status Updated"

            body = f"""
Hello {complaint['name']},

The status of your complaint has been updated.

Complaint ID: {complaint_id}
Complaint Title: {complaint['title']}
New Status: {new_status}

Please log in to the Smart Campus Complaint Management System
to view your complaint.

Thank you,
Smart Campus Complaint Management System
"""

            send_notification_email(
                complaint["email"],
                subject,
                body
            )

            flash("Complaint status updated successfully!")

        else:
            flash("Complaint already has this status.")

    except Exception as error:

        if connection and connection.is_connected():
            connection.rollback()

        print("Status update error:", error)
        flash("Unable to update complaint status.")

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("admin_dashboard"))# ---------------- FILTERED COMPLAINTS HELPER ----------------

def get_filtered_complaints():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT
                c.id,
                s.name AS student_name,
                s.email,
                c.title,
                c.category,
                c.description,
                c.location,
                c.status,
                c.created_at
            FROM complaints c
            JOIN students s
                ON c.student_id = s.id
            WHERE 1 = 1
        """

        params = []

        search = request.args.get("search", "").strip()
        status = request.args.get("status", "").strip()
        category = request.args.get("category", "").strip()
        start_date = request.args.get("start_date", "").strip()
        end_date = request.args.get("end_date", "").strip()

        if search:

            query += """
                AND (
                    c.title LIKE %s
                    OR c.description LIKE %s
                    OR s.name LIKE %s
                    OR s.email LIKE %s
                )
            """

            search_value = f"%{search}%"

            params.extend([
                search_value,
                search_value,
                search_value,
                search_value
            ])

        if status in ["Pending", "In Progress", "Resolved"]:
            query += " AND c.status = %s"
            params.append(status)

        if category:
            query += " AND c.category = %s"
            params.append(category)

        if start_date:
            datetime.strptime(start_date, "%Y-%m-%d")
            query += " AND DATE(c.created_at) >= %s"
            params.append(start_date)

        if end_date:
            datetime.strptime(end_date, "%Y-%m-%d")
            query += " AND DATE(c.created_at) <= %s"
            params.append(end_date)

        query += " ORDER BY c.created_at DESC"

        cursor.execute(query, tuple(params))

        return cursor.fetchall()

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- EXPORT EXCEL REPORT ----------------

@app.route("/export-excel")
def export_excel():

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    try:
        complaints = get_filtered_complaints()

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Complaint Reports"

        headers = [
            "Complaint ID",
            "Student Name",
            "Email",
            "Title",
            "Category",
            "Description",
            "Location",
            "Status",
            "Submitted Date"
        ]

        sheet.append(headers)

        for cell in sheet[1]:

            cell.font = Font(
                bold=True,
                color="FFFFFF"
            )

            cell.fill = PatternFill(
                start_color="3159A5",
                end_color="3159A5",
                fill_type="solid"
            )

            cell.alignment = Alignment(
                horizontal="center",
                vertical="center"
            )

        for complaint in complaints:

            sheet.append([
                complaint["id"],
                complaint["student_name"],
                complaint["email"],
                complaint["title"],
                complaint["category"],
                complaint["description"],
                complaint["location"],
                complaint["status"],
                str(complaint["created_at"])
            ])

        widths = [
            15, 22, 30, 28, 20, 55, 25, 18, 25
        ]

        for index, width in enumerate(widths, start=1):

            sheet.column_dimensions[
                sheet.cell(row=1, column=index).column_letter
            ].width = width

        for row in sheet.iter_rows(min_row=2):

            for cell in row:

                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=True
                )

        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

        output = BytesIO()

        workbook.save(output)
        output.seek(0)

        return send_file(
            output,
            as_attachment=True,
            download_name="Smart_Campus_Complaints.xlsx",
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )
        )

    except Exception as error:

        print("Excel export error:", str(error))
        flash("Unable to generate Excel report.")

        return redirect(url_for("admin_dashboard"))


# ---------------- EXPORT PDF REPORT ----------------

@app.route("/export-pdf")
def export_pdf():

    if session.get("role") != "admin":
        return redirect(url_for("admin_login"))

    try:
        complaints = get_filtered_complaints()

        output = BytesIO()

        document = SimpleDocTemplate(
            output,
            pagesize=landscape(A4),
            rightMargin=20,
            leftMargin=20,
            topMargin=25,
            bottomMargin=25
        )

        styles = getSampleStyleSheet()

        title_style = styles["Title"]

        cell_style = ParagraphStyle(
            "CellStyle",
            parent=styles["Normal"],
            fontSize=6.5,
            leading=8,
            alignment=TA_LEFT
        )

        story = [
            Paragraph(
                "Smart Campus Complaint Report",
                title_style
            ),
            Spacer(1, 15)
        ]

        headers = [
            "ID",
            "Student",
            "Email",
            "Title",
            "Category",
            "Description",
            "Location",
            "Status",
            "Submitted Date"
        ]

        data = [[
            Paragraph(
                f"<b>{escape(header)}</b>",
                cell_style
            )
            for header in headers
        ]]

        for complaint in complaints:

            row = [
                complaint["id"],
                complaint["student_name"],
                complaint["email"],
                complaint["title"],
                complaint["category"],
                complaint["description"],
                complaint["location"],
                complaint["status"],
                str(complaint["created_at"])
            ]

            data.append([
                Paragraph(
                    escape(str(value or "")),
                    cell_style
                )
                for value in row
            ])

        table = Table(
            data,
            colWidths=[
                25, 65, 85, 85, 60,
                175, 70, 60, 90
            ],
            repeatRows=1
        )

        table.setStyle(TableStyle([
            (
                "BACKGROUND",
                (0, 0),
                (-1, 0),
                colors.HexColor("#3159A5")
            ),
            (
                "TEXTCOLOR",
                (0, 0),
                (-1, 0),
                colors.white
            ),
            (
                "GRID",
                (0, 0),
                (-1, -1),
                0.5,
                colors.grey
            ),
            (
                "VALIGN",
                (0, 0),
                (-1, -1),
                "TOP"
            ),
            (
                "LEFTPADDING",
                (0, 0),
                (-1, -1),
                4
            ),
            (
                "RIGHTPADDING",
                (0, 0),
                (-1, -1),
                4
            ),
            (
                "TOPPADDING",
                (0, 0),
                (-1, -1),
                5
            ),
            (
                "BOTTOMPADDING",
                (0, 0),
                (-1, -1),
                5
            ),
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [
                    colors.white,
                    colors.HexColor("#F1F4F9")
                ]
            )
        ]))

        story.append(table)

        document.build(story)

        output.seek(0)

        return send_file(
            output,
            as_attachment=True,
            download_name="Smart_Campus_Complaints.pdf",
            mimetype="application/pdf"
        )

    except Exception as error:

        print("PDF export error:", str(error))
        flash("Unable to generate PDF report.")

        return redirect(url_for("admin_dashboard"))


# ---------------- STUDENT LOGOUT ----------------

@app.route("/logout")
def logout():

    session.clear()

    flash("You have been logged out successfully.")

    return redirect(url_for("home"))


# ---------------- ADMIN LOGOUT ----------------

@app.route("/admin-logout")
def admin_logout():

    session.clear()

    flash("Admin logged out successfully.")

    return redirect(url_for("home"))


# ---------------- SETTINGS ----------------

@app.route("/settings")
def settings():

    if "role" not in session:
        return redirect(url_for("login"))

    return render_template("settings.html")


# ---------------- ABOUT US ----------------

@app.route("/about-us")
def about_us():

    return render_template("about_us.html")


# ---------------- FEEDBACK ----------------

@app.route("/feedback", methods=["GET", "POST"])
def feedback():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()

        if not name or not email or not message:
            flash("Please fill in all feedback fields.")
            return redirect(url_for("feedback"))

        admin_email = os.getenv("ADMIN_NOTIFICATION_EMAIL")

        feedback_body = f"""
New Feedback Received

Name: {name}
Email: {email}

Feedback:
{message}
"""

        send_notification_email(
            admin_email,
            "Smart Campus - New Feedback",
            feedback_body
        )

        flash("Thank you! Your feedback has been submitted.")

        return redirect(url_for("feedback"))

    return render_template("feedback.html")


# ---------------- AI COMPLAINT ASSISTANT ----------------

@app.route("/ai-assistant", methods=["POST"])
def ai_assistant():

    if session.get("role") != "student":

        return jsonify({
            "success": False,
            "message": "Please login to use the AI assistant."
        }), 401

    data = request.get_json(silent=True) or {}

    prompt = data.get("prompt", "").strip()

    if not prompt:

        return jsonify({
            "success": False,
            "message": "Please enter your question."
        }), 400

    if len(prompt) > 3000:

        return jsonify({
            "success": False,
            "message": (
                "Your message is too long. Please shorten it."
            )
        }), 400

    try:
        response = generate_ai_response(prompt)

        if not response:

            return jsonify({
                "success": False,
                "message": (
                    "The AI assistant could not generate a response."
                )
            }), 503

        return jsonify({
            "success": True,
            "response": response
        })

    except Exception as error:

        print("AI assistant error:", str(error))

        return jsonify({
            "success": False,
            "message": (
                "AI assistant is temporarily unavailable. "
                "Please try again."
            )
        }), 500


# ---------------- FILE SIZE ERROR HANDLER ----------------

@app.errorhandler(413)
def file_too_large(error):

    flash(
        "Image is too large. Maximum allowed size is 5 MB."
    )

    return redirect(url_for("submit_complaint"))


# ---------------- APPLICATION START ----------------

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )