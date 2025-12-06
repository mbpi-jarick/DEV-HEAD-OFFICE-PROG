import sys
import psycopg
import psycopg.rows
from datetime import datetime
from decimal import Decimal

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QGroupBox, QFormLayout, QMessageBox, QTabWidget, QDateEdit, QHeaderView, QInputDialog
)
from PyQt6.QtCore import Qt, pyqtSlot, QDate
from PyQt6.QtGui import QFont, QColor

# Attempt to import openpyxl for Excel export
try:
    import openpyxl
    from openpyxl.styles import Font as OpenpyxlFont

    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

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


def show_db_error(e):
    """Displays a standardized database error message box."""
    QMessageBox.critical(None, "Database Error", f"A database error occurred:\n\n{e}")


def get_connection():
    """Establishes a connection to the PostgreSQL database."""
    try:
        return psycopg.connect(**DB_CONFIG)
    except psycopg.OperationalError as e:
        show_db_error(e)
        return None


def initialize_database():
    """Creates all required tables for the delivery application if they don't exist."""
    conn = get_connection()
    if not conn:
        sys.exit("Database connection failed. Application cannot start.")

    # Using VFP column names for consistency
    create_statements = [
        """
        CREATE TABLE IF NOT EXISTS tbl_delivery01 (
            t_drnum INTEGER PRIMARY KEY,
            t_drdate DATE,
            t_customer VARCHAR(255),
            t_delto VARCHAR(255),
            t_cponum VARCHAR(100),
            t_salesp VARCHAR(255),
            t_invnum VARCHAR(100),
            t_invdate DATE,
            t_billingdate DATE,
            t_encby VARCHAR(100),
            t_encdate TIMESTAMP,
            t_cancelled BOOLEAN DEFAULT FALSE,
            t_deleted BOOLEAN DEFAULT FALSE
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_delivery02 (
            id SERIAL PRIMARY KEY,
            t_drnum INTEGER REFERENCES tbl_delivery01(t_drnum) ON DELETE CASCADE,
            t_seq INTEGER,
            t_prodcode VARCHAR(100),
            t_prodcolor VARCHAR(100),
            t_qty NUMERIC(12, 2),
            t_price NUMERIC(12, 2),
            t_extension NUMERIC(14, 2),
            t_deleted BOOLEAN DEFAULT FALSE
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_srp (
            id SERIAL PRIMARY KEY,
            t_customer VARCHAR(255),
            t_prodcode VARCHAR(100),
            t_prodcolor VARCHAR(100),
            t_srp NUMERIC(12, 2),
            UNIQUE(t_customer, t_prodcode)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_srp_archive (
            id SERIAL PRIMARY KEY,
            t_datetime TIMESTAMP,
            t_customer VARCHAR(255),
            t_prodcode VARCHAR(100),
            t_srp NUMERIC(12, 2)
        );
        """
    ]
    try:
        with conn.cursor() as cur:
            for statement in create_statements:
                cur.execute(statement)
            conn.commit()
            print("Delivery module database tables initialized successfully.")
    except psycopg.Error as e:
        show_db_error(e)
    finally:
        if conn: conn.close()


def get_next_dr_number():
    """Retrieves the next available delivery receipt number."""
    conn = get_connection()
    if not conn: return 1
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(t_drnum) FROM tbl_delivery01;")
            max_id = cur.fetchone()[0]
            return (max_id or 0) + 1
    finally:
        if conn: conn.close()


def get_delivery_records(search_key=None):
    """Fetches delivery records for the main grid, joining header and details."""
    conn = get_connection()
    if not conn: return []
    sql = """
        SELECT a.t_drnum, a.t_drdate, a.t_customer, a.t_cponum, 
               b.t_prodcode, b.t_qty, b.t_price, b.t_extension, a.t_cancelled, a.t_salesp
        FROM tbl_delivery01 a
        JOIN tbl_delivery02 b ON a.t_drnum = b.t_drnum
        WHERE b.t_deleted = FALSE
    """
    params = []
    if search_key:
        sql += """
            AND (
                CAST(a.t_drnum AS TEXT) ILIKE %s OR 
                a.t_customer ILIKE %s OR
                b.t_prodcode ILIKE %s
            )
        """
        pattern = f"%{search_key}%"
        params = [pattern, pattern, pattern]

    sql += " ORDER BY a.t_drnum DESC, b.t_seq ASC;"
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    except psycopg.Error as e:
        show_db_error(e)
        return []
    finally:
        if conn: conn.close()


def get_full_delivery_details(dr_num):
    """Fetches header and all items for a specific DR."""
    header_sql = "SELECT * FROM tbl_delivery01 WHERE t_drnum = %s;"
    items_sql = "SELECT t_seq, t_prodcode, t_prodcolor, t_qty, t_price, t_extension FROM tbl_delivery02 WHERE t_drnum = %s AND t_deleted = FALSE ORDER BY t_seq;"

    conn = get_connection()
    if not conn: return None, []
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(header_sql, [dr_num])
            header = cur.fetchone()
            cur.execute(items_sql, [dr_num])
            items = cur.fetchall()
            return header, items
    except psycopg.Error as e:
        show_db_error(e)
        return None, []
    finally:
        if conn: conn.close()


def get_srp(customer, prodcode):
    """Gets Suggested Retail Price for a customer/product pair."""
    conn = get_connection()
    if not conn: return None
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("SELECT t_srp, t_prodcolor FROM tbl_srp WHERE t_customer = %s AND t_prodcode = %s",
                        [customer, prodcode])
            return cur.fetchone()
    finally:
        if conn: conn.close()


def save_delivery_transaction(header_data, items_data, is_update=False):
    """Saves a complete delivery (header and items) in a single transaction."""
    conn = get_connection()
    if not conn: return False

    try:
        with conn.cursor() as cur:
            # Step 1: Save or Update Header
            if is_update:
                cols = ", ".join([f"{k} = %s" for k in header_data if k != 't_drnum'])
                vals = [header_data[k] for k in header_data if k != 't_drnum'] + [header_data['t_drnum']]
                cur.execute(f"UPDATE tbl_delivery01 SET {cols} WHERE t_drnum = %s;", vals)
            else:
                cols = ", ".join(header_data.keys())
                placeholders = ", ".join(["%s"] * len(header_data))
                cur.execute(f"INSERT INTO tbl_delivery01 ({cols}) VALUES ({placeholders});", list(header_data.values()))

            # Step 2: Clear old items for this DR (for updates)
            if is_update:
                cur.execute("DELETE FROM tbl_delivery02 WHERE t_drnum = %s;", [header_data['t_drnum']])

            # Step 3: Insert all new items
            if items_data:
                item_cols = "t_drnum, t_seq, t_prodcode, t_prodcolor, t_qty, t_price, t_extension"
                # Add t_drnum to each item record before inserting
                items_with_dr = [(header_data['t_drnum'],) + tuple(item) for item in items_data]
                insert_query = f"INSERT INTO tbl_delivery02 ({item_cols}) VALUES (%s, %s, %s, %s, %s, %s, %s);"
                cur.executemany(insert_query, items_with_dr)

            conn.commit()
            return True

    except psycopg.Error as e:
        conn.rollback()
        show_db_error(e)
        return False
    finally:
        if conn: conn.close()


def void_delivery(dr_num):
    """Marks a delivery receipt as cancelled."""
    conn = get_connection()
    if not conn: return False
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE tbl_delivery01 SET t_cancelled = TRUE WHERE t_drnum = %s;", [dr_num])
            conn.commit()
            return cur.rowcount > 0
    except psycopg.Error as e:
        show_db_error(e)
        return False
    finally:
        if conn: conn.close()


def get_data_for_export(start_date, end_date, by_billing_date=False):
    """Fetches data for Excel export based on a date range."""
    conn = get_connection()
    if not conn: return []

    date_field = "a.t_billingdate" if by_billing_date else "a.t_drdate"

    sql = f"""
        SELECT a.t_drnum, a.t_drdate, a.t_customer, b.t_qty, b.t_prodcode, b.t_price, 
               b.t_extension, a.t_cancelled, b.t_deleted, b.t_seq, a.t_salesp
        FROM tbl_delivery01 a
        JOIN tbl_delivery02 b ON a.t_drnum = b.t_drnum
        WHERE {date_field} BETWEEN %s AND %s AND b.t_deleted = FALSE
        ORDER BY a.t_drnum;
    """
    try:
        with conn.cursor() as cur:
            cur.execute(sql, [start_date, end_date])
            return cur.fetchall()
    except psycopg.Error as e:
        show_db_error(e)
        return []
    finally:
        if conn: conn.close()


# ==============================================================================
# UI LOGIC (PyQt6 Classes)
# ==============================================================================

class DeliveryWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PRODUCT DELIVERY MANUAL")
        self.setGeometry(100, 100, 1080, 580)

        # This will hold the DR number being edited on Page 2
        self.current_dr_for_edit = None

        # Main content is a Tab Widget
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        # Create the two pages
        self.records_page = QWidget()
        self.entry_page = QWidget()

        self.tabs.addTab(self.records_page, "PRODUCT DELIVERY RECORDS")
        self.tabs.addTab(self.entry_page, "PRODUCT DELIVERY ENTRY")

        # Layout for each page
        self._create_records_tab()
        self._create_entry_tab()

        self.statusBar().showMessage("Ready")
        self.refresh_records()

        self.tabs.currentChanged.connect(self.on_tab_change)

    # --- TAB 1: RECORDS ---
    def _create_records_tab(self):
        layout = QVBoxLayout(self.records_page)

        # Top Bar (Search)
        top_layout = QHBoxLayout()
        top_layout.addStretch()
        top_layout.addWidget(QLabel("Search:"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("DR #, Customer, or Product Code")
        self.search_input.returnPressed.connect(self.filter_records)
        search_btn = QPushButton("SEARCH")
        search_btn.clicked.connect(self.filter_records)
        top_layout.addWidget(self.search_input)
        top_layout.addWidget(search_btn)
        layout.addLayout(top_layout)

        # Display label
        self.lbl_display = QLabel("No record selected")
        self.lbl_display.setFont(QFont("Tahoma", 16, QFont.Weight.Bold))
        self.lbl_display.setStyleSheet("color: #0080C0;")
        layout.addWidget(self.lbl_display)

        # Main Grid
        self.records_grid = QTableWidget()
        self.records_grid.setColumnCount(9)
        self.records_grid.setHorizontalHeaderLabels([
            "DR #", "DR Date", "Customer", "CPO #", "Product Code",
            "Quantity", "Unit Price", "Extension", "Sales Person"
        ])
        self.records_grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.records_grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.records_grid.itemSelectionChanged.connect(self.update_display_label)
        layout.addWidget(self.records_grid)

        # Bottom section
        bottom_grid = QGridLayout()

        # Export Box
        export_box = QGroupBox("Export to Excel")
        export_layout = QFormLayout(export_box)
        self.date_from = QDateEdit(QDate.currentDate())
        self.date_to = QDateEdit(QDate.currentDate())
        self.admin_password = QLineEdit()
        self.admin_password.setEchoMode(QLineEdit.EchoMode.Password)
        export_btn = QPushButton("Export by DR Date")
        export_billing_btn = QPushButton("Export by Billing Date")
        export_btn.clicked.connect(lambda: self.export_to_excel(by_billing_date=False))
        export_billing_btn.clicked.connect(lambda: self.export_to_excel(by_billing_date=True))

        export_layout.addRow("Date From:", self.date_from)
        export_layout.addRow("Date To:", self.date_to)
        export_layout.addRow("Admin Password:", self.admin_password)
        export_layout.addRow(export_btn, export_billing_btn)
        bottom_grid.addWidget(export_box, 0, 0)

        # Action Buttons
        button_layout = QVBoxLayout()
        button_layout.addStretch()
        refresh_btn = QPushButton("REFRESH")
        update_btn = QPushButton("UPDATE")
        close_btn = QPushButton("CLOSE")

        refresh_btn.clicked.connect(self.refresh_records)
        update_btn.clicked.connect(self.load_delivery_for_update)
        close_btn.clicked.connect(self.close)

        button_layout.addWidget(refresh_btn)
        button_layout.addWidget(update_btn)
        button_layout.addWidget(close_btn)
        bottom_grid.addLayout(button_layout, 0, 1)

        layout.addLayout(bottom_grid)

    # --- TAB 2: ENTRY ---
    def _create_entry_tab(self):
        main_layout = QVBoxLayout(self.entry_page)
        top_grid = QGridLayout()

        # Header Info (Left)
        header_box = QGroupBox("Delivery Header")
        header_layout = QFormLayout(header_box)
        self.txt_customer = QLineEdit()  # Changed to line edit for simplicity, can be combo
        self.txt_delto = QLineEdit()
        self.txt_cponum = QLineEdit()
        self.txt_drnum = QLineEdit()
        self.txt_drnum.setFont(QFont("Tahoma", 14, QFont.Weight.Bold))
        self.txt_drdate = QDateEdit(QDate.currentDate())
        header_layout.addRow("Customer:", self.txt_customer)
        header_layout.addRow("Deliver To:", self.txt_delto)
        header_layout.addRow("CPO No.:", self.txt_cponum)
        header_layout.addRow("DR No.:", self.txt_drnum)
        header_layout.addRow("DR Date:", self.txt_drdate)
        top_grid.addWidget(header_box, 0, 0)

        # Additional Info (Right)
        add_info_box = QGroupBox("Additional Info")
        add_info_layout = QFormLayout(add_info_box)
        self.txt_salesp = QLineEdit()  # Can be combo
        self.txt_invnum = QLineEdit()
        self.txt_invdate = QDateEdit(QDate.currentDate())
        self.txt_bdate = QDateEdit(QDate.currentDate())
        self.txt_encby = QLineEdit()
        self.txt_encon = QLineEdit(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.txt_encon.setReadOnly(True)
        add_info_layout.addRow("Sales Person:", self.txt_salesp)
        add_info_layout.addRow("Invoice No.:", self.txt_invnum)
        add_info_layout.addRow("Invoice Date:", self.txt_invdate)
        add_info_layout.addRow("Billing Date:", self.txt_bdate)
        add_info_layout.addRow("Encoded By:", self.txt_encby)
        add_info_layout.addRow("Encoded On:", self.txt_encon)
        top_grid.addWidget(add_info_box, 0, 1)

        main_layout.addLayout(top_grid)

        # Item Entry
        item_entry_box = QGroupBox("Item Entry")
        item_entry_layout = QHBoxLayout(item_entry_box)
        self.txt_prodcode = QLineEdit()
        self.txt_prodcolor = QLineEdit()
        self.txt_qty = QLineEdit("0.00")
        self.txt_price = QLineEdit("0.00")
        add_item_btn = QPushButton("ADD ITEM")
        remove_item_btn = QPushButton("REMOVE ITEM")
        item_entry_layout.addWidget(QLabel("Code:"))
        item_entry_layout.addWidget(self.txt_prodcode)
        item_entry_layout.addWidget(QLabel("Color:"))
        item_entry_layout.addWidget(self.txt_prodcolor)
        item_entry_layout.addWidget(QLabel("Qty:"))
        item_entry_layout.addWidget(self.txt_qty)
        item_entry_layout.addWidget(QLabel("Price:"))
        item_entry_layout.addWidget(self.txt_price)
        item_entry_layout.addWidget(add_item_btn)
        item_entry_layout.addWidget(remove_item_btn)
        main_layout.addWidget(item_entry_box)

        # Items Grid
        self.items_grid = QTableWidget()
        self.items_grid.setColumnCount(6)
        self.items_grid.setHorizontalHeaderLabels([
            "Seq", "Product Code", "Product Color", "Quantity", "Unit Price", "Extension"
        ])
        main_layout.addWidget(self.items_grid)

        # Bottom Buttons
        bottom_button_layout = QHBoxLayout()
        bottom_button_layout.addStretch()
        save_btn = QPushButton("SAVE")
        new_btn = QPushButton("NEW")
        void_btn = QPushButton("VOID")

        bottom_button_layout.addWidget(save_btn)
        bottom_button_layout.addWidget(new_btn)
        bottom_button_layout.addWidget(void_btn)
        main_layout.addLayout(bottom_button_layout)

        # Connect signals
        add_item_btn.clicked.connect(self.add_item_to_grid)
        remove_item_btn.clicked.connect(self.remove_item_from_grid)
        save_btn.clicked.connect(self.save_delivery)
        new_btn.clicked.connect(self.clear_entry_form)
        void_btn.clicked.connect(self.void_current_delivery)
        self.txt_prodcode.returnPressed.connect(self.lookup_srp)

    # --- METHODS AND SLOTS ---

    def on_tab_change(self, index):
        if index == 1:  # Switched to Entry Tab
            if self.current_dr_for_edit is None:
                self.clear_entry_form()

    @pyqtSlot()
    def refresh_records(self):
        self.populate_records_grid()
        self.lbl_display.setText("No record selected")
        self.search_input.clear()

    def populate_records_grid(self, search_key=None):
        self.records_grid.setRowCount(0)
        records = get_delivery_records(search_key)
        self.records_grid.setRowCount(len(records))

        for row, record in enumerate(records):
            dr_num, dr_date, customer, cponum, prodcode, qty, price, extension, cancelled, salesp = record

            # Create items
            dr_num_item = QTableWidgetItem(str(dr_num))
            dr_num_item.setData(Qt.ItemDataRole.UserRole, cancelled)  # Store cancelled status

            items_to_add = [
                dr_num_item,
                QTableWidgetItem(str(dr_date) if dr_date else ""),
                QTableWidgetItem(str(customer)),
                QTableWidgetItem(str(cponum)),
                QTableWidgetItem(str(prodcode)),
                QTableWidgetItem(f"{qty:,.2f}"),
                QTableWidgetItem(f"{price:,.2f}"),
                QTableWidgetItem(f"{extension:,.2f}"),
                QTableWidgetItem(str(salesp))
            ]

            for col, item in enumerate(items_to_add):
                # Highlight cancelled rows in red
                if cancelled:
                    item.setBackground(QColor(255, 200, 200))
                self.records_grid.setItem(row, col, item)

        self.records_grid.resizeColumnsToContents()

    @pyqtSlot()
    def filter_records(self):
        search_key = self.search_input.text().strip()
        self.populate_records_grid(search_key)

    @pyqtSlot()
    def update_display_label(self):
        selected_rows = self.records_grid.selectionModel().selectedRows()
        if not selected_rows:
            self.lbl_display.setText("No record selected")
            return

        row = selected_rows[0].row()
        dr_num = self.records_grid.item(row, 0).text()
        customer = self.records_grid.item(row, 2).text()
        self.lbl_display.setText(f"DR #{dr_num} - {customer.upper()}")

    @pyqtSlot()
    def load_delivery_for_update(self):
        selected_rows = self.records_grid.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select a delivery record to update.")
            return

        row = selected_rows[0].row()
        dr_num = int(self.records_grid.item(row, 0).text())
        is_cancelled = self.records_grid.item(row, 0).data(Qt.ItemDataRole.UserRole)

        if is_cancelled:
            QMessageBox.information(self, "Record Cancelled", "This record has been voided and cannot be edited.")
            return

        header, items = get_full_delivery_details(dr_num)
        if not header:
            QMessageBox.critical(self, "Error", f"Could not load details for DR #{dr_num}.")
            return

        # Load data into entry page
        self.current_dr_for_edit = dr_num
        self.txt_drnum.setText(str(header.get('t_drnum')))
        self.txt_customer.setText(header.get('t_customer'))
        self.txt_delto.setText(header.get('t_delto'))
        self.txt_cponum.setText(header.get('t_cponum'))
        self.txt_drdate.setDate(QDate.fromString(str(header.get('t_drdate')), "yyyy-MM-dd"))
        self.txt_salesp.setText(header.get('t_salesp'))
        self.txt_invnum.setText(header.get('t_invnum'))
        if header.get('t_invdate'): self.txt_invdate.setDate(
            QDate.fromString(str(header.get('t_invdate')), "yyyy-MM-dd"))
        if header.get('t_billingdate'): self.txt_bdate.setDate(
            QDate.fromString(str(header.get('t_billingdate')), "yyyy-MM-dd"))
        self.txt_encby.setText(header.get('t_encby'))

        # Populate items grid
        self.items_grid.setRowCount(0)
        for item_data in items:
            self.add_item_to_grid(item_data, internal_call=True)

        self.tabs.setCurrentWidget(self.entry_page)

    @pyqtSlot()
    def clear_entry_form(self):
        self.current_dr_for_edit = None
        self.txt_drnum.setText(str(get_next_dr_number()))
        self.txt_customer.clear()
        self.txt_delto.clear()
        self.txt_cponum.clear()
        self.txt_drdate.setDate(QDate.currentDate())
        self.txt_salesp.clear()
        self.txt_invnum.clear()
        self.txt_invdate.setDate(QDate.currentDate())
        self.txt_bdate.setDate(QDate.currentDate())
        self.txt_encby.clear()
        self.txt_prodcode.clear()
        self.txt_prodcolor.clear()
        self.txt_qty.setText("0.00")
        self.txt_price.setText("0.00")
        self.items_grid.setRowCount(0)
        self.txt_customer.setFocus()

    @pyqtSlot()
    def add_item_to_grid(self, item_data=None, internal_call=False):
        if not internal_call:
            # Data from form fields
            prod_code = self.txt_prodcode.text().strip()
            prod_color = self.txt_prodcolor.text().strip()
            try:
                qty = Decimal(self.txt_qty.text())
                price = Decimal(self.txt_price.text())
            except:
                QMessageBox.warning(self, "Invalid Input", "Quantity and Price must be valid numbers.")
                return
            if not prod_code or qty <= 0:
                QMessageBox.warning(self, "Invalid Input", "Product Code and a positive Quantity are required.")
                return
            extension = qty * price
            seq = self.items_grid.rowCount() + 1
            data_to_add = (seq, prod_code, prod_color, qty, price, extension)
        else:
            # Data from database load
            data_to_add = (
                item_data['t_seq'], item_data['t_prodcode'], item_data['t_prodcolor'],
                item_data['t_qty'], item_data['t_price'], item_data['t_extension']
            )

        row = self.items_grid.rowCount()
        self.items_grid.insertRow(row)
        for col, value in enumerate(data_to_add):
            item = QTableWidgetItem(f"{value:,.2f}" if isinstance(value, Decimal) else str(value))
            self.items_grid.setItem(row, col, item)

        if not internal_call:
            self.txt_prodcode.clear()
            self.txt_prodcolor.clear()
            self.txt_qty.setText("0.00")
            self.txt_price.setText("0.00")
            self.txt_prodcode.setFocus()

    @pyqtSlot()
    def remove_item_from_grid(self):
        selected_rows = self.items_grid.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select an item in the grid to remove.")
            return
        self.items_grid.removeRow(selected_rows[0].row())

    @pyqtSlot()
    def save_delivery(self):
        # Validation
        if not self.txt_customer.text().strip():
            QMessageBox.warning(self, "Missing Info", "Customer name is required.")
            return
        if not self.txt_encby.text().strip():
            QMessageBox.warning(self, "Missing Info", "Encoded By is required.")
            return
        if self.items_grid.rowCount() == 0:
            QMessageBox.warning(self, "No Items", "Cannot save a delivery with no items.")
            return

        # Collect header data
        header_data = {
            't_drnum': int(self.txt_drnum.text()),
            't_drdate': self.txt_drdate.date().toPyDate(),
            't_customer': self.txt_customer.text().strip(),
            't_delto': self.txt_delto.text().strip(),
            't_cponum': self.txt_cponum.text().strip(),
            't_salesp': self.txt_salesp.text().strip(),
            't_invnum': self.txt_invnum.text().strip(),
            't_invdate': self.txt_invdate.date().toPyDate(),
            't_billingdate': self.txt_bdate.date().toPyDate(),
            't_encby': self.txt_encby.text().strip(),
            't_encdate': datetime.now(),
            't_cancelled': False,
            't_deleted': False
        }

        # Collect item data from grid
        items_data = []
        for row in range(self.items_grid.rowCount()):
            items_data.append((
                int(self.items_grid.item(row, 0).text()),  # Seq
                self.items_grid.item(row, 1).text(),  # Prod Code
                self.items_grid.item(row, 2).text(),  # Prod Color
                Decimal(self.items_grid.item(row, 3).text().replace(",", "")),  # Qty
                Decimal(self.items_grid.item(row, 4).text().replace(",", "")),  # Price
                Decimal(self.items_grid.item(row, 5).text().replace(",", ""))  # Extension
            ))

        if save_delivery_transaction(header_data, items_data, is_update=(self.current_dr_for_edit is not None)):
            QMessageBox.information(self, "Success", "Delivery record saved successfully.")
            self.clear_entry_form()
            self.refresh_records()
            self.tabs.setCurrentWidget(self.records_page)
        else:
            QMessageBox.critical(self, "Save Failed", "The delivery record could not be saved.")

    @pyqtSlot()
    def void_current_delivery(self):
        if self.current_dr_for_edit is None:
            QMessageBox.warning(self, "No Record Loaded", "Please load a record to void it.")
            return

        reply = QMessageBox.question(self, "Confirm Void",
                                     f"Are you sure you want to void DR #{self.current_dr_for_edit}?\nThis action cannot be undone.",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            if void_delivery(self.current_dr_for_edit):
                QMessageBox.information(self, "Success", f"DR #{self.current_dr_for_edit} has been voided.")
                self.clear_entry_form()
                self.refresh_records()
                self.tabs.setCurrentWidget(self.records_page)
            else:
                QMessageBox.critical(self, "Void Failed", "The record could not be voided.")

    @pyqtSlot()
    def lookup_srp(self):
        """Looks up SRP and color when product code is entered."""
        customer = self.txt_customer.text().strip()
        prodcode = self.txt_prodcode.text().strip()
        if not customer or not prodcode:
            return

        srp_data = get_srp(customer, prodcode)
        if srp_data:
            self.txt_price.setText(str(srp_data.get('t_srp', '0.00')))
            self.txt_prodcolor.setText(srp_data.get('t_prodcolor', ''))

    def export_to_excel(self, by_billing_date=False):
        if not OPENPYXL_AVAILABLE:
            QMessageBox.critical(self, "Missing Library",
                                 "The 'openpyxl' library is required for Excel export.\nPlease install it using: pip install openpyxl")
            return

        # VFP-style password check
        if self.admin_password.text() != '**ITADMIN**':
            QMessageBox.warning(self, "Access Denied", "Invalid administrator password.")
            self.admin_password.setFocus()
            return

        start_date = self.date_from.date().toPyDate()
        end_date = self.date_to.date().toPyDate()

        data = get_data_for_export(start_date, end_date, by_billing_date)
        if not data:
            QMessageBox.information(self, "No Data", "No records found for the selected date range.")
            return

        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Delivery Records"

            # Headers
            ws.append(['MASTERBATCH PHILS., INC.'])
            ws['A1'].font = OpenpyxlFont(bold=True, size=14)
            date_type = "Billing Date" if by_billing_date else "DR Date"
            ws.append([f'DELIVERY RECORD DATA ({date_type}) FROM {start_date} - {end_date}'])
            ws.append([])  # Blank line

            headers = ['DR Number', 'DR Date', 'Customer', 'Qty', 'Prod Code', 'Price per KG',
                       'Total', 'Cancelled', 'Deleted', 'Seq', 'Sales Person']
            ws.append(headers)
            for cell in ws[4]: cell.font = OpenpyxlFont(bold=True)

            # Data
            for row_data in data:
                ws.append(list(row_data))

            # Ask user where to save
            from PyQt6.QtWidgets import QFileDialog
            file_path, _ = QFileDialog.getSaveFileName(self, "Save Excel File", "", "Excel Files (*.xlsx)")
            if file_path:
                wb.save(file_path)
                QMessageBox.information(self, "Export Successful", f"Data successfully exported to:\n{file_path}")

        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"An error occurred during Excel export:\n{e}")


# ==============================================================================
# MAIN EXECUTION
# ==============================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    initialize_database()
    window = DeliveryWindow()
    window.show()
    sys.exit(app.exec())