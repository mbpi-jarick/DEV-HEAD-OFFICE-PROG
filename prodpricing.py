import sys
import psycopg
import psycopg.rows
from datetime import datetime
from decimal import Decimal

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QGroupBox, QFormLayout, QMessageBox, QTabWidget, QDateEdit, QHeaderView, QCheckBox,
    QComboBox, QTextEdit, QDialog, QDialogButtonBox
)
from PyQt6.QtCore import Qt, pyqtSlot, QDate
from PyQt6.QtGui import QFont, QColor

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

    create_statements = [
        """
        CREATE TABLE IF NOT EXISTS tbl_quotation01 (
            t_qnum INTEGER PRIMARY KEY,
            t_qdate DATE,
            t_customer VARCHAR(255),
            t_add1 TEXT,
            t_add2 TEXT,
            t_tel VARCHAR(100),
            t_fax VARCHAR(100),
            t_attention VARCHAR(255),
            t_terms VARCHAR(100),
            t_note TEXT,
            t_prepared VARCHAR(100),
            t_cancel BOOLEAN DEFAULT FALSE,
            t_deleted BOOLEAN DEFAULT FALSE -- ADDED
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_quotation02 (
            id SERIAL PRIMARY KEY,
            t_qnum INTEGER REFERENCES tbl_quotation01(t_qnum) ON DELETE CASCADE,
            t_seq INTEGER,
            t_prodcode VARCHAR(100),
            t_prodcolor VARCHAR(255),
            t_unitprice NUMERIC(12, 2),
            t_remarks TEXT,
            t_cancel BOOLEAN DEFAULT FALSE,
            t_deleted BOOLEAN DEFAULT FALSE, -- ADDED
            UNIQUE(t_qnum, t_seq)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_prodlisting (
            id SERIAL PRIMARY KEY,
            t_prodid VARCHAR(100) UNIQUE,
            t_prodcode VARCHAR(100) UNIQUE,
            t_prodcolor VARCHAR(255),
            t_resin VARCHAR(100),
            t_cmaid VARCHAR(100),
            t_matchedby VARCHAR(100),
            t_remarks TEXT
        );
        """
    ]
    try:
        with conn.cursor() as cur:
            for statement in create_statements:
                cur.execute(statement)
            conn.commit()
            print("Quotation module database tables initialized successfully.")
    except psycopg.Error as e:
        show_db_error(e)
    finally:
        if conn: conn.close()


def get_next_quotation_number():
    conn = get_connection()
    if not conn: return 1
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(t_qnum) FROM tbl_quotation01;")
            max_id = cur.fetchone()[0]
            return (max_id or 0) + 1
    finally:
        if conn: conn.close()


def get_quotation_records(search_key=None):
    conn = get_connection()
    if not conn: return []
    sql = """
        SELECT a.t_qnum, a.t_qdate, a.t_customer, b.t_prodcode, 
               b.t_unitprice, b.t_remarks, a.t_note, b.t_seq, a.t_cancel
        FROM tbl_quotation01 a
        JOIN tbl_quotation02 b ON a.t_qnum = b.t_qnum
        WHERE a.t_deleted = FALSE AND b.t_deleted = FALSE -- MODIFIED
    """
    params = []
    if search_key:
        sql += " AND (CAST(a.t_qnum AS TEXT) ILIKE %s OR a.t_customer ILIKE %s OR b.t_prodcode ILIKE %s)"
        pattern = f"%{search_key}%"
        params = [pattern, pattern, pattern]
    sql += " ORDER BY a.t_qnum DESC, b.t_seq ASC;"
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    except psycopg.Error as e:
        show_db_error(e);
        return []
    finally:
        if conn: conn.close()


def get_full_quotation_details(q_num):
    header_sql = "SELECT * FROM tbl_quotation01 WHERE t_qnum = %s AND t_deleted = FALSE;"
    items_sql = "SELECT * FROM tbl_quotation02 WHERE t_qnum = %s AND t_deleted = FALSE AND t_cancel = FALSE ORDER BY t_seq;"
    conn = get_connection()
    if not conn: return None, []
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(header_sql, [q_num]);
            header = cur.fetchone()
            cur.execute(items_sql, [q_num]);
            items = cur.fetchall()
            return header, items
    except psycopg.Error as e:
        show_db_error(e);
        return None, []
    finally:
        if conn: conn.close()


def save_quotation_transaction(header_data, items_data, is_update=False):
    conn = get_connection()
    if not conn: return False
    try:
        with conn.cursor() as cur:
            if is_update:
                cols = ", ".join([f"{k} = %s" for k in header_data if k != 't_qnum'])
                vals = [header_data[k] for k in header_data if k != 't_qnum'] + [header_data['t_qnum']]
                cur.execute(f"UPDATE tbl_quotation01 SET {cols} WHERE t_qnum = %s;", vals)
                cur.execute("DELETE FROM tbl_quotation02 WHERE t_qnum = %s;", [header_data['t_qnum']])
            else:
                cols = ", ".join(header_data.keys())
                placeholders = ", ".join(["%s"] * len(header_data))
                cur.execute(f"INSERT INTO tbl_quotation01 ({cols}) VALUES ({placeholders});",
                            list(header_data.values()))

            if items_data:
                item_cols = "t_qnum, t_seq, t_prodcode, t_prodcolor, t_unitprice, t_remarks, t_cancel, t_deleted"  # MODIFIED
                items_with_qnum = [(header_data['t_qnum'],) + tuple(item) for item in items_data]
                insert_query = f"INSERT INTO tbl_quotation02 ({item_cols}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);"  # MODIFIED
                cur.executemany(insert_query, items_with_qnum)
            conn.commit();
            return True
    except psycopg.Error as e:
        conn.rollback();
        show_db_error(e);
        return False
    finally:
        if conn: conn.close()


def void_quotation(q_num):
    conn = get_connection()
    if not conn: return False
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE tbl_quotation01 SET t_cancel = TRUE WHERE t_qnum = %s;", [q_num])
            cur.execute("UPDATE tbl_quotation02 SET t_cancel = TRUE WHERE t_qnum = %s;", [q_num])
            conn.commit();
            return cur.rowcount > 0
    except psycopg.Error as e:
        show_db_error(e);
        return False
    finally:
        if conn: conn.close()


def get_data_for_export(start_date, end_date):
    conn = get_connection()
    if not conn: return []
    sql = """
        SELECT a.t_qnum, a.t_qdate, a.t_customer, b.t_prodcode, b.t_unitprice, b.t_remarks
        FROM tbl_quotation01 a JOIN tbl_quotation02 b ON a.t_qnum = b.t_qnum
        WHERE a.t_qdate BETWEEN %s AND %s AND a.t_cancel = FALSE AND b.t_cancel = FALSE
        AND a.t_deleted = FALSE AND b.t_deleted = FALSE
        ORDER BY a.t_qnum;
    """
    try:
        with conn.cursor() as cur:
            cur.execute(sql, [start_date, end_date]);
            return cur.fetchall()
    except psycopg.Error as e:
        show_db_error(e);
        return []
    finally:
        if conn: conn.close()


# Other DB functions (mocked from previous forms)
def get_customer_details_for_invoice(name):
    conn = get_connection()
    if not conn: return {}
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("SELECT * FROM tbl_customer01 WHERE t_customer = %s LIMIT 1", [name])
            return cur.fetchone() or {}
    finally:
        if conn: conn.close()


def get_all_customer_names():
    conn = get_connection()
    if not conn: return []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT t_customer FROM tbl_customer01 ORDER BY t_customer")
            return [row[0] for row in cur.fetchall()]
    finally:
        if conn: conn.close()


def get_all_prod_codes():
    conn = get_connection()
    if not conn: return []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT t_prodcode FROM tbl_prodlisting ORDER BY t_prodcode")
            return [row[0] for row in cur.fetchall()]
    finally:
        if conn: conn.close()


# ==============================================================================
# UI LOGIC (PyQt6 Classes)
# ==============================================================================

class QuotationWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QUOTATION RECORDS")
        self.setGeometry(100, 100, 1070, 605)
        self.current_q_num_for_edit = None

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.records_page = QWidget()
        self.entry_page = QWidget()
        self.tabs.addTab(self.records_page, "QUOTATION RECORD")
        self.tabs.addTab(self.entry_page, "QUOTATION ENTRY")

        self._create_records_tab()
        self._create_entry_tab()

        self.statusBar().showMessage("Ready")
        self.new_transaction()
        self.refresh_records()
        self.tabs.setCurrentWidget(self.records_page)

    def _create_records_tab(self):
        layout = QVBoxLayout(self.records_page)
        top_layout = QHBoxLayout()
        self.txt_display = QLineEdit();
        self.txt_display.setReadOnly(True);
        self.txt_display.setFont(QFont("Tahoma", 16, QFont.Weight.Bold))
        self.records_search_input = QLineEdit();
        search_btn = QPushButton("SEARCH")
        top_layout.addWidget(QLabel("Quotation No.:"));
        top_layout.addWidget(self.txt_display)
        top_layout.addStretch();
        top_layout.addWidget(QLabel("Search:"));
        top_layout.addWidget(self.records_search_input)
        top_layout.addWidget(search_btn);
        layout.addLayout(top_layout)

        self.records_grid = QTableWidget();
        self.records_grid.setColumnCount(7)
        self.records_grid.setHorizontalHeaderLabels(
            ["QT No.", "Date", "Customer", "Product", "SRP", "Remarks", "Notes"])
        self.records_grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.records_grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.records_grid.itemSelectionChanged.connect(self.update_details_from_selection)
        layout.addWidget(self.records_grid)

        details_box = QGroupBox("Details for Selected Quotation");
        details_layout = QFormLayout(details_box)
        self.lbl_qno = QLabel();
        self.lbl_qdate = QLabel();
        self.lbl_customer = QLabel();
        self.lbl_prodcode = QLabel()
        self.lbl_color = QLabel();
        self.lbl_price = QLabel();
        self.lbl_remarks = QLabel();
        self.lbl_note1 = QLabel();
        self.lbl_prepared = QLabel()
        self.lbl_void_status = QLabel();
        self.lbl_void_status.setStyleSheet("color: red; font-size: 20pt; font-weight: bold;")
        details_layout.addRow("Quotation No:", self.lbl_qno);
        details_layout.addRow("Date:", self.lbl_qdate);
        details_layout.addRow("Customer:", self.lbl_customer)
        details_layout.addRow("Prepared By:", self.lbl_prepared);
        details_layout.addRow("Product Code:", self.lbl_prodcode);
        details_layout.addRow("Color:", self.lbl_color)
        details_layout.addRow("Price:", self.lbl_price);
        details_layout.addRow("Remarks:", self.lbl_remarks);
        details_layout.addRow("Notes:", self.lbl_note1)
        details_layout.addRow(self.lbl_void_status);
        layout.addWidget(details_box)

        bottom_layout = QHBoxLayout();
        export_box = QGroupBox("Export to Excel");
        export_layout = QFormLayout(export_box)
        self.date_from = QDateEdit(QDate.currentDate());
        self.date_to = QDateEdit(QDate.currentDate());
        export_btn = QPushButton("EXPORT")
        export_layout.addRow("Date From:", self.date_from);
        export_layout.addRow("Date To:", self.date_to);
        export_layout.addRow(export_btn);
        bottom_layout.addWidget(export_box)
        update_btn = QPushButton("UPDATE");
        clear_btn = QPushButton("CLEAR");
        close_btn = QPushButton("CLOSE")
        bottom_layout.addStretch();
        bottom_layout.addWidget(update_btn);
        bottom_layout.addWidget(clear_btn);
        bottom_layout.addWidget(close_btn)
        layout.addLayout(bottom_layout)

        search_btn.clicked.connect(self.refresh_records);
        update_btn.clicked.connect(self.load_for_update)
        clear_btn.clicked.connect(self.clear_details);
        close_btn.clicked.connect(self.close)
        export_btn.clicked.connect(self.export_to_excel)

    def _create_entry_tab(self):
        layout = QGridLayout(self.entry_page)

        header_box = QGroupBox("Quotation Header");
        header_layout = QFormLayout(header_box)
        self.txt_customer_entry = QComboBox();
        self.txt_customer_entry.setEditable(True);
        self.txt_customer_entry.addItems(get_all_customer_names())
        self.txt_add1_entry = QLineEdit();
        self.txt_add2_entry = QLineEdit();
        self.txt_tel_entry = QLineEdit()
        self.txt_fax_entry = QLineEdit();
        self.txt_terms_entry = QLineEdit();
        self.txt_attention_entry = QLineEdit()
        self.txt_qnum_entry = QLineEdit();
        self.txt_qdate_entry = QDateEdit(QDate.currentDate())
        self.txt_preparedby_entry = QLineEdit()

        header_layout.addRow("Customer:", self.txt_customer_entry);
        header_layout.addRow("Address 1:", self.txt_add1_entry)
        header_layout.addRow("Address 2:", self.txt_add2_entry);
        header_layout.addRow("Telephone:", self.txt_tel_entry)
        header_layout.addRow("Fax:", self.txt_fax_entry);
        header_layout.addRow("Terms:", self.txt_terms_entry)
        header_layout.addRow("Attention:", self.txt_attention_entry);
        header_layout.addRow("Quotation No:", self.txt_qnum_entry)
        header_layout.addRow("Date:", self.txt_qdate_entry);
        header_layout.addRow("Prepared By:", self.txt_preparedby_entry)

        header_layout.addRow(QLabel("--- Item Details ---"));
        item_layout = QHBoxLayout()
        self.txt_prodcode_entry = QComboBox();
        self.txt_prodcode_entry.setEditable(True)
        new_prod_btn = QPushButton("...");
        new_prod_btn.setFixedWidth(30)
        item_layout.addWidget(self.txt_prodcode_entry);
        item_layout.addWidget(new_prod_btn)
        header_layout.addRow("Product Code:", item_layout)
        self.txt_prodcolor_entry = QLineEdit();
        self.txt_price_entry = QLineEdit("0.00");
        self.txt_note1_entry = QLineEdit()
        header_layout.addRow("Color:", self.txt_prodcolor_entry);
        header_layout.addRow("Price/kg:", self.txt_price_entry);
        header_layout.addRow("Remarks:", self.txt_note1_entry)

        self.txt_note2_entry = QTextEdit();
        header_layout.addRow("Notes:", self.txt_note2_entry)
        layout.addWidget(header_box, 0, 0)

        right_layout = QVBoxLayout()
        self.entry_items_grid = QTableWidget();
        self.entry_items_grid.setColumnCount(4)
        self.entry_items_grid.setHorizontalHeaderLabels(["Product Code", "Color", "SRP", "Remarks"])
        self.entry_items_grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.entry_items_grid.itemDoubleClicked.connect(self.load_item_from_grid)
        right_layout.addWidget(self.entry_items_grid)

        button_layout = QHBoxLayout();
        add_btn = QPushButton("APPEND");
        remove_btn = QPushButton("REMOVE")
        save_btn = QPushButton("SAVE");
        new_btn = QPushButton("NEW");
        void_btn = QPushButton("VOID");
        print_btn = QPushButton("PRINT")
        button_layout.addWidget(add_btn);
        button_layout.addWidget(remove_btn);
        button_layout.addStretch()
        button_layout.addWidget(save_btn);
        button_layout.addWidget(new_btn);
        button_layout.addWidget(print_btn);
        button_layout.addWidget(void_btn)
        right_layout.addLayout(button_layout);
        layout.addLayout(right_layout, 0, 1)

        self.txt_customer_entry.currentTextChanged.connect(self.on_customer_change_entry)
        new_prod_btn.clicked.connect(self.open_new_product_dialog)
        add_btn.clicked.connect(self.add_item_to_entry_grid);
        remove_btn.clicked.connect(self.remove_item_from_entry_grid)
        save_btn.clicked.connect(self.save_quotation);
        new_btn.clicked.connect(self.new_transaction);
        void_btn.clicked.connect(self.void_quotation)

    def new_transaction(self):
        self.current_q_num_for_edit = None
        for w in [self.txt_customer_entry, self.txt_add1_entry, self.txt_add2_entry, self.txt_tel_entry,
                  self.txt_fax_entry, self.txt_terms_entry, self.txt_attention_entry, self.txt_preparedby_entry,
                  self.txt_prodcode_entry, self.txt_prodcolor_entry, self.txt_note1_entry]: w.clear()
        self.txt_note2_entry.clear();
        self.txt_price_entry.setText("0.00");
        self.entry_items_grid.setRowCount(0)
        self.txt_qnum_entry.setText(str(get_next_quotation_number()));
        self.txt_qdate_entry.setDate(QDate.currentDate())
        self.txt_customer_entry.setFocus()

    def on_customer_change_entry(self, name):
        if not name: return
        details = get_customer_details_for_invoice(name)
        if details:
            self.txt_add1_entry.setText(details.get('t_add1', ''));
            self.txt_add2_entry.setText(details.get('t_add2', ''))
            self.txt_tel_entry.setText(details.get('t_tel', ''));
            self.txt_fax_entry.setText(details.get('t_fax', ''))
            self.txt_terms_entry.setText(details.get('t_terms', ''))

    def open_new_product_dialog(self):
        dialog = NewProductDialog(self)
        if dialog.exec(): self.refresh_product_codes()

    def refresh_product_codes(self):
        self.txt_prodcode_entry.clear()
        self.txt_prodcode_entry.addItems(get_all_prod_codes())

    def add_item_to_entry_grid(self):
        prod_code = self.txt_prodcode_entry.currentText()
        if not prod_code: QMessageBox.warning(self, "Input Error", "Product Code is required."); return

        row = self.entry_items_grid.rowCount();
        self.entry_items_grid.insertRow(row)
        self.entry_items_grid.setItem(row, 0, QTableWidgetItem(prod_code))
        self.entry_items_grid.setItem(row, 1, QTableWidgetItem(self.txt_prodcolor_entry.text()))
        self.entry_items_grid.setItem(row, 2, QTableWidgetItem(self.txt_price_entry.text()))
        self.entry_items_grid.setItem(row, 3, QTableWidgetItem(self.txt_note1_entry.text()))
        self.txt_prodcode_entry.setCurrentIndex(-1);
        self.txt_prodcolor_entry.clear();
        self.txt_price_entry.setText("0.00");
        self.txt_note1_entry.clear();
        self.txt_prodcode_entry.setFocus()

    def remove_item_from_entry_grid(self):
        row = self.entry_items_grid.currentRow()
        if row >= 0: self.entry_items_grid.removeRow(row)

    def load_item_from_grid(self, item):
        row = item.row()
        self.txt_prodcode_entry.setCurrentText(self.entry_items_grid.item(row, 0).text())
        self.txt_prodcolor_entry.setText(self.entry_items_grid.item(row, 1).text())
        self.txt_price_entry.setText(self.entry_items_grid.item(row, 2).text())
        self.txt_note1_entry.setText(self.entry_items_grid.item(row, 3).text())

    def save_quotation(self):
        if not self.txt_customer_entry.currentText() or not self.txt_preparedby_entry.text():
            QMessageBox.warning(self, "Missing Info", "Customer and Prepared By are required.");
            return
        if self.entry_items_grid.rowCount() == 0:
            QMessageBox.warning(self, "No Items", "Cannot save a quotation with no items.");
            return

        header = {'t_qnum': int(self.txt_qnum_entry.text()), 't_qdate': self.txt_qdate_entry.date().toPyDate(),
                  't_customer': self.txt_customer_entry.currentText(), 't_add1': self.txt_add1_entry.text(),
                  't_add2': self.txt_add2_entry.text(), 't_tel': self.txt_tel_entry.text(),
                  't_fax': self.txt_fax_entry.text(), 't_attention': self.txt_attention_entry.text(),
                  't_terms': self.txt_terms_entry.text(), 't_note': self.txt_note2_entry.toPlainText(),
                  't_prepared': self.txt_preparedby_entry.text(), 't_cancel': False, 't_deleted': False}
        items = []
        for row in range(self.entry_items_grid.rowCount()):
            # seq, prodcode, prodcolor, unitprice, remarks, cancel, deleted
            items.append((row + 1, self.entry_items_grid.item(row, 0).text(), self.entry_items_grid.item(row, 1).text(),
                          Decimal(self.entry_items_grid.item(row, 2).text()), self.entry_items_grid.item(row, 3).text(),
                          False, False))

        if save_quotation_transaction(header, items, is_update=(self.current_q_num_for_edit is not None)):
            QMessageBox.information(self, "Success", "Quotation saved.");
            self.refresh_records();
            self.new_transaction()

    def void_quotation(self):
        if self.current_q_num_for_edit is None:
            QMessageBox.warning(self, "No Quotation", "Please load a quotation to void it.");
            return
        if QMessageBox.question(self, "Confirm Void",
                                f"Void Quotation #{self.current_q_num_for_edit}?") == QMessageBox.StandardButton.Yes:
            if void_quotation(self.current_q_num_for_edit):
                QMessageBox.information(self, "Success", "Quotation voided.");
                self.refresh_records();
                self.new_transaction()

    def load_for_update(self):
        rows = self.records_grid.selectionModel().selectedRows()
        if not rows: QMessageBox.warning(self, "No Selection", "Please select a quotation to update."); return
        q_num = int(self.records_grid.item(rows[0].row(), 0).text())
        header, items = get_full_quotation_details(q_num)
        if not header: QMessageBox.critical(self, "Error", "Could not load quotation."); return
        if header.get('t_cancel'): QMessageBox.information(self, "Cancelled",
                                                           "This quotation is cancelled and cannot be edited."); return

        self.new_transaction();
        self.current_q_num_for_edit = q_num
        self.txt_qnum_entry.setText(str(header.get('t_qnum')));
        self.txt_qdate_entry.setDate(QDate.fromString(str(header.get('t_qdate')), "yyyy-MM-dd"));
        self.txt_customer_entry.setCurrentText(header.get('t_customer'));
        self.txt_attention_entry.setText(header.get('t_attention'));
        self.txt_note2_entry.setText(header.get('t_note'));
        self.txt_preparedby_entry.setText(header.get('t_prepared'))
        for item in items:
            row = self.entry_items_grid.rowCount();
            self.entry_items_grid.insertRow(row);
            self.entry_items_grid.setItem(row, 0, QTableWidgetItem(item.get('t_prodcode')));
            self.entry_items_grid.setItem(row, 1, QTableWidgetItem(item.get('t_prodcolor')));
            self.entry_items_grid.setItem(row, 2, QTableWidgetItem(str(item.get('t_unitprice'))));
            self.entry_items_grid.setItem(row, 3, QTableWidgetItem(item.get('t_remarks')))
        self.tabs.setCurrentWidget(self.entry_page)

    def refresh_records(self):
        self.records_grid.setRowCount(0)
        search_term = self.records_search_input.text().strip()
        records = get_quotation_records(search_term)
        if not records:
            return

        self.records_grid.setRowCount(len(records))
        for r, rec in enumerate(records):
            is_cancelled = rec[8]
            items_to_add = [
                str(rec[0]), str(rec[1]), rec[2], rec[3],
                f"{rec[4]:,.2f}" if rec[4] else "0.00", rec[5], rec[6]
            ]
            for c, value in enumerate(items_to_add):
                item = QTableWidgetItem(value)
                if is_cancelled:
                    item.setBackground(QColor("pink"))
                self.records_grid.setItem(r, c, item)
        self.records_grid.resizeColumnsToContents()

    def update_details_from_selection(self):
        rows = self.records_grid.selectionModel().selectedRows()
        if not rows: return
        row_data = [self.records_grid.item(rows[0].row(), c).text() for c in range(self.records_grid.columnCount())]
        q_num = int(row_data[0])
        header, _ = get_full_quotation_details(q_num)
        self.txt_display.setText(row_data[0]);
        self.lbl_qno.setText(row_data[0]);
        self.lbl_qdate.setText(row_data[1]);
        self.lbl_customer.setText(row_data[2]);
        self.lbl_prodcode.setText(row_data[3]);
        self.lbl_price.setText(row_data[4]);
        self.lbl_remarks.setText(row_data[5]);
        self.lbl_note1.setText(row_data[6])
        if header: self.lbl_prepared.setText(header.get('t_prepared', '')); self.lbl_void_status.setVisible(
            header.get('t_cancel', False)); self.lbl_void_status.setText("CANCELLED" if header.get('t_cancel') else "")

    def clear_details(self):
        self.records_grid.clearSelection();
        self.txt_display.clear()
        for w in [self.lbl_qno, self.lbl_qdate, self.lbl_customer, self.lbl_prodcode, self.lbl_color, self.lbl_price,
                  self.lbl_remarks, self.lbl_note1, self.lbl_prepared]: w.clear()
        self.lbl_void_status.setVisible(False)

    def export_to_excel(self):
        if not OPENPYXL_AVAILABLE: QMessageBox.critical(self, "Missing Library",
                                                        "'openpyxl' is required for Excel export."); return
        data = get_data_for_export(self.date_from.date().toPyDate(), self.date_to.date().toPyDate())
        if not data: QMessageBox.information(self, "No Data", "No records found for the selected date range."); return
        from PyQt6.QtWidgets import QFileDialog;
        file_path, _ = QFileDialog.getSaveFileName(self, "Save Excel File", "", "Excel Files (*.xlsx)")
        if file_path:
            wb = openpyxl.Workbook();
            ws = wb.active;
            ws.title = "Quotation Records"
            ws.append(['QUOTATION RECORD DATA']);
            ws.append([]);
            ws.append(['Q.No', 'Date', 'Customer', 'Product Code', 'Unit Price', 'Remarks'])
            for row in data: ws.append(list(row))
            try:
                wb.save(file_path); QMessageBox.information(self, "Success", f"Data exported to\n{file_path}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Could not save file:\n{e}")


class NewProductDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Product Code Entry")
        layout = QFormLayout(self)
        self.txt_prodcode = QLineEdit();
        self.txt_prodcolor = QLineEdit();
        self.txt_resin = QLineEdit()
        self.txt_cmno = QLineEdit();
        self.txt_matchedby = QLineEdit();
        self.txt_remarks = QTextEdit()
        layout.addRow("Product Code:", self.txt_prodcode);
        layout.addRow("Product Color:", self.txt_prodcolor)
        layout.addRow("Resin Used:", self.txt_resin);
        layout.addRow("CM No.:", self.txt_cmno)
        layout.addRow("Matched By:", self.txt_matchedby);
        layout.addRow("Remarks:", self.txt_remarks)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def accept(self):
        prod_code = self.txt_prodcode.text().strip().upper()
        if not prod_code: QMessageBox.warning(self, "Input Error", "Product Code cannot be empty."); return

        prod_type = "DC" if "-" in prod_code[2:3] else "MB";
        year_str = str(datetime.now().year)[-2:];
        prod_prefix = prod_code[:2]

        conn = get_connection()
        if not conn: return
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM tbl_prodlisting;");
                count = cur.fetchone()[0] + 1
                seq_str = str(count).zfill(3);
                prod_id = f"{prod_type}{year_str}{prod_prefix}{seq_str}"

                cur.execute(
                    "INSERT INTO tbl_prodlisting (t_prodid, t_prodcode, t_prodcolor, t_resin, t_cmaid, t_matchedby, t_remarks) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (t_prodcode) DO NOTHING;",
                    (prod_id, prod_code, self.txt_prodcolor.text(), self.txt_resin.text(), self.txt_cmno.text(),
                     self.txt_matchedby.text(), self.txt_remarks.toPlainText()))
                if cur.rowcount == 0: QMessageBox.warning(self, "Duplicate",
                                                          f"Product code '{prod_code}' already exists."); return
                conn.commit()
                QMessageBox.information(self, "Success", f"Product '{prod_code}' added.")
                super().accept()
        except psycopg.Error as e:
            conn.rollback();
            show_db_error(e, self)
        finally:
            if conn: conn.close()


# ==============================================================================
# MAIN EXECUTION
# ==============================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    initialize_database()
    window = QuotationWindow()
    window.show()
    sys.exit(app.exec())
    sys.exit(app.exec())