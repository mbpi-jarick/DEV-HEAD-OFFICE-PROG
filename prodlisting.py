import sys
import psycopg
import psycopg.rows
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QFormLayout, QMessageBox, QTextEdit
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QColor

# ==============================================================================
# DATABASE LOGIC
# ==============================================================================

DB_CONFIG = {
    'host': '192.168.1.13',
    'dbname': 'devtimog',
    'user': 'postgres',
    'password': 'mbpi',
    'port': 5432
}


def show_db_error(e, parent=None):
    QMessageBox.critical(parent, "Database Error", f"A database error occurred:\n\n{e}")


def get_connection():
    try:
        return psycopg.connect(**DB_CONFIG)
    except psycopg.OperationalError as e:
        show_db_error(e)
        return None


def initialize_database():
    conn = get_connection()
    if not conn:
        sys.exit("Database connection failed. Application cannot start.")

    create_statement = """
        CREATE TABLE IF NOT EXISTS tbl_prodlisting (
            id SERIAL PRIMARY KEY,
            t_prodid VARCHAR(100) UNIQUE,
            t_prodcode VARCHAR(100) UNIQUE NOT NULL,
            t_prodcolor VARCHAR(255),
            t_resin VARCHAR(100),
            t_cmaid VARCHAR(100),
            t_matchedby VARCHAR(100),
            t_remarks TEXT
        );
    """
    try:
        with conn.cursor() as cur:
            cur.execute(create_statement)
            conn.commit()
            print("Product Listing database table checked/created successfully.")
    except psycopg.Error as e:
        show_db_error(e)
    finally:
        if conn: conn.close()


def add_product_listing(data):
    """
    Adds a new product to the database.
    Generates the product ID and checks for duplicates.
    """
    conn = get_connection()
    if not conn: return False, "Database connection failed."

    try:
        with conn.cursor() as cur:
            # Check for duplicate product code first
            cur.execute("SELECT COUNT(*) FROM tbl_prodlisting WHERE t_prodcode = %s;", [data['t_prodcode']])
            if cur.fetchone()[0] > 0:
                return False, f"Product code '{data['t_prodcode']}' already exists. Please use a different code."

            # Generate the unique Product ID (t_prodid)
            prod_code = data['t_prodcode']
            prod_type = "DC" if "-" in prod_code[2:3] else "MB"
            year_str = str(datetime.now().year)[-2:]  # e.g., '23' for 2023
            prod_prefix = prod_code[:2].upper()

            cur.execute("SELECT COUNT(*) FROM tbl_prodlisting;")
            count = cur.fetchone()[0] + 1
            seq_str = str(count).zfill(3)  # e.g., '001', '010', '100'

            prod_id = f"{prod_type}{year_str}{prod_prefix}{seq_str}"

            data['t_prodid'] = prod_id

            # Insert the new product
            cols = ", ".join(data.keys())
            placeholders = ", ".join(["%s"] * len(data))
            cur.execute(f"INSERT INTO tbl_prodlisting ({cols}) VALUES ({placeholders});", list(data.values()))

            conn.commit()
            return True, f"Product '{data['t_prodcode']}' added successfully with ID {prod_id}."

    except psycopg.Error as e:
        conn.rollback()
        show_db_error(e)
        return False, "A database error occurred during save."
    finally:
        if conn: conn.close()


# ==============================================================================
# UI LOGIC (PyQt6 Classes)
# ==============================================================================

class ProductListingWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PRODUCT CODE ENTRY")
        self.setGeometry(300, 300, 630, 358)
        self.setFixedSize(630, 358)  # Prevent resizing to match VFP form

        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(20, 20, 20, 20)

        # Form Layout for entries
        form_layout = QFormLayout()
        form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form_layout.setSpacing(10)

        self.txt_prodcode = QLineEdit()
        self.txt_prodcolor = QLineEdit()
        self.txt_resin = QLineEdit()
        self.txt_cmno = QLineEdit()
        self.txt_matchedby = QLineEdit()
        self.txt_remarks = QTextEdit()

        # Style important fields
        self.txt_prodcode.setStyleSheet("background-color: #FFFF55; color: #0080C0; font-weight: bold;")
        self.txt_prodcolor.setStyleSheet("background-color: #FFFF55; color: #0080C0; font-weight: bold;")
        self.txt_cmno.setStyleSheet("background-color: #FFFF55; color: #0080C0; font-weight: bold;")
        self.txt_matchedby.setStyleSheet("background-color: #FFFF55; color: #0080C0; font-weight: bold;")

        form_layout.addRow("Product Code:", self.txt_prodcode)
        form_layout.addRow("Product Color:", self.txt_prodcolor)
        form_layout.addRow("Resin Used:", self.txt_resin)
        form_layout.addRow("CM No.:", self.txt_cmno)
        form_layout.addRow("Matched By:", self.txt_matchedby)
        form_layout.addRow("Remarks:", self.txt_remarks)

        main_layout.addLayout(form_layout)

        # Button Layout
        button_layout = QHBoxLayout()
        self.ok_button = QPushButton("OK")
        self.clear_button = QPushButton("CLEAR")
        self.close_button = QPushButton("CLOSE")

        self.ok_button.clicked.connect(self.save_product)
        self.clear_button.clicked.connect(self.clear_fields)
        self.close_button.clicked.connect(self.close)

        button_layout.addStretch()  # Push buttons to the right
        button_layout.addWidget(self.ok_button)
        button_layout.addWidget(self.clear_button)
        button_layout.addWidget(self.close_button)

        main_layout.addLayout(button_layout)

        # Set initial focus
        self.txt_prodcode.setFocus()

    def clear_fields(self):
        """Clears all input fields and resets focus."""
        self.txt_prodcode.clear()
        self.txt_prodcolor.clear()
        self.txt_resin.clear()
        self.txt_cmno.clear()
        self.txt_matchedby.clear()
        self.txt_remarks.clear()
        self.txt_prodcode.setFocus()

    def save_product(self):
        """Validates input and calls the database function to save."""
        prod_code = self.txt_prodcode.text().strip().upper()
        if not prod_code:
            QMessageBox.warning(self, "Input Error", "Product Code cannot be empty.")
            self.txt_prodcode.setFocus()
            return

        data = {
            't_prodcode': prod_code,
            't_prodcolor': self.txt_prodcolor.text().strip().upper(),
            't_resin': self.txt_resin.text().strip().upper(),
            't_cmaid': self.txt_cmno.text().strip().upper(),
            't_matchedby': self.txt_matchedby.text().strip().upper(),
            't_remarks': self.txt_remarks.toPlainText().strip()
        }

        success, message = add_product_listing(data)

        if success:
            QMessageBox.information(self, "Success", message)
            self.clear_fields()
        else:
            QMessageBox.critical(self, "Save Error", message)
            self.txt_prodcode.setFocus()


# ==============================================================================
# MAIN EXECUTION
# ==============================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    initialize_database()
    window = ProductListingWindow()
    window.show()
    sys.exit(app.exec())