import sys
import psycopg
import psycopg.rows
from datetime import datetime
from decimal import Decimal

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QGroupBox, QFormLayout, QMessageBox, QTabWidget, QDateEdit, QHeaderView, QCheckBox,
    QComboBox
)
from PyQt6.QtCore import Qt, pyqtSlot, QDate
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


def show_db_error(e):
    QMessageBox.critical(None, "Database Error", f"A database error occurred:\n\n{e}")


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
    # Merged table definitions from both Delivery and Invoice forms
    create_statements = [
        # Delivery Tables
        "CREATE TABLE IF NOT EXISTS tbl_delivery01 (t_drnum INTEGER PRIMARY KEY, t_drdate DATE, t_customer VARCHAR(255), t_delto VARCHAR(255), t_cponum VARCHAR(100), t_salesp VARCHAR(255), t_invnum INTEGER, t_encby VARCHAR(100), t_encdate TIMESTAMP, t_cancelled BOOLEAN DEFAULT FALSE, t_deleted BOOLEAN DEFAULT FALSE);",
        "CREATE TABLE IF NOT EXISTS tbl_delivery02 (id SERIAL PRIMARY KEY, t_drnum INTEGER REFERENCES tbl_delivery01(t_drnum) ON DELETE CASCADE, t_seq INTEGER, t_prodcode VARCHAR(100), t_prodcolor VARCHAR(100), t_qty NUMERIC(12, 2), t_price NUMERIC(12, 2), t_extension NUMERIC(14, 2), t_deleted BOOLEAN DEFAULT FALSE, t_cancel BOOLEAN DEFAULT FALSE);",
        # Invoice Tables
        "CREATE TABLE IF NOT EXISTS tbl_inv01 (t_invnum INTEGER PRIMARY KEY, t_invdate DATE NOT NULL, t_customer VARCHAR(255) NOT NULL, t_add1 TEXT, t_add2 TEXT, t_bstyle VARCHAR(255), t_tin VARCHAR(100), t_terms VARCHAR(100), t_sperson VARCHAR(255), t_taxtype INTEGER, t_vsale NUMERIC(15, 2) DEFAULT 0, t_vexempt NUMERIC(15, 2) DEFAULT 0, t_vzero NUMERIC(15, 2) DEFAULT 0, t_totals NUMERIC(15, 2) DEFAULT 0, t_vat NUMERIC(15, 2) DEFAULT 0, t_totalp NUMERIC(15, 2) DEFAULT 0, t_remarks TEXT, t_encoded TIMESTAMP, t_cancel BOOLEAN DEFAULT FALSE, t_printed BOOLEAN DEFAULT FALSE, t_deleted BOOLEAN DEFAULT FALSE);",
        "CREATE TABLE IF NOT EXISTS tbl_inv02 (id SERIAL PRIMARY KEY, t_invnum INTEGER NOT NULL REFERENCES tbl_inv01(t_invnum) ON DELETE CASCADE, t_seq INTEGER NOT NULL, t_prodcode VARCHAR(100), t_prodcolor VARCHAR(255), t_qty NUMERIC(12, 2), t_price NUMERIC(12, 2), t_ext NUMERIC(14, 2), t_ic VARCHAR(255), t_id VARCHAR(255), t_deleted BOOLEAN DEFAULT FALSE, t_cancel BOOLEAN DEFAULT FALSE, UNIQUE(t_invnum, t_seq));",
        # Supporting Tables
        "CREATE TABLE IF NOT EXISTS tbl_srp (id SERIAL PRIMARY KEY, t_customer VARCHAR(255), t_prodcode VARCHAR(100), t_prodcolor VARCHAR(100), t_srp NUMERIC(12, 2), UNIQUE(t_customer, t_prodcode));",
        "CREATE TABLE IF NOT EXISTS tbl_srp_archive (id SERIAL PRIMARY KEY, t_datetime TIMESTAMP, t_customer VARCHAR(255), t_prodcode VARCHAR(100), t_srp NUMERIC(12, 2));",
        "CREATE TABLE IF NOT EXISTS tbl_tax (id SERIAL PRIMARY KEY, t_tax NUMERIC(5, 2) NOT NULL);",
        "INSERT INTO tbl_tax (t_tax) SELECT 12.00 WHERE NOT EXISTS (SELECT 1 FROM tbl_tax);"
    ]
    try:
        with conn.cursor() as cur:
            for statement in create_statements:
                cur.execute(statement)
            conn.commit()
            print("Auto-Invoice Delivery module database tables initialized successfully.")
    except psycopg.Error as e:
        show_db_error(e)
    finally:
        if conn: conn.close()


def get_tax_rate():
    conn = get_connection()
    if not conn: return Decimal('0.12')
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT t_tax FROM tbl_tax LIMIT 1;")
            rate = cur.fetchone()
            return Decimal(rate[0]) / Decimal(100) if rate else Decimal('0.12')
    finally:
        if conn: conn.close()


def get_next_number(table, column):
    conn = get_connection()
    if not conn: return 1
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT MAX({column}) FROM {table};")
            max_id = cur.fetchone()[0]
            return (max_id or 0) + 1
    finally:
        if conn: conn.close()


def get_delivery_invoice_records(search_key=None):
    conn = get_connection()
    if not conn: return []
    sql = """
        SELECT a.t_drnum, a.t_drdate, a.t_customer, a.t_cponum, b.t_prodcode, 
               b.t_qty, b.t_price, b.t_extension, a.t_cancelled, a.t_invnum
        FROM tbl_delivery01 a
        JOIN tbl_delivery02 b ON a.t_drnum = b.t_drnum
        WHERE b.t_deleted = FALSE
    """
    params = []
    if search_key:
        sql += " AND (CAST(a.t_drnum AS TEXT) ILIKE %s OR a.t_customer ILIKE %s OR b.t_prodcode ILIKE %s)"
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


def save_delivery_and_invoice(dr_header, dr_items, inv_header, inv_items):
    """Saves both DR and INV in a single transaction."""
    conn = get_connection()
    if not conn: return False

    try:
        with conn.cursor() as cur:
            # 1. Save DR Header
            dr_cols = ", ".join(dr_header.keys())
            dr_placeholders = ", ".join(["%s"] * len(dr_header))
            cur.execute(f"INSERT INTO tbl_delivery01 ({dr_cols}) VALUES ({dr_placeholders});", list(dr_header.values()))

            # 2. Save DR Items
            dr_item_cols = "t_drnum, t_seq, t_prodcode, t_prodcolor, t_qty, t_price, t_extension, t_deleted, t_cancel"
            items_with_dr = [(dr_header['t_drnum'],) + tuple(item) for item in dr_items]
            dr_item_query = f"INSERT INTO tbl_delivery02 ({dr_item_cols}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);"
            cur.executemany(dr_item_query, items_with_dr)

            # 3. Save Invoice Header
            inv_cols = ", ".join(inv_header.keys())
            inv_placeholders = ", ".join(["%s"] * len(inv_header))
            cur.execute(f"INSERT INTO tbl_inv01 ({inv_cols}) VALUES ({inv_placeholders});", list(inv_header.values()))

            # 4. Save Invoice Items
            inv_item_cols = "t_invnum, t_seq, t_prodcode, t_prodcolor, t_qty, t_price, t_ext, t_ic, t_id, t_deleted, t_cancel"
            items_with_inv = [(inv_header['t_invnum'],) + tuple(item) for item in inv_items]
            inv_item_query = f"INSERT INTO tbl_inv02 ({inv_item_cols}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);"
            cur.executemany(inv_item_query, items_with_inv)

            conn.commit()
            return True
    except psycopg.IntegrityError as e:
        # Handle duplicate key errors (DR or INV number already exists)
        conn.rollback()
        QMessageBox.critical(None, "Duplicate Entry",
                             f"The DR or Invoice number already exists in the database. Please start a new transaction.\n\n{e}")
        return False
    except psycopg.Error as e:
        conn.rollback()
        show_db_error(e)
        return False
    finally:
        if conn: conn.close()


# Mock functions for dependencies
def get_customer_details_for_invoice(customer_name):
    conn = get_connection()
    if not conn: return None
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("SELECT * FROM tbl_customer01 WHERE t_customer = %s LIMIT 1;", [customer_name])
            return cur.fetchone()
    finally:
        if conn: conn.close()


def get_srp_for_invoice(customer, prodcode):
    conn = get_connection()
    if not conn: return None
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("SELECT t_srp, t_prodcolor FROM tbl_srp WHERE t_customer = %s AND t_prodcode = %s LIMIT 1;",
                        [customer, prodcode])
            return cur.fetchone()
    finally:
        if conn: conn.close()


def get_all_customer_names():
    conn = get_connection()
    if not conn: return []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT t_customer FROM tbl_customer01 ORDER BY t_customer;")
            return [row[0] for row in cur.fetchall()]
    finally:
        if conn: conn.close()


def get_prod_codes_for_customer(customer):
    conn = get_connection()
    if not conn: return []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT t_prodcode FROM tbl_srp WHERE t_customer = %s ORDER BY t_prodcode;",
                        [customer])
            return [row[0] for row in cur.fetchall()]
    finally:
        if conn: conn.close()


# ==============================================================================
# UI LOGIC (PyQt6 Classes)
# ==============================================================================

class DeliveryInvoiceWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PRODUCT DELIVERY WITH AUTO INVOICE")
        self.setGeometry(100, 100, 1080, 612)

        self.vat_rate = get_tax_rate()

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.records_page = QWidget()
        self.entry_page = QWidget()

        self.tabs.addTab(self.records_page, "PRODUCT DELIVERY RECORDS")
        self.tabs.addTab(self.entry_page, "PRODUCT DELIVERY ENTRY")

        self._create_records_tab()
        self._create_entry_tab()

        self.statusBar().showMessage("Ready")
        self.new_transaction()
        self.refresh_records()

    def _create_records_tab(self):
        layout = QVBoxLayout(self.records_page)

        # Search & Display
        top_layout = QGridLayout()
        self.lbl_display = QLabel("No record selected")
        self.lbl_display.setFont(QFont("Tahoma", 16, QFont.Weight.Bold))
        self.lbl_display.setStyleSheet("color: #0080C0;")
        self.lbl_display_inv = QLineEdit()
        self.lbl_display_inv.setReadOnly(True)
        self.lbl_display_inv.setFont(QFont("Tahoma", 14, QFont.Weight.Bold))
        self.records_search_input = QLineEdit()
        search_btn = QPushButton("SEARCH")

        top_layout.addWidget(QLabel("Record Of:"), 0, 0)
        top_layout.addWidget(self.lbl_display, 0, 1, 1, 3)
        top_layout.addWidget(QLabel("Invoice No.:"), 1, 0)
        top_layout.addWidget(self.lbl_display_inv, 1, 1)
        top_layout.addWidget(QLabel("Search:"), 1, 2)
        top_layout.addWidget(self.records_search_input, 1, 3)
        top_layout.addWidget(search_btn, 1, 4)
        layout.addLayout(top_layout)

        # Main Grid
        self.records_grid = QTableWidget()
        headers = ["DR #", "DR Date", "Customer", "CPO #", "Prod Code", "Qty", "Price", "Extension", "Inv #"]
        self.records_grid.setColumnCount(len(headers))
        self.records_grid.setHorizontalHeaderLabels(headers)
        self.records_grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.records_grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.records_grid.itemSelectionChanged.connect(self.update_display_from_selection)
        layout.addWidget(self.records_grid)

        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        refresh_btn = QPushButton("REFRESH")
        view_btn = QPushButton("VIEW")  # Note: In VFP, this was 'UPDATE' but just loads data
        close_btn = QPushButton("CLOSE")
        refresh_btn.clicked.connect(self.refresh_records)
        view_btn.clicked.connect(self.view_selected_record)
        close_btn.clicked.connect(self.close)
        button_layout.addWidget(refresh_btn)
        button_layout.addWidget(view_btn)
        button_layout.addWidget(close_btn)
        layout.addLayout(button_layout)

    def _create_entry_tab(self):
        layout = QGridLayout(self.entry_page)

        # --- Left Side: Delivery Details ---
        dr_box = QGroupBox("Delivery Details")
        dr_layout = QFormLayout(dr_box)
        self.txt_customer_dr = QComboBox();
        self.txt_customer_dr.setEditable(True)
        self.txt_customer_dr.addItems(get_all_customer_names())
        self.txt_delto_dr = QLineEdit()
        self.txt_cponum_dr = QLineEdit()
        self.txt_drnum = QLineEdit();
        self.txt_drnum.setReadOnly(True)
        self.txt_drdate = QDateEdit(QDate.currentDate())
        self.txt_salesp = QComboBox();
        self.txt_salesp.setEditable(True)  # Populate later
        self.txt_encby = QLineEdit()

        dr_layout.addRow("Customer:", self.txt_customer_dr)
        dr_layout.addRow("Deliver To:", self.txt_delto_dr)
        dr_layout.addRow("CPO No.:", self.txt_cponum_dr)
        dr_layout.addRow("DR No.:", self.txt_drnum)
        dr_layout.addRow("DR Date:", self.txt_drdate)
        dr_layout.addRow("Sales Person:", self.txt_salesp)
        dr_layout.addRow("Encoded By:", self.txt_encby)

        # Item Entry Fields
        dr_layout.addRow(QLabel("--- Item Entry ---"))
        self.txt_prodcode_dr = QComboBox();
        self.txt_prodcode_dr.setEditable(True)
        self.txt_prodcolor_dr = QLineEdit()
        self.txt_qty_dr = QLineEdit("0.00")
        self.txt_price_dr = QLineEdit("0.00")
        dr_layout.addRow("Product Code:", self.txt_prodcode_dr)
        dr_layout.addRow("Product Color:", self.txt_prodcolor_dr)
        dr_layout.addRow("Quantity:", self.txt_qty_dr)
        dr_layout.addRow("Unit Price:", self.txt_price_dr)

        item_buttons_layout = QHBoxLayout()
        add_btn = QPushButton("ADD");
        remove_btn = QPushButton("REMOVE")
        item_buttons_layout.addWidget(add_btn);
        item_buttons_layout.addWidget(remove_btn)
        dr_layout.addRow(item_buttons_layout)

        # Delivery Items Grid
        self.dr_items_grid = QTableWidget();
        self.dr_items_grid.setColumnCount(6)
        self.dr_items_grid.setHorizontalHeaderLabels(["Seq", "Code", "Color", "Qty", "Price", "Extension"])
        dr_layout.addRow(self.dr_items_grid)

        layout.addWidget(dr_box, 0, 0, 2, 1)

        # --- Right Side: Invoice Details ---
        inv_box = QGroupBox("Auto-Generated Invoice Details")
        inv_layout = QFormLayout(inv_box)
        self.txt_invnum = QLineEdit();
        self.txt_invnum.setReadOnly(True)
        self.txt_customer_inv = QLineEdit();
        self.txt_customer_inv.setReadOnly(True)
        self.txt_add1_inv = QLineEdit();
        self.txt_add1_inv.setReadOnly(True)
        self.txt_add2_inv = QLineEdit();
        self.txt_add2_inv.setReadOnly(True)
        self.txt_bstyle_inv = QLineEdit();
        self.txt_bstyle_inv.setReadOnly(True)
        self.txt_tin_inv = QLineEdit();
        self.txt_tin_inv.setReadOnly(True)
        self.txt_terms_inv = QLineEdit();
        self.txt_terms_inv.setReadOnly(True)
        self.txt_spersonnel_inv = QLineEdit();
        self.txt_spersonnel_inv.setReadOnly(True)
        self.txt_invdate = QDateEdit(QDate.currentDate())

        inv_layout.addRow("Invoice No.:", self.txt_invnum)
        inv_layout.addRow("Customer:", self.txt_customer_inv)
        inv_layout.addRow("Address 1:", self.txt_add1_inv)
        inv_layout.addRow("Address 2:", self.txt_add2_inv)
        inv_layout.addRow("Business Style:", self.txt_bstyle_inv)
        inv_layout.addRow("TIN:", self.txt_tin_inv)
        inv_layout.addRow("Terms:", self.txt_terms_inv)
        inv_layout.addRow("P.O. No. (for Inv):", self.txt_spersonnel_inv)
        inv_layout.addRow("Invoice Date:", self.txt_invdate)

        tax_layout = QHBoxLayout()
        self.chk_taxable = QCheckBox("Taxable");
        self.chk_exempt = QCheckBox("Exempt");
        self.chk_zero = QCheckBox("Zero-Rated")
        for chk in [self.chk_taxable, self.chk_exempt, self.chk_zero]: chk.setDisabled(True)
        tax_layout.addWidget(self.chk_taxable);
        tax_layout.addWidget(self.chk_exempt);
        tax_layout.addWidget(self.chk_zero)
        inv_layout.addRow("Tax Option:", tax_layout)

        # Invoice Totals
        totals_box = QGroupBox("Invoice Totals")
        totals_layout = QFormLayout(totals_box)
        self.txt_vsale_inv = QLineEdit("0.00");
        self.txt_vexempt_inv = QLineEdit("0.00");
        self.txt_vzero_inv = QLineEdit("0.00")
        self.txt_tsale_inv = QLineEdit("0.00");
        self.txt_vat_inv = QLineEdit("0.00");
        self.txt_payable_inv = QLineEdit("0.00")
        for field in [self.txt_vsale_inv, self.txt_vexempt_inv, self.txt_vzero_inv, self.txt_tsale_inv,
                      self.txt_vat_inv, self.txt_payable_inv]: field.setReadOnly(True)
        totals_layout.addRow("Vatable Sales:", self.txt_vsale_inv)
        totals_layout.addRow("VAT Exempt Sales:", self.txt_vexempt_inv)
        totals_layout.addRow("Zero-Rated Sales:", self.txt_vzero_inv)
        totals_layout.addRow("Total Sales:", self.txt_tsale_inv)
        totals_layout.addRow("VAT:", self.txt_vat_inv)
        totals_layout.addRow("Total Payable:", self.txt_payable_inv)

        inv_layout.addRow(totals_box)
        layout.addWidget(inv_box, 0, 1)

        # --- Bottom Buttons ---
        bottom_buttons = QHBoxLayout()
        bottom_buttons.addStretch()
        save_btn = QPushButton("SAVE");
        new_btn = QPushButton("NEW");
        void_btn = QPushButton("VOID")
        close_btn = QPushButton("CLOSE")

        bottom_buttons.addWidget(save_btn);
        bottom_buttons.addWidget(new_btn)
        bottom_buttons.addWidget(void_btn);
        bottom_buttons.addWidget(close_btn)
        layout.addLayout(bottom_buttons, 1, 1)

        # Connect signals
        self.txt_customer_dr.currentTextChanged.connect(self.on_customer_change)
        self.txt_prodcode_dr.currentTextChanged.connect(self.on_prodcode_change)
        add_btn.clicked.connect(self.add_item_to_grid)
        remove_btn.clicked.connect(self.remove_item_from_grid)
        save_btn.clicked.connect(self.save_transaction)
        new_btn.clicked.connect(self.new_transaction)
        void_btn.clicked.connect(self.void_transaction)  # Void is not really possible for new items

    # --- METHODS & SLOTS ---
    def new_transaction(self):
        # Clears all fields and gets new DR/INV numbers
        self.txt_drnum.setText(str(get_next_number('tbl_delivery01', 't_drnum')))
        self.txt_invnum.setText(str(get_next_number('tbl_inv01', 't_invnum')))

        # Clear DR fields
        self.txt_customer_dr.setCurrentIndex(-1)
        self.txt_delto_dr.clear()
        self.txt_cponum_dr.clear()
        self.txt_drdate.setDate(QDate.currentDate())
        self.txt_salesp.setCurrentIndex(-1)
        self.txt_encby.clear()
        self.txt_prodcode_dr.setCurrentIndex(-1)
        self.txt_prodcolor_dr.clear()
        self.txt_qty_dr.setText("0.00")
        self.txt_price_dr.setText("0.00")
        self.dr_items_grid.setRowCount(0)

        # Clear INV fields
        self.txt_customer_inv.clear();
        self.txt_add1_inv.clear();
        self.txt_add2_inv.clear()
        self.txt_bstyle_inv.clear();
        self.txt_tin_inv.clear();
        self.txt_terms_inv.clear()
        self.txt_spersonnel_inv.clear();
        self.txt_invdate.setDate(QDate.currentDate())
        self.chk_taxable.setChecked(False);
        self.chk_exempt.setChecked(False);
        self.chk_zero.setChecked(False)
        self.calculate_invoice_totals()

        self.txt_customer_dr.setFocus()

    def on_customer_change(self, customer_name):
        if not customer_name: return
        details = get_customer_details_for_invoice(customer_name)
        if details:
            self.txt_delto_dr.setText(customer_name)
            # Populate INV side
            self.txt_customer_inv.setText(customer_name)
            self.txt_add1_inv.setText(details.get('t_add1', ''))
            self.txt_add2_inv.setText(details.get('t_add2', ''))
            self.txt_bstyle_inv.setText(details.get('t_bstyle', ''))
            self.txt_tin_inv.setText(details.get('t_tin', ''))
            self.txt_terms_inv.setText(details.get('t_terms', ''))
            self.chk_taxable.setChecked(details.get('t_taxable', False))
            self.chk_exempt.setChecked(details.get('t_exempt', False))
            self.chk_zero.setChecked(details.get('t_zero', False))

            prod_codes = get_prod_codes_for_customer(customer_name)
            self.txt_prodcode_dr.clear();
            self.txt_prodcode_dr.addItems(prod_codes)
            self.txt_prodcode_dr.setCurrentIndex(-1)
        self.calculate_invoice_totals()

    def on_prodcode_change(self, prodcode):
        customer = self.txt_customer_dr.currentText()
        if not customer or not prodcode: return
        srp_data = get_srp_for_invoice(customer, prodcode)
        if srp_data:
            self.txt_price_dr.setText(f"{srp_data.get('t_srp', 0):.2f}")
            self.txt_prodcolor_dr.setText(srp_data.get('t_prodcolor', ''))

    def add_item_to_grid(self):
        try:
            qty = Decimal(self.txt_qty_dr.text());
            price = Decimal(self.txt_price_dr.text())
            prod_code = self.txt_prodcode_dr.currentText()
        except:
            QMessageBox.warning(self, "Invalid Input", "Quantity and Price must be numbers.");
            return

        if not prod_code or qty <= 0:
            QMessageBox.warning(self, "Invalid Input", "Product Code and positive Quantity are required.");
            return

        row = self.dr_items_grid.rowCount()
        self.dr_items_grid.insertRow(row)
        seq = row + 1
        extension = qty * price

        # Add to grid
        self.dr_items_grid.setItem(row, 0, QTableWidgetItem(str(seq)))
        self.dr_items_grid.setItem(row, 1, QTableWidgetItem(prod_code))
        self.dr_items_grid.setItem(row, 2, QTableWidgetItem(self.txt_prodcolor_dr.text()))
        self.dr_items_grid.setItem(row, 3, QTableWidgetItem(f"{qty:,.2f}"))
        self.dr_items_grid.setItem(row, 4, QTableWidgetItem(f"{price:,.2f}"))
        self.dr_items_grid.setItem(row, 5, QTableWidgetItem(f"{extension:,.2f}"))

        self.calculate_invoice_totals()
        self.txt_prodcode_dr.setFocus()

    def remove_item_from_grid(self):
        selected_rows = self.dr_items_grid.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select an item to remove.");
            return
        self.dr_items_grid.removeRow(selected_rows[0].row())
        self.calculate_invoice_totals()

    def calculate_invoice_totals(self):
        total_ext = sum(Decimal(self.dr_items_grid.item(r, 5).text().replace(',', '')) for r in
                        range(self.dr_items_grid.rowCount()))
        v_sale, v_exempt, v_zero, vat = Decimal('0'), Decimal('0'), Decimal('0'), Decimal('0')

        if self.chk_taxable.isChecked():
            vat = (total_ext / (1 + self.vat_rate)) * self.vat_rate
            v_sale = total_ext - vat
        elif self.chk_exempt.isChecked():
            v_exempt = total_ext
        elif self.chk_zero.isChecked():
            v_zero = total_ext

        total_sales = v_sale + v_exempt + v_zero
        total_payable = total_sales + vat

        # Update UI fields
        for field, value in [(self.txt_vsale_inv, v_sale), (self.txt_vexempt_inv, v_exempt),
                             (self.txt_vzero_inv, v_zero),
                             (self.txt_tsale_inv, total_sales), (self.txt_vat_inv, vat),
                             (self.txt_payable_inv, total_payable)]:
            field.setText(f"{value:.2f}")

    def save_transaction(self):
        if not self.txt_customer_dr.currentText() or not self.txt_encby.text():
            QMessageBox.warning(self, "Missing Info", "Customer and Encoded By are required.");
            return
        if self.dr_items_grid.rowCount() == 0:
            QMessageBox.warning(self, "No Items", "Cannot save a delivery with no items.");
            return

        # Collect DR data
        dr_header = {'t_drnum': int(self.txt_drnum.text()), 't_drdate': self.txt_drdate.date().toPyDate(),
                     't_customer': self.txt_customer_dr.currentText(), 't_delto': self.txt_delto_dr.text(),
                     't_cponum': self.txt_cponum_dr.text(), 't_salesp': self.txt_salesp.currentText(),
                     't_invnum': int(self.txt_invnum.text()), 't_encby': self.txt_encby.text(),
                     't_encdate': datetime.now(), 't_cancelled': False, 't_deleted': False}
        dr_items = [(int(self.dr_items_grid.item(r, 0).text()), self.dr_items_grid.item(r, 1).text(),
                     self.dr_items_grid.item(r, 2).text(),
                     Decimal(self.dr_items_grid.item(r, 3).text().replace(',', '')),
                     Decimal(self.dr_items_grid.item(r, 4).text().replace(',', '')),
                     Decimal(self.dr_items_grid.item(r, 5).text().replace(',', '')), False, False) for r in
                    range(self.dr_items_grid.rowCount())]

        # Collect INV data
        tax_type = 1 if self.chk_taxable.isChecked() else (2 if self.chk_exempt.isChecked() else 3)
        inv_header = {'t_invnum': int(self.txt_invnum.text()), 't_invdate': self.txt_invdate.date().toPyDate(),
                      't_customer': self.txt_customer_inv.text(), 't_add1': self.txt_add1_inv.text(),
                      't_add2': self.txt_add2_inv.text(), 't_bstyle': self.txt_bstyle_inv.text(),
                      't_tin': self.txt_tin_inv.text(), 't_terms': self.txt_terms_inv.text(),
                      't_sperson': self.txt_spersonnel_inv.text(), 't_taxtype': tax_type,
                      't_vsale': Decimal(self.txt_vsale_inv.text()), 't_vexempt': Decimal(self.txt_vexempt_inv.text()),
                      't_vzero': Decimal(self.txt_vzero_inv.text()), 't_totals': Decimal(self.txt_tsale_inv.text()),
                      't_vat': Decimal(self.txt_vat_inv.text()), 't_totalp': Decimal(self.txt_payable_inv.text()),
                      't_remarks': "", 't_encoded': datetime.now(), 't_cancel': False, 't_printed': False,
                      't_deleted': False}
        inv_items = [(int(item[0]), item[1], item[2], item[3], item[4], item[5], "", "", False, False) for item in
                     dr_items]  # Copy items, add blank Terumo fields

        if save_delivery_and_invoice(dr_header, dr_items, inv_header, inv_items):
            QMessageBox.information(self, "Success", "Delivery and Invoice saved successfully.")
            self.refresh_records();
            self.new_transaction()
        else:
            QMessageBox.critical(self, "Error", "Failed to save transaction. Please check console for details.")

    def void_transaction(self):
        QMessageBox.information(self, "Not Implemented",
                                "Voiding must be done from a separate authorized module after a transaction is saved.")

    def refresh_records(self):
        self.records_grid.setRowCount(0)
        records = get_delivery_invoice_records(self.records_search_input.text().strip())
        self.records_grid.setRowCount(len(records))
        for row, record in enumerate(records):
            dr_num, dr_date, customer, cponum, prodcode, qty, price, extension, cancelled, invnum = record
            items = [QTableWidgetItem(str(dr_num)), QTableWidgetItem(str(dr_date)), QTableWidgetItem(customer),
                     QTableWidgetItem(cponum), QTableWidgetItem(prodcode), QTableWidgetItem(f"{qty:,.2f}"),
                     QTableWidgetItem(f"{price:,.2f}"), QTableWidgetItem(f"{extension:,.2f}"),
                     QTableWidgetItem(str(invnum))]
            for col, item in enumerate(items):
                if cancelled: item.setBackground(QColor("pink"))
                self.records_grid.setItem(row, col, item)
        self.records_grid.resizeColumnsToContents()

    def update_display_from_selection(self):
        rows = self.records_grid.selectionModel().selectedRows()
        if not rows: return
        row = rows[0].row()
        self.lbl_display.setText(f"{self.records_grid.item(row, 0).text()} - {self.records_grid.item(row, 2).text()}")
        self.lbl_display_inv.setText(self.records_grid.item(row, 8).text())

    def view_selected_record(self):
        QMessageBox.information(self, "View Only",
                                "This form is for new entries. Viewing and editing saved records should be done in the respective Delivery or Invoice modules.")


# ==============================================================================
# MAIN EXECUTION
# ==============================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    initialize_database()
    window = DeliveryInvoiceWindow()
    window.show()
    sys.exit(app.exec())