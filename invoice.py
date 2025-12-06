import sys
import psycopg
import psycopg.rows
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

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
    """Creates all required tables for the invoice application if they don't exist."""
    conn = get_connection()
    if not conn:
        sys.exit("Database connection failed. Application cannot start.")

    # These tables are based on the VFP form's usage.
    # Added some NOT NULL constraints for data integrity.
    create_statements = [
        """
        CREATE TABLE IF NOT EXISTS tbl_inv01 (
            t_invnum INTEGER PRIMARY KEY,
            t_invdate DATE NOT NULL,
            t_customer VARCHAR(255) NOT NULL,
            t_add1 TEXT,
            t_add2 TEXT,
            t_bstyle VARCHAR(255),
            t_tin VARCHAR(100),
            t_terms VARCHAR(100),
            t_sperson VARCHAR(255),
            t_taxtype INTEGER, -- 1:Taxable, 2:Exempt, 3:Zero
            t_vsale NUMERIC(15, 2) DEFAULT 0,
            t_vexempt NUMERIC(15, 2) DEFAULT 0,
            t_vzero NUMERIC(15, 2) DEFAULT 0,
            t_totals NUMERIC(15, 2) DEFAULT 0,
            t_vat NUMERIC(15, 2) DEFAULT 0,
            t_lvat NUMERIC(15, 2) DEFAULT 0,
            t_salesv NUMERIC(15, 2) DEFAULT 0,
            t_totalp NUMERIC(15, 2) DEFAULT 0,
            t_remarks TEXT,
            t_encoded TIMESTAMP,
            t_cancel BOOLEAN DEFAULT FALSE,
            t_printed BOOLEAN DEFAULT FALSE,
            t_deleted BOOLEAN DEFAULT FALSE
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_inv02 (
            id SERIAL PRIMARY KEY,
            t_invnum INTEGER NOT NULL REFERENCES tbl_inv01(t_invnum) ON DELETE CASCADE,
            t_seq INTEGER NOT NULL,
            t_prodcode VARCHAR(100),
            t_prodcolor VARCHAR(255),
            t_qty NUMERIC(12, 2),
            t_price NUMERIC(12, 2),
            t_ext NUMERIC(14, 2),
            t_ic VARCHAR(255), -- Terumo Code
            t_id VARCHAR(255), -- Terumo Desc
            t_cancel BOOLEAN DEFAULT FALSE, -- Note: VFP uses this, but logic seems tied to header
            t_deleted BOOLEAN DEFAULT FALSE,
            UNIQUE(t_invnum, t_seq)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_tax (
            id SERIAL PRIMARY KEY,
            t_tax NUMERIC(5, 2) NOT NULL
        );
        -- Insert a default tax rate if table is empty
        INSERT INTO tbl_tax (t_tax) SELECT 12.00 WHERE NOT EXISTS (SELECT 1 FROM tbl_tax);
        """
    ]
    try:
        with conn.cursor() as cur:
            for statement in create_statements:
                cur.execute(statement)
            conn.commit()
            print("Invoice module database tables initialized successfully.")
    except psycopg.Error as e:
        show_db_error(e)
    finally:
        if conn: conn.close()


def get_tax_rate():
    """Fetches the current VAT rate from the database."""
    conn = get_connection()
    if not conn: return Decimal('0.12')  # Default to 12% if DB fails
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT t_tax FROM tbl_tax LIMIT 1;")
            rate = cur.fetchone()
            return Decimal(rate[0]) / Decimal(100) if rate else Decimal('0.12')
    except psycopg.Error:
        return Decimal('0.12')
    finally:
        if conn: conn.close()


def get_next_invoice_number():
    conn = get_connection()
    if not conn: return 1
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(t_invnum) FROM tbl_inv01;")
            max_id = cur.fetchone()[0]
            return (max_id or 0) + 1
    finally:
        if conn: conn.close()


def get_invoice_records(search_key=None):
    conn = get_connection()
    if not conn: return []
    sql = """
        SELECT t_invnum, t_invdate, t_customer, t_vsale, t_vexempt, t_vzero, 
               t_totals, t_vat, t_totalp, t_cancel, t_printed
        FROM tbl_inv01 WHERE t_deleted = FALSE
    """
    params = []
    if search_key:
        sql += " AND (CAST(t_invnum AS TEXT) ILIKE %s OR t_customer ILIKE %s)"
        pattern = f"%{search_key}%"
        params = [pattern, pattern]
    sql += " ORDER BY t_invnum DESC;"
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    except psycopg.Error as e:
        show_db_error(e)
        return []
    finally:
        if conn: conn.close()


def get_full_invoice_details(inv_num):
    header_sql = "SELECT * FROM tbl_inv01 WHERE t_invnum = %s AND t_deleted = FALSE;"
    items_sql = "SELECT * FROM tbl_inv02 WHERE t_invnum = %s AND t_deleted = FALSE ORDER BY t_seq;"

    conn = get_connection()
    if not conn: return None, []
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(header_sql, [inv_num])
            header = cur.fetchone()
            cur.execute(items_sql, [inv_num])
            items = cur.fetchall()
            return header, items
    except psycopg.Error as e:
        show_db_error(e)
        return None, []
    finally:
        if conn: conn.close()


def save_invoice_transaction(header_data, items_data, is_update=False):
    conn = get_connection()
    if not conn: return False

    try:
        with conn.cursor() as cur:
            # Step 1: Save or Update Header
            if is_update:
                cols = ", ".join([f"{k} = %s" for k in header_data if k != 't_invnum'])
                vals = [header_data[k] for k in header_data if k != 't_invnum'] + [header_data['t_invnum']]
                cur.execute(f"UPDATE tbl_inv01 SET {cols} WHERE t_invnum = %s;", vals)
            else:
                cols = ", ".join(header_data.keys())
                placeholders = ", ".join(["%s"] * len(header_data))
                cur.execute(f"INSERT INTO tbl_inv01 ({cols}) VALUES ({placeholders});", list(header_data.values()))

            # Step 2: Clear old items for this invoice (on update)
            if is_update:
                cur.execute("DELETE FROM tbl_inv02 WHERE t_invnum = %s;", [header_data['t_invnum']])

            # Step 3: Insert all new items
            if items_data:
                item_cols = ("t_invnum, t_seq, t_prodcode, t_prodcolor, t_qty, t_price, "
                             "t_ext, t_ic, t_id, t_deleted")
                items_with_invnum = [(header_data['t_invnum'],) + tuple(item) for item in items_data]
                insert_query = f"INSERT INTO tbl_inv02 ({item_cols}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);"
                cur.executemany(insert_query, items_with_invnum)

            conn.commit()
            return True

    except psycopg.Error as e:
        conn.rollback()
        show_db_error(e)
        return False
    finally:
        if conn: conn.close()


def void_invoice(inv_num):
    conn = get_connection()
    if not conn: return False
    try:
        with conn.cursor() as cur:
            # Void header and zero out amounts
            cur.execute("""
                UPDATE tbl_inv01 
                SET t_cancel = TRUE, t_vsale = 0, t_vexempt = 0, t_vzero = 0, 
                    t_totals = 0, t_vat = 0, t_lvat = 0, t_salesv = 0, t_totalp = 0
                WHERE t_invnum = %s;
            """, [inv_num])
            # Mark all items as cancelled/deleted as well
            cur.execute("UPDATE tbl_inv02 SET t_cancel = TRUE, t_deleted = TRUE WHERE t_invnum = %s;", [inv_num])
            conn.commit()
            return cur.rowcount > 0
    except psycopg.Error as e:
        show_db_error(e)
        return False
    finally:
        if conn: conn.close()


# Mock functions for dependencies from other forms
def get_customer_details_for_invoice(customer_name):
    conn = get_connection()
    if not conn: return None
    sql = "SELECT * FROM tbl_customer01 WHERE t_customer = %s LIMIT 1;"
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(sql, [customer_name])
            return cur.fetchone()
    finally:
        if conn: conn.close()


def get_srp_for_invoice(customer, prodcode):
    conn = get_connection()
    if not conn: return None
    sql = "SELECT t_srp, t_prodcolor FROM tbl_srp WHERE t_customer = %s AND t_prodcode = %s LIMIT 1;"
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(sql, [customer, prodcode])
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

class InvoiceWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MANUAL INVOICE --- INVOICE WITH LESS WTAX")
        self.setGeometry(100, 100, 1032, 631)

        self.current_invoice_for_edit = None
        self.vat_rate = get_tax_rate()

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.entry_page = QWidget()
        self.records_page = QWidget()

        self.tabs.addTab(self.entry_page, "INVOICE ENTRY")
        self.tabs.addTab(self.records_page, "INVOICE RECORD")

        self._create_entry_tab()
        self._create_records_tab()

        self.statusBar().showMessage("Ready")
        self.clear_entry_form()
        self.refresh_records()

    # --- TAB 1: ENTRY ---
    def _create_entry_tab(self):
        layout = QGridLayout(self.entry_page)

        # --- Left Side: Customer & Item Details ---
        left_box = QGroupBox("Customer & Item Details")
        left_layout = QFormLayout(left_box)

        self.txt_customer = QComboBox()
        self.txt_customer.setEditable(True)
        self.txt_customer.addItems(get_all_customer_names())
        self.txt_customer.currentTextChanged.connect(self.on_customer_change)

        self.txt_add1 = QLineEdit()
        self.txt_add2 = QLineEdit()
        self.txt_bstyle = QLineEdit()
        self.txt_tin = QLineEdit()
        self.txt_terms = QLineEdit()
        self.txt_spersonnel = QLineEdit()
        self.txt_invdate = QDateEdit(QDate.currentDate())

        left_layout.addRow("Customer:", self.txt_customer)
        left_layout.addRow("Address:", self.txt_add1)
        left_layout.addRow("", self.txt_add2)
        left_layout.addRow("Business Style:", self.txt_bstyle)
        left_layout.addRow("TIN:", self.txt_tin)
        left_layout.addRow("Terms:", self.txt_terms)
        left_layout.addRow("PO No.:", self.txt_spersonnel)
        left_layout.addRow("Invoice Date:", self.txt_invdate)

        # Tax Options
        tax_layout = QHBoxLayout()
        self.chk_taxable = QCheckBox("Taxable")
        self.chk_exempt = QCheckBox("Exempt")
        self.chk_zero = QCheckBox("Zero-Rated")
        self.chk_taxable.setDisabled(True)
        self.chk_exempt.setDisabled(True)
        self.chk_zero.setDisabled(True)
        tax_layout.addWidget(self.chk_taxable)
        tax_layout.addWidget(self.chk_exempt)
        tax_layout.addWidget(self.chk_zero)
        left_layout.addRow("Tax Options:", tax_layout)

        # Item Entry Fields
        left_layout.addRow(QLabel("--- Item Details ---"))
        self.txt_qty = QLineEdit("0.00")
        self.txt_prodcode = QComboBox()
        self.txt_prodcode.setEditable(True)
        self.txt_prodcode.currentTextChanged.connect(self.on_prodcode_change)
        self.txt_prodcolor = QLineEdit()
        self.txt_price = QLineEdit("0.00")

        left_layout.addRow("Qty (kg):", self.txt_qty)
        left_layout.addRow("Product Code:", self.txt_prodcode)
        left_layout.addRow("Product Color:", self.txt_prodcolor)
        left_layout.addRow("Unit Price:", self.txt_price)

        layout.addWidget(left_box, 0, 0, 2, 1)

        # --- Middle: Item Grid ---
        self.items_grid = QTableWidget()
        self.items_grid.setColumnCount(6)
        self.items_grid.setHorizontalHeaderLabels(["Seq", "Product Code", "Color", "Qty", "Price", "Extension"])
        self.items_grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.items_grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.items_grid.itemDoubleClicked.connect(self.load_item_for_edit)
        layout.addWidget(self.items_grid, 0, 1)

        item_buttons_layout = QHBoxLayout()
        append_btn = QPushButton("APPEND")
        remove_btn = QPushButton("REMOVE")
        clear_item_btn = QPushButton("CLEAR ITEM")
        append_btn.clicked.connect(self.add_or_update_item)
        remove_btn.clicked.connect(self.remove_item)
        clear_item_btn.clicked.connect(self.clear_item_fields)
        item_buttons_layout.addWidget(append_btn)
        item_buttons_layout.addWidget(remove_btn)
        item_buttons_layout.addWidget(clear_item_btn)
        layout.addLayout(item_buttons_layout, 1, 1)

        # --- Right Side: Invoice & Totals ---
        right_box = QGroupBox("Invoice Totals")
        right_layout = QFormLayout(right_box)

        inv_num_layout = QHBoxLayout()
        self.chk_manual_inv = QCheckBox("Manual Invoice No.")
        self.txt_invnum = QLineEdit()
        self.txt_invnum.setReadOnly(True)
        self.txt_invnum.setFont(QFont("Tahoma", 16, QFont.Weight.Bold))
        self.chk_manual_inv.toggled.connect(self.txt_invnum.setReadOnly)
        inv_num_layout.addWidget(self.chk_manual_inv)
        inv_num_layout.addWidget(self.txt_invnum)
        right_layout.addRow(inv_num_layout)

        self.lbl_cancel_status = QLabel("")
        self.lbl_cancel_status.setFont(QFont("Tahoma", 18, QFont.Weight.Bold))
        self.lbl_cancel_status.setStyleSheet("color: red;")
        right_layout.addRow("Status:", self.lbl_cancel_status)

        self.txt_payable = QLineEdit("0.00")
        self.txt_payable.setReadOnly(True)
        self.txt_payable.setFont(QFont("Tahoma", 20, QFont.Weight.Bold))
        self.txt_payable.setStyleSheet("color: #0080C0;")
        right_layout.addRow("Amount Payable:", self.txt_payable)

        self.txt_vsale = QLineEdit("0.00")
        self.txt_vexempt = QLineEdit("0.00")
        self.txt_vzero = QLineEdit("0.00")
        self.txt_tsale = QLineEdit("0.00")
        self.txt_vat = QLineEdit("0.00")
        self.txt_lvat = QLineEdit("0.00")  # Less WTAX
        self.txt_salesv = QLineEdit("0.00")  # Total Sales VAT Inc

        for field in [self.txt_vsale, self.txt_vexempt, self.txt_vzero, self.txt_tsale, self.txt_vat, self.txt_lvat,
                      self.txt_salesv]:
            field.setReadOnly(True)

        right_layout.addRow("Vatable Sales:", self.txt_vsale)
        right_layout.addRow("VAT Exempt Sales:", self.txt_vexempt)
        right_layout.addRow("Zero-Rated Sales:", self.txt_vzero)
        right_layout.addRow("Total Sales:", self.txt_tsale)
        right_layout.addRow(f"{self.vat_rate * 100:.0f}% Value Added Tax:", self.txt_vat)
        right_layout.addRow("Less WTAX:", self.txt_lvat)
        right_layout.addRow("Total Sales (VAT Inc):", self.txt_salesv)

        layout.addWidget(right_box, 0, 2, 2, 1)

        # --- Bottom Buttons ---
        bottom_buttons = QHBoxLayout()
        save_btn = QPushButton("SAVE")
        print_btn = QPushButton("PRINT")
        new_btn = QPushButton("NEW")
        void_btn = QPushButton("VOID")
        close_btn = QPushButton("CLOSE")

        save_btn.clicked.connect(self.save_invoice)
        new_btn.clicked.connect(self.clear_entry_form)
        void_btn.clicked.connect(self.void_invoice)
        close_btn.clicked.connect(self.close)

        bottom_buttons.addStretch()
        bottom_buttons.addWidget(save_btn)
        bottom_buttons.addWidget(print_btn)
        bottom_buttons.addWidget(new_btn)
        bottom_buttons.addWidget(void_btn)
        bottom_buttons.addWidget(close_btn)
        layout.addLayout(bottom_buttons, 2, 0, 1, 3)

    # --- TAB 2: RECORDS ---
    def _create_records_tab(self):
        layout = QVBoxLayout(self.records_page)

        top_layout = QHBoxLayout()
        top_layout.addStretch()
        top_layout.addWidget(QLabel("Search:"))
        self.records_search_input = QLineEdit()
        self.records_search_input.setPlaceholderText("Invoice # or Customer Name")
        self.records_search_input.returnPressed.connect(self.filter_invoice_records)
        search_btn = QPushButton("SEARCH")
        search_btn.clicked.connect(self.filter_invoice_records)
        top_layout.addWidget(self.records_search_input)
        top_layout.addWidget(search_btn)
        layout.addLayout(top_layout)

        self.records_grid = QTableWidget()
        headers = [
            "Inv #", "Date", "Customer", "V-Sales", "V-Exempt", "V-Zero",
            "Total Sales", "VAT", "Total Payable", "Cancelled", "Printed"
        ]
        self.records_grid.setColumnCount(len(headers))
        self.records_grid.setHorizontalHeaderLabels(headers)
        self.records_grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.records_grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.records_grid)

        bottom_buttons = QHBoxLayout()
        bottom_buttons.addStretch()
        view_btn = QPushButton("VIEW / EDIT")
        refresh_btn = QPushButton("REFRESH")
        view_btn.clicked.connect(self.view_selected_invoice)
        refresh_btn.clicked.connect(self.refresh_records)
        bottom_buttons.addWidget(view_btn)
        bottom_buttons.addWidget(refresh_btn)
        layout.addLayout(bottom_buttons)

    # --- METHODS & SLOTS ---
    def clear_entry_form(self):
        self.current_invoice_for_edit = None
        self.txt_invnum.setText(str(get_next_invoice_number()))
        self.txt_customer.setCurrentIndex(-1)
        self.txt_add1.clear()
        self.txt_add2.clear()
        self.txt_bstyle.clear()
        self.txt_tin.clear()
        self.txt_terms.clear()
        self.txt_spersonnel.clear()
        self.txt_invdate.setDate(QDate.currentDate())
        self.chk_manual_inv.setChecked(False)
        self.lbl_cancel_status.hide()

        self.items_grid.setRowCount(0)
        self.clear_item_fields()
        self.calculate_totals()

        self.txt_customer.setFocus()

    def clear_item_fields(self):
        self.txt_qty.setText("0.00")
        self.txt_prodcode.setCurrentIndex(-1)
        self.txt_prodcolor.clear()
        self.txt_price.setText("0.00")
        self.items_grid.clearSelection()  # Deselect to indicate new item

    def on_customer_change(self, customer_name):
        if not customer_name: return
        details = get_customer_details_for_invoice(customer_name)
        if details:
            self.txt_add1.setText(details.get('t_add1', ''))
            self.txt_add2.setText(details.get('t_add2', ''))
            self.txt_bstyle.setText(details.get('t_bstyle', ''))
            self.txt_tin.setText(details.get('t_tin', ''))
            self.txt_terms.setText(details.get('t_terms', ''))
            self.txt_spersonnel.setText(details.get('t_agent', ''))
            self.chk_taxable.setChecked(details.get('t_taxable', False))
            self.chk_exempt.setChecked(details.get('t_exempt', False))
            self.chk_zero.setChecked(details.get('t_zero', False))

            # Populate product codes for this customer
            prod_codes = get_prod_codes_for_customer(customer_name)
            self.txt_prodcode.clear()
            self.txt_prodcode.addItems(prod_codes)
            self.txt_prodcode.setCurrentIndex(-1)
        self.calculate_totals()  # Recalculate based on new tax status

    def on_prodcode_change(self, prodcode):
        customer = self.txt_customer.currentText()
        if not customer or not prodcode: return
        srp_data = get_srp_for_invoice(customer, prodcode)
        if srp_data:
            self.txt_price.setText(f"{srp_data.get('t_srp', 0):.2f}")
            self.txt_prodcolor.setText(srp_data.get('t_prodcolor', ''))

    def add_or_update_item(self):
        try:
            qty = Decimal(self.txt_qty.text())
            price = Decimal(self.txt_price.text())
            prod_code = self.txt_prodcode.currentText()
        except:
            QMessageBox.warning(self, "Invalid Input", "Quantity and Price must be numbers.")
            return

        if not prod_code or qty <= 0:
            QMessageBox.warning(self, "Invalid Input", "Product Code and positive Quantity are required.")
            return

        selected_row = self.items_grid.currentRow()
        if selected_row >= 0:  # Update existing item
            row_to_update = selected_row
        else:  # Add new item
            row_to_update = self.items_grid.rowCount()
            self.items_grid.insertRow(row_to_update)
            self.items_grid.setItem(row_to_update, 0, QTableWidgetItem(str(row_to_update + 1)))

        extension = qty * price
        self.items_grid.setItem(row_to_update, 1, QTableWidgetItem(prod_code))
        self.items_grid.setItem(row_to_update, 2, QTableWidgetItem(self.txt_prodcolor.text()))
        self.items_grid.setItem(row_to_update, 3, QTableWidgetItem(f"{qty:,.2f}"))
        self.items_grid.setItem(row_to_update, 4, QTableWidgetItem(f"{price:,.2f}"))
        self.items_grid.setItem(row_to_update, 5, QTableWidgetItem(f"{extension:,.2f}"))

        self.calculate_totals()
        self.clear_item_fields()

    def remove_item(self):
        selected_rows = self.items_grid.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select an item to remove.")
            return
        self.items_grid.removeRow(selected_rows[0].row())
        self.calculate_totals()

    def load_item_for_edit(self, item):
        row = item.row()
        self.txt_qty.setText(self.items_grid.item(row, 3).text().replace(',', ''))
        self.txt_prodcode.setCurrentText(self.items_grid.item(row, 1).text())
        self.txt_prodcolor.setText(self.items_grid.item(row, 2).text())
        self.txt_price.setText(self.items_grid.item(row, 4).text().replace(',', ''))
        self.items_grid.selectRow(row)  # Keep selection to indicate update mode

    def calculate_totals(self):
        total_extension = Decimal('0.00')
        for row in range(self.items_grid.rowCount()):
            total_extension += Decimal(self.items_grid.item(row, 5).text().replace(',', ''))

        v_sale, v_exempt, v_zero = Decimal('0.00'), Decimal('0.00'), Decimal('0.00')
        vat = Decimal('0.00')

        if self.chk_taxable.isChecked():
            # Formula from VFP: payable = total_extension, vat is extracted
            payable = total_extension
            vat = (payable / (1 + self.vat_rate)) * self.vat_rate
            v_sale = payable - vat
        elif self.chk_exempt.isChecked():
            v_exempt = total_extension
        elif self.chk_zero.isChecked():
            v_zero = total_extension

        total_sales = v_sale + v_exempt + v_zero
        lvat = v_sale * Decimal('0.01')  # Less WTAX is 1% of Vatable Sales
        sales_vat_inc = total_sales + vat
        final_payable = sales_vat_inc - lvat

        # Update UI fields, rounding to 2 decimal places
        self.txt_vsale.setText(f"{v_sale:.2f}")
        self.txt_vexempt.setText(f"{v_exempt:.2f}")
        self.txt_vzero.setText(f"{v_zero:.2f}")
        self.txt_tsale.setText(f"{total_sales:.2f}")
        self.txt_vat.setText(f"{vat:.2f}")
        self.txt_lvat.setText(f"{lvat:.2f}")
        self.txt_salesv.setText(f"{sales_vat_inc:.2f}")
        self.txt_payable.setText(f"{final_payable:.2f}")

    def save_invoice(self):
        if not self.txt_customer.currentText():
            QMessageBox.warning(self, "Validation Error", "Customer is required.")
            return
        if self.items_grid.rowCount() == 0:
            QMessageBox.warning(self, "Validation Error", "Cannot save an invoice with no items.")
            return

        # Collect header data
        tax_type = 1 if self.chk_taxable.isChecked() else (2 if self.chk_exempt.isChecked() else 3)
        header_data = {
            't_invnum': int(self.txt_invnum.text()), 't_invdate': self.txt_invdate.date().toPyDate(),
            't_customer': self.txt_customer.currentText(), 't_add1': self.txt_add1.text(),
            't_add2': self.txt_add2.text(), 't_bstyle': self.txt_bstyle.text(),
            't_tin': self.txt_tin.text(), 't_terms': self.txt_terms.text(),
            't_sperson': self.txt_spersonnel.text(), 't_taxtype': tax_type,
            't_vsale': Decimal(self.txt_vsale.text()), 't_vexempt': Decimal(self.txt_vexempt.text()),
            't_vzero': Decimal(self.txt_vzero.text()), 't_totals': Decimal(self.txt_tsale.text()),
            't_vat': Decimal(self.txt_vat.text()), 't_lvat': Decimal(self.txt_lvat.text()),
            't_salesv': Decimal(self.txt_salesv.text()), 't_totalp': Decimal(self.txt_payable.text()),
            't_remarks': "", 't_encoded': datetime.now(), 't_cancel': False, 't_printed': False, 't_deleted': False
        }

        # Collect item data
        items_data = []
        for row in range(self.items_grid.rowCount()):
            items_data.append((
                int(self.items_grid.item(row, 0).text()),  # Seq
                self.items_grid.item(row, 1).text(),  # Prod Code
                self.items_grid.item(row, 2).text(),  # Color
                Decimal(self.items_grid.item(row, 3).text().replace(',', '')),  # Qty
                Decimal(self.items_grid.item(row, 4).text().replace(',', '')),  # Price
                Decimal(self.items_grid.item(row, 5).text().replace(',', '')),  # Extension
                "", "", False  # t_ic, t_id, t_deleted
            ))

        is_update = self.current_invoice_for_edit is not None
        if save_invoice_transaction(header_data, items_data, is_update=is_update):
            QMessageBox.information(self, "Success", "Invoice saved successfully.")
            self.refresh_records()
            self.clear_entry_form()
        else:
            QMessageBox.critical(self, "Error", "Failed to save invoice.")

    def void_invoice(self):
        if self.current_invoice_for_edit is None:
            QMessageBox.warning(self, "No Invoice Loaded", "Please view an invoice before voiding.")
            return

        reply = QMessageBox.question(self, "Confirm Void",
                                     f"Are you sure you want to void Invoice #{self.current_invoice_for_edit}?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            if void_invoice(self.current_invoice_for_edit):
                QMessageBox.information(self, "Success", "Invoice has been voided.")
                self.refresh_records()
                self.clear_entry_form()
            else:
                QMessageBox.critical(self, "Error", "Failed to void invoice.")

    def refresh_records(self):
        self.records_grid.setRowCount(0)
        records = get_invoice_records(self.records_search_input.text().strip())
        self.records_grid.setRowCount(len(records))

        for row, record in enumerate(records):
            for col, value in enumerate(record):
                item = QTableWidgetItem(f"{value:,.2f}" if isinstance(value, Decimal) else str(value))
                if col == 9 and value is True:  # t_cancel
                    item.setBackground(QColor("red"))
                if col == 10 and value is True:  # t_printed
                    item.setForeground(QColor("blue"))
                self.records_grid.setItem(row, col, item)
        self.records_grid.resizeColumnsToContents()

    def filter_invoice_records(self):
        self.refresh_records()

    def view_selected_invoice(self):
        selected_rows = self.records_grid.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select an invoice to view.")
            return

        inv_num = int(self.records_grid.item(selected_rows[0].row(), 0).text())
        header, items = get_full_invoice_details(inv_num)

        if not header:
            QMessageBox.critical(self, "Error", "Could not load invoice details.")
            return

        self.clear_entry_form()  # Start fresh
        self.current_invoice_for_edit = inv_num

        # Load header
        self.txt_invnum.setText(str(header.get('t_invnum')))
        self.txt_customer.setCurrentText(header.get('t_customer', ''))
        # Other fields are populated by on_customer_change
        self.txt_invdate.setDate(QDate.fromString(str(header.get('t_invdate')), "yyyy-MM-dd"))

        # Load items
        for item in items:
            self.items_grid.insertRow(self.items_grid.rowCount())
            row = self.items_grid.rowCount() - 1
            self.items_grid.setItem(row, 0, QTableWidgetItem(str(item.get('t_seq'))))
            self.items_grid.setItem(row, 1, QTableWidgetItem(item.get('t_prodcode')))
            self.items_grid.setItem(row, 2, QTableWidgetItem(item.get('t_prodcolor')))
            self.items_grid.setItem(row, 3, QTableWidgetItem(f"{item.get('t_qty', 0):,.2f}"))
            self.items_grid.setItem(row, 4, QTableWidgetItem(f"{item.get('t_price', 0):,.2f}"))
            self.items_grid.setItem(row, 5, QTableWidgetItem(f"{item.get('t_ext', 0):,.2f}"))

        self.calculate_totals()  # Recalculate and display totals

        # Handle UI state for cancelled/printed invoices
        if header.get('t_cancel'):
            self.lbl_cancel_status.setText("CANCELLED")
            self.lbl_cancel_status.show()

        if header.get('t_cancel') or header.get('t_printed'):
            self.entry_page.setEnabled(False)  # Disable the whole page
        else:
            self.entry_page.setEnabled(True)

        self.tabs.setCurrentWidget(self.entry_page)


# ==============================================================================
# MAIN EXECUTION
# ==============================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    initialize_database()
    window = InvoiceWindow()
    window.show()
    sys.exit(app.exec())