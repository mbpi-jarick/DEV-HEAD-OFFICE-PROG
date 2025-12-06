import sys
import psycopg
import psycopg.rows
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QGroupBox, QFormLayout, QMessageBox, QDialog, QDialogButtonBox,
    QCheckBox, QComboBox, QTextEdit, QHeaderView, QSpacerItem, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSlot, QSize
from PyQt6.QtGui import QFont, QIcon

# ==============================================================================
# NEW "WHITE & CLEAN" UI STYLESHEET
# ==============================================================================
STYLESHEET_WHITE_CLEAN = """
/* === Global === */
QWidget {
    font-family: 'Segoe UI', 'Helvetica Neue', 'Arial', sans-serif;
    font-size: 11pt;
    background-color: #f8f9fa; /* Very light grey background */
    color: #212529;
}
QMainWindow {
    background-color: #ffffff; /* Main window canvas is pure white */
}

/* === GroupBox (used for forms) === */
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #dee2e6;
    border-radius: 8px;
    margin-top: 1em;
    padding: 15px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 10px;
    margin-left: 10px;
    background-color: #ffffff;
    font-size: 14pt;
    font-weight: bold;
    color: #007bff;
}

/* === Input Fields === */
QLineEdit, QComboBox, QTextEdit {
    background-color: #ffffff;
    border: 1px solid #ced4da;
    border-radius: 4px;
    padding: 8px;
    color: #495057;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border-color: #80bdff;
    outline: 0;
}
QLineEdit[readOnly="true"] {
    background-color: #e9ecef;
}

/* === Buttons === */
QPushButton {
    background-color: transparent;
    border: 1px solid #007bff;
    color: #007bff;
    border-radius: 4px;
    padding: 8px 16px;
    font-weight: bold;
    text-align: center;
}
QPushButton:hover {
    background-color: #007bff;
    color: white;
}
QPushButton:pressed {
    background-color: #0056b3;
    border-color: #0056b3;
}
QPushButton#delete_button {
    border-color: #dc3545;
    color: #dc3545;
}
QPushButton#delete_button:hover {
    background-color: #dc3545;
    color: white;
}
QPushButton#clear_button {
    border-color: #6c757d;
    color: #6c757d;
}
QPushButton#clear_button:hover {
    background-color: #6c757d;
    color: white;
}

/* === Table === */
QTableWidget {
    background-color: #ffffff;
    border: 1px solid #dee2e6;
    gridline-color: #f1f3f5;
    selection-background-color: #bde0fe; /* Light blue selection */
    selection-color: #000000;
}
QHeaderView::section {
    background-color: #f8f9fa;
    padding: 8px;
    border: none;
    border-bottom: 2px solid #dee2e6;
    font-weight: bold;
    color: #495057;
}
QTableWidget::item {
    padding: 8px;
    border-bottom: 1px solid #f1f3f5; /* Faint horizontal lines */
}
QTableWidget::item:alternate {
    background-color: #f8f9fa; /* Zebra striping */
}
QTableWidget::item:hover {
    background-color: #e9ecef; /* Subtle hover for the whole row */
}

/* === Other Widgets === */
QStatusBar {
    background-color: #e9ecef;
    color: #495057;
}
QMessageBox {
    background-color: #ffffff;
}
"""

# ==============================================================================
# DATABASE LOGIC (Unchanged)
# ==============================================================================

# --- Database Connection Parameters ---
DB_CONFIG = {
    'host': '192.168.1.13',
    'dbname': 'devtimog',
    'user': 'postgres',
    'password': 'mbpi',
    'port': 5432
}


def show_db_error(e):
    """Displays a standardized database error message box."""
    msg_box = QMessageBox()
    msg_box.setIcon(QMessageBox.Icon.Critical)
    msg_box.setText("Database Connection Error")
    msg_box.setInformativeText(
        f"Could not connect to the database.\nPlease check connection settings and network.\n\nError: {e}")
    msg_box.setWindowTitle("Error")
    msg_box.exec()


def get_connection():
    """Establishes a connection to the PostgreSQL database."""
    try:
        conn = psycopg.connect(**DB_CONFIG)
        return conn
    except psycopg.OperationalError as e:
        show_db_error(e)
        return None


def initialize_database():
    """
    Checks for the existence of required tables and creates them if they are missing.
    This function should be called once when the application starts.
    """
    conn = get_connection()
    if not conn:
        sys.exit(1)

    create_statements = [
        # ... (SQL statements are unchanged) ...
        """
        CREATE TABLE IF NOT EXISTS tbl_customer01 (
            t_custid INTEGER PRIMARY KEY, t_customer VARCHAR(255) NOT NULL, t_add1 TEXT, t_add2 TEXT,
            t_tel VARCHAR(100), t_fax VARCHAR(100), t_pres VARCHAR(255), t_gm VARCHAR(255),
            t_po VARCHAR(255), t_qc VARCHAR(255), t_pd VARCHAR(255), t_others TEXT,
            t_bstyle VARCHAR(255), t_taxable BOOLEAN DEFAULT FALSE, t_zero BOOLEAN DEFAULT FALSE,
            t_exempt BOOLEAN DEFAULT FALSE, t_tin VARCHAR(100), t_terms VARCHAR(100),
            t_note TEXT, t_agent VARCHAR(255), t_process VARCHAR(255)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS tbl_customer02 (
            id SERIAL PRIMARY KEY, t_custid INTEGER REFERENCES tbl_customer01(t_custid) ON DELETE CASCADE,
            t_injection BOOLEAN DEFAULT FALSE, t_blow BOOLEAN DEFAULT FALSE, t_film BOOLEAN DEFAULT FALSE,
            t_pipes BOOLEAN DEFAULT FALSE, t_others TEXT, t_product TEXT, t_dc BOOLEAN DEFAULT FALSE,
            t_mb BOOLEAN DEFAULT FALSE, t_cp BOOLEAN DEFAULT FALSE, t_qtypermo VARCHAR(100), t_compet TEXT
        );
        """,
        "CREATE TABLE IF NOT EXISTS tbl_agent (id SERIAL PRIMARY KEY, t_name VARCHAR(255) UNIQUE NOT NULL);",
        "CREATE TABLE IF NOT EXISTS tbl_terms (id SERIAL PRIMARY KEY, t_terms VARCHAR(100) UNIQUE NOT NULL);"
    ]

    try:
        with conn.cursor() as cur:
            for statement in create_statements:
                cur.execute(statement)
            conn.commit()
            print("Database initialized successfully. Tables are ready.")
    except psycopg.Error as e:
        show_db_error(e)
    finally:
        if conn:
            conn.close()


def get_next_customer_id():
    conn = get_connection()
    if not conn: return 1
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(t_custid) FROM tbl_customer01;")
            max_id = cur.fetchone()[0]
            return (max_id or 0) + 1
    finally:
        if conn: conn.close()


def get_all_customers(search_term=None):
    conn = get_connection()
    if not conn: return []
    try:
        with conn.cursor() as cur:
            sql = "SELECT t_custid, t_customer, t_add1, t_add2, t_tel, t_fax FROM tbl_customer01"
            params = []
            if search_term:
                sql += " WHERE t_customer ILIKE %s OR t_note ILIKE %s OR t_agent ILIKE %s"
                search_pattern = f"%{search_term}%"
                params = [search_pattern, search_pattern, search_pattern]
            sql += " ORDER BY t_customer;"
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        if conn: conn.close()


def get_customer_details(customer_id):
    conn = get_connection()
    if not conn: return None
    sql = "SELECT c1.*, c2.t_product, c2.t_qtypermo, c2.t_compet FROM tbl_customer01 c1 LEFT JOIN tbl_customer02 c2 ON c1.t_custid = c2.t_custid WHERE c1.t_custid = %s;"
    try:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(sql, [customer_id])
            return cur.fetchone()
    finally:
        if conn: conn.close()


def get_combo_data(table_name, column_name):
    conn = get_connection()
    if not conn: return []
    try:
        with conn.cursor() as cur:
            from psycopg import sql
            query = sql.SQL("SELECT {col} FROM {tbl} ORDER BY {col};").format(col=sql.Identifier(column_name),
                                                                              tbl=sql.Identifier(table_name))
            cur.execute(query)
            return [item[0] for item in cur.fetchall()]
    finally:
        if conn: conn.close()


def save_customer_data(data, is_update=False):
    # ... (function is unchanged) ...
    conn = get_connection()
    if not conn: return False
    data_c1 = {k: data[k] for k in
               ['t_custid', 't_customer', 't_add1', 't_add2', 't_tel', 't_fax', 't_pres', 't_gm', 't_po', 't_qc',
                't_pd', 't_others', 't_bstyle', 't_taxable', 't_zero', 't_exempt', 't_tin', 't_terms', 't_note',
                't_agent', 't_process'] if k in data}
    data_c2 = {k: data[k] for k in ['t_custid', 't_product', 't_qtypermo', 't_compet'] if k in data}
    try:
        with conn.cursor() as cur:
            if is_update:
                cols1 = ", ".join([f"{k} = %s" for k in data_c1 if k != 't_custid'])
                vals1 = [data_c1[k] for k in data_c1 if k != 't_custid'] + [data_c1['t_custid']]
                cur.execute(f"UPDATE tbl_customer01 SET {cols1} WHERE t_custid = %s;", vals1)
                cur.execute("SELECT 1 FROM tbl_customer02 WHERE t_custid = %s;", [data_c2['t_custid']])
                if cur.fetchone():
                    cols2 = ", ".join([f"{k} = %s" for k in data_c2 if k != 't_custid'])
                    vals2 = [data_c2[k] for k in data_c2 if k != 't_custid'] + [data_c2['t_custid']]
                    cur.execute(f"UPDATE tbl_customer02 SET {cols2} WHERE t_custid = %s;", vals2)
                else:
                    cols2 = ", ".join(data_c2.keys())
                    placeholders2 = ", ".join(["%s"] * len(data_c2))
                    cur.execute(f"INSERT INTO tbl_customer02 ({cols2}) VALUES ({placeholders2});",
                                list(data_c2.values()))
            else:
                cols1 = ", ".join(data_c1.keys())
                placeholders1 = ", ".join(["%s"] * len(data_c1))
                cur.execute(f"INSERT INTO tbl_customer01 ({cols1}) VALUES ({placeholders1});", list(data_c1.values()))
                cols2 = ", ".join(data_c2.keys())
                placeholders2 = ", ".join(["%s"] * len(data_c2))
                cur.execute(f"INSERT INTO tbl_customer02 ({cols2}) VALUES ({placeholders2});", list(data_c2.values()))
            conn.commit()
            return True
    except psycopg.Error as e:
        conn.rollback();
        QMessageBox.critical(None, "Save Error", f"An error occurred while saving:\n{e}");
        return False
    finally:
        if conn: conn.close()


def delete_customer(customer_id):
    conn = get_connection()
    if not conn: return False
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tbl_customer01 WHERE t_custid = %s;", [customer_id])
            conn.commit()
            return True
    except psycopg.Error as e:
        conn.rollback();
        QMessageBox.critical(None, "Delete Error", f"An error occurred while deleting:\n{e}");
        return False
    finally:
        if conn: conn.close()


# ==============================================================================
# UI LOGIC (QT Classes) - REDESIGNED FOR "WHITE & CLEAN" UI
# ==============================================================================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.current_customer_id = None
        self.setWindowTitle("Customer Records Management")
        self.setGeometry(100, 100, 1200, 800)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(20)

        self._create_top_bar(main_layout)
        self._create_customer_grid(main_layout)
        self._create_details_panel(main_layout)
        self._create_button_panel(main_layout)

        self.statusBar().showMessage("Ready")
        self.populate_customer_table()

    def _create_top_bar(self, parent_layout):
        top_bar_layout = QHBoxLayout()
        top_bar_layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by Customer, Note, or Agent...")
        self.search_input.returnPressed.connect(self.search_customers)

        search_button = QPushButton("Search")
        search_button.setIcon(QIcon.fromTheme("edit-find"))  # Fallback: '🔍'
        search_button.clicked.connect(self.search_customers)

        top_bar_layout.addWidget(QLabel("<b>Find Customer:</b>"))
        top_bar_layout.addWidget(self.search_input)
        top_bar_layout.addWidget(search_button)
        parent_layout.addLayout(top_bar_layout)

    def _create_customer_grid(self, parent_layout):
        grid_box = QGroupBox("Customer List")
        grid_layout = QVBoxLayout(grid_box)

        self.customer_table = QTableWidget()
        self.customer_table.setColumnCount(6)
        self.customer_table.setHorizontalHeaderLabels(["ID", "CUSTOMER", "ADDRESS (1)", "ADDRESS (2)", "PHONES", "FAX"])
        self.customer_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.customer_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.customer_table.verticalHeader().setVisible(False)
        self.customer_table.itemSelectionChanged.connect(self.update_details_from_selection)
        self.customer_table.setColumnHidden(0, True)
        self.customer_table.setSortingEnabled(True)
        self.customer_table.setShowGrid(False)  # Clean look
        self.customer_table.setAlternatingRowColors(True)  # Set in stylesheet

        header = self.customer_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        grid_layout.addWidget(self.customer_table)
        parent_layout.addWidget(grid_box)

    def _create_details_panel(self, parent_layout):
        details_box = QGroupBox("Customer Profile")
        details_main_layout = QVBoxLayout(details_box)

        self.lbl_display_name = QLabel("NO CUSTOMER SELECTED")
        self.lbl_display_name.setStyleSheet("font-size: 16pt; font-weight: bold; color: #333; padding-bottom: 10px;")
        details_main_layout.addWidget(self.lbl_display_name, alignment=Qt.AlignmentFlag.AlignCenter)

        details_grid = QGridLayout()
        details_grid.setSpacing(15)

        self.lbl_add1 = QLabel()
        self.lbl_tel = QLabel()
        self.lbl_bstyle = QLabel()
        self.lbl_terms = QLabel()
        self.lbl_add2 = QLabel()
        self.lbl_fax = QLabel()
        self.lbl_tin = QLabel()
        self.lbl_agent = QLabel()

        details_grid.addWidget(QLabel("<b>Address:</b>"), 0, 0, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_add1, 0, 1)
        details_grid.addWidget(QLabel("<b>Telephone:</b>"), 0, 2, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_tel, 0, 3)

        details_grid.addWidget(self.lbl_add2, 1, 1)  # Address line 2
        details_grid.addWidget(QLabel("<b>Fax:</b>"), 1, 2, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_fax, 1, 3)

        details_grid.addWidget(QLabel("<b>Business Style:</b>"), 2, 0, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_bstyle, 2, 1)
        details_grid.addWidget(QLabel("<b>Tax ID No.:</b>"), 2, 2, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_tin, 2, 3)

        details_grid.addWidget(QLabel("<b>Terms:</b>"), 3, 0, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_terms, 3, 1)
        details_grid.addWidget(QLabel("<b>Sales Agent:</b>"), 3, 2, alignment=Qt.AlignmentFlag.AlignRight)
        details_grid.addWidget(self.lbl_agent, 3, 3)

        details_grid.setColumnStretch(1, 1)
        details_grid.setColumnStretch(3, 1)

        details_main_layout.addLayout(details_grid)
        parent_layout.addWidget(details_box)

    def _create_button_panel(self, parent_layout):
        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)
        button_layout.addStretch()

        self.add_button = QPushButton("ADD NEW")
        self.add_button.setIcon(QIcon.fromTheme("list-add"))  # Fallback: '➕'
        self.edit_button = QPushButton("EDIT")
        self.edit_button.setIcon(QIcon.fromTheme("document-edit"))  # Fallback: '✏️'
        self.remove_button = QPushButton("REMOVE")
        self.remove_button.setIcon(QIcon.fromTheme("edit-delete"))  # Fallback: '🗑️'
        self.clear_button = QPushButton("CLEAR")
        self.clear_button.setIcon(QIcon.fromTheme("edit-clear"))  # Fallback: '✨'
        self.close_button = QPushButton("CLOSE")
        self.close_button.setIcon(QIcon.fromTheme("window-close"))  # Fallback: '🚪'

        self.remove_button.setObjectName("delete_button")
        self.clear_button.setObjectName("clear_button")

        self.add_button.setIconSize(QSize(16, 16))
        self.edit_button.setIconSize(QSize(16, 16))
        self.remove_button.setIconSize(QSize(16, 16))
        self.clear_button.setIconSize(QSize(16, 16))
        self.close_button.setIconSize(QSize(16, 16))

        self.add_button.clicked.connect(self.add_new_customer)
        self.edit_button.clicked.connect(self.edit_selected_customer)
        self.remove_button.clicked.connect(self.remove_selected_customer)
        self.clear_button.clicked.connect(self.clear_view)
        self.close_button.clicked.connect(self.close)

        button_layout.addWidget(self.add_button)
        button_layout.addWidget(self.edit_button)
        button_layout.addWidget(self.remove_button)
        button_layout.addWidget(self.clear_button)
        button_layout.addWidget(self.close_button)
        parent_layout.addLayout(button_layout)

    @pyqtSlot()
    def populate_customer_table(self, search_term=None):
        self.customer_table.setSortingEnabled(False)
        self.customer_table.setRowCount(0)
        customers = get_all_customers(search_term)

        if not customers:
            self.statusBar().showMessage("No records found.")
            return

        self.customer_table.setRowCount(len(customers))
        for row, record in enumerate(customers):
            id_item = QTableWidgetItem()
            id_item.setData(Qt.ItemDataRole.UserRole, record[0])
            id_item.setData(Qt.ItemDataRole.DisplayRole, str(record[0]))
            self.customer_table.setItem(row, 0, id_item)

            for col, value in enumerate(record[1:], 1):
                item = QTableWidgetItem(str(value))
                self.customer_table.setItem(row, col, item)

        self.customer_table.setColumnHidden(0, True)
        self.customer_table.setSortingEnabled(True)
        self.statusBar().showMessage(f"{len(customers)} record(s) loaded.")

    def clear_details_panel(self):
        self.lbl_display_name.setText("NO CUSTOMER SELECTED")
        for label in [self.lbl_add1, self.lbl_add2, self.lbl_tel, self.lbl_fax,
                      self.lbl_bstyle, self.lbl_tin, self.lbl_terms, self.lbl_agent]:
            label.clear()

    @pyqtSlot()
    def update_details_from_selection(self):
        selected_items = self.customer_table.selectedItems()
        if not selected_items:
            self.clear_details_panel()
            return

        row = selected_items[0].row()
        customer_id_item = self.customer_table.item(row, 0)
        if not customer_id_item: return

        customer_id = customer_id_item.data(Qt.ItemDataRole.UserRole)
        self.current_customer_id = customer_id
        details = get_customer_details(customer_id)

        if details:
            self.lbl_display_name.setText(str(details.get('t_customer', '')))
            self.lbl_add1.setText(details.get('t_add1', ''))
            self.lbl_add2.setText(details.get('t_add2', ''))
            self.lbl_tel.setText(details.get('t_tel', ''))
            self.lbl_fax.setText(details.get('t_fax', ''))
            self.lbl_bstyle.setText(details.get('t_bstyle', ''))
            self.lbl_tin.setText(details.get('t_tin', ''))
            self.lbl_terms.setText(details.get('t_terms', ''))
            self.lbl_agent.setText(details.get('t_agent', ''))

    # Other slots (search, clear, add, edit, remove) are functionally the same
    @pyqtSlot()
    def search_customers(self):
        self.populate_customer_table(self.search_input.text().strip())

    @pyqtSlot()
    def clear_view(self):
        self.customer_table.clearSelection();
        self.current_customer_id = None
        self.search_input.clear();
        self.clear_details_panel()
        self.populate_customer_table();
        self.statusBar().showMessage("View cleared.")

    @pyqtSlot()
    def add_new_customer(self):
        dialog = CustomerDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted: self.populate_customer_table(); self.statusBar().showMessage(
            "New customer added.")

    @pyqtSlot()
    def edit_selected_customer(self):
        if self.current_customer_id is None: QMessageBox.warning(self, "No Selection",
                                                                 "Please select a customer to edit."); return
        dialog = CustomerDialog(customer_id=self.current_customer_id, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted: self.populate_customer_table(); self.clear_view(); self.statusBar().showMessage(
            f"Customer updated.")

    @pyqtSlot()
    def remove_selected_customer(self):
        if self.current_customer_id is None: QMessageBox.warning(self, "No Selection",
                                                                 "Please select a customer to remove."); return
        reply = QMessageBox.question(self, "Confirm Deletion", f"Are you sure you want to remove this record?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes and delete_customer(
            self.current_customer_id): self.clear_view(); self.statusBar().showMessage("Record removed.")


class CustomerDialog(QDialog):
    def __init__(self, customer_id=None, parent=None):
        super().__init__(parent)
        self.customer_id = customer_id
        self.is_update = customer_id is not None

        self.setWindowTitle("Customer Entry" if not self.is_update else "Edit Customer")
        self.setMinimumSize(950, 700)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(20)

        grid_layout = QGridLayout()
        grid_layout.setSpacing(20)
        main_layout.addLayout(grid_layout)

        self._create_contact_info(grid_layout)
        self._create_bir_info(grid_layout)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        main_layout.addWidget(button_box, alignment=Qt.AlignmentFlag.AlignRight)

        if self.is_update:
            self._load_data()
        else:
            self.txt_uid.setText(str(get_next_customer_id()))

    def _create_contact_info(self, parent_layout):
        box = QGroupBox("Contact & Company Information")
        layout = QFormLayout(box)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        layout.setSpacing(10)

        self.txt_customer = QLineEdit()
        self.txt_add1 = QLineEdit()
        self.txt_add2 = QLineEdit()
        self.txt_tel = QLineEdit()
        self.txt_fax = QLineEdit()
        self.txt_pres = QLineEdit()
        self.txt_gm = QLineEdit()
        self.txt_po = QLineEdit()
        self.txt_qc = QLineEdit()
        self.txt_pdhead = QLineEdit()
        self.txt_cothers = QLineEdit()
        self.txt_pm = QLineEdit()
        self.txt_qty = QLineEdit()
        self.txt_comp = QLineEdit()
        self.combo_process = QComboBox()
        self.combo_process.addItems(
            ["", "Blow Moulding", "Blown Film Extrusion", "Compounding", "Compression Molding", "HDPE pipe",
             "Injection Molding", "Laminated Film Extrusion", "Mono filament", "Others", "PP rafia Extrusion",
             "PVC pipe", "Rotomolding", "Rubber", "Sheet Extrusion", "Thermoforming"])

        layout.addRow("Customer Name:", self.txt_customer)
        layout.addRow("Address 1:", self.txt_add1)
        layout.addRow("Address 2:", self.txt_add2)
        layout.addRow("Telephone:", self.txt_tel)
        layout.addRow("Fax:", self.txt_fax)
        layout.addRow("President:", self.txt_pres)
        layout.addRow("Gen. Manager:", self.txt_gm)
        layout.addRow("Purchasing Officer:", self.txt_po)
        layout.addRow("QC Head:", self.txt_qc)
        layout.addRow("Prod Dev't Head:", self.txt_pdhead)
        layout.addRow("Other Contacts:", self.txt_cothers)
        layout.addRow("Product MFD:", self.txt_pm)
        layout.addRow("Qty per Month:", self.txt_qty)
        layout.addRow("Competitors:", self.txt_comp)
        layout.addRow("Customer Process:", self.combo_process)
        parent_layout.addWidget(box, 0, 0)

    def _create_bir_info(self, parent_layout):
        box = QGroupBox("Tax & Sales Information")
        layout = QFormLayout(box)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        layout.setSpacing(10)

        self.txt_bstyle = QLineEdit()
        self.txt_tin = QLineEdit()
        self.txt_note = QTextEdit()
        self.txt_uid = QLineEdit()
        self.txt_uid.setReadOnly(True)

        tax_layout = QHBoxLayout()
        self.chk_tax = QCheckBox("Taxable")
        self.chk_zero = QCheckBox("Zero-Rated")
        self.chk_exempt = QCheckBox("Exempted")
        self.chk_tax.setChecked(True)
        tax_layout.addWidget(self.chk_tax)
        tax_layout.addWidget(self.chk_zero)
        tax_layout.addWidget(self.chk_exempt)
        tax_layout.addStretch()

        self.chk_tax.toggled.connect(lambda checked: self.on_tax_toggled(self.chk_tax, checked))
        self.chk_zero.toggled.connect(lambda checked: self.on_tax_toggled(self.chk_zero, checked))
        self.chk_exempt.toggled.connect(lambda checked: self.on_tax_toggled(self.chk_exempt, checked))

        self.combo_terms = QComboBox();
        self.combo_terms.addItem("");
        self.combo_terms.addItems(get_combo_data('tbl_terms', 't_terms'))
        self.combo_agent = QComboBox();
        self.combo_agent.addItem("");
        self.combo_agent.addItems(get_combo_data('tbl_agent', 't_name'))

        layout.addRow("Business Style:", self.txt_bstyle)
        layout.addRow("Tax Options:", tax_layout)
        layout.addRow("Tax ID No.:", self.txt_tin)
        layout.addRow("Terms:", self.combo_terms)
        layout.addRow("Sales Agent:", self.combo_agent)
        layout.addRow("Notes:", self.txt_note)
        layout.addRow("Control ID:", self.txt_uid)
        parent_layout.addWidget(box, 0, 1)

    # _load_data, _collect_data, accept, and on_tax_toggled are functionally the same
    def on_tax_toggled(self, toggled_checkbox, checked):
        if not checked:
            if not self.chk_tax.isChecked() and not self.chk_zero.isChecked() and not self.chk_exempt.isChecked(): toggled_checkbox.setChecked(
                True)
            return
        for chk in [self.chk_tax, self.chk_zero, self.chk_exempt]:
            if chk is not toggled_checkbox: chk.setChecked(False)

    def _load_data(self):
        data = get_customer_details(self.customer_id)
        if not data: QMessageBox.critical(self, "Error", "Could not load customer data."); self.reject(); return
        self.txt_uid.setText(str(data.get('t_custid', '')));
        self.txt_customer.setText(data.get('t_customer', ''))
        self.txt_add1.setText(data.get('t_add1', ''));
        self.txt_add2.setText(data.get('t_add2', ''))
        self.txt_tel.setText(data.get('t_tel', ''));
        self.txt_fax.setText(data.get('t_fax', ''))
        self.txt_pres.setText(data.get('t_pres', ''));
        self.txt_gm.setText(data.get('t_gm', ''))
        self.txt_po.setText(data.get('t_po', ''));
        self.txt_qc.setText(data.get('t_qc', ''))
        self.txt_pdhead.setText(data.get('t_pd', ''));
        self.txt_cothers.setText(data.get('t_others', ''))
        self.txt_bstyle.setText(data.get('t_bstyle', ''));
        self.txt_tin.setText(data.get('t_tin', ''))
        self.txt_note.setText(data.get('t_note', ''));
        self.chk_tax.setChecked(data.get('t_taxable', False))
        self.chk_zero.setChecked(data.get('t_zero', False));
        self.chk_exempt.setChecked(data.get('t_exempt', False))
        self.combo_terms.setCurrentText(data.get('t_terms', ''));
        self.combo_agent.setCurrentText(data.get('t_agent', ''))
        self.combo_process.setCurrentText(data.get('t_process', ''));
        self.txt_pm.setText(data.get('t_product', ''))
        self.txt_qty.setText(data.get('t_qtypermo', ''));
        self.txt_comp.setText(data.get('t_compet', ''))

    def _collect_data(self):
        return {'t_custid': int(self.txt_uid.text()), 't_customer': self.txt_customer.text().strip(),
                't_add1': self.txt_add1.text().strip(), 't_add2': self.txt_add2.text().strip(),
                't_tel': self.txt_tel.text().strip(), 't_fax': self.txt_fax.text().strip(),
                't_pres': self.txt_pres.text().strip(), 't_gm': self.txt_gm.text().strip(),
                't_po': self.txt_po.text().strip(), 't_qc': self.txt_qc.text().strip(),
                't_pd': self.txt_pdhead.text().strip(), 't_others': self.txt_cothers.text().strip(),
                't_bstyle': self.txt_bstyle.text().strip(), 't_taxable': self.chk_tax.isChecked(),
                't_zero': self.chk_zero.isChecked(), 't_exempt': self.chk_exempt.isChecked(),
                't_tin': self.txt_tin.text().strip(), 't_terms': self.combo_terms.currentText(),
                't_note': self.txt_note.toPlainText().strip(), 't_agent': self.combo_agent.currentText(),
                't_process': self.combo_process.currentText(), 't_product': self.txt_pm.text().strip(),
                't_qtypermo': self.txt_qty.text().strip(), 't_compet': self.txt_comp.text().strip()}

    def accept(self):
        if not self.txt_customer.text().strip(): QMessageBox.warning(self, "Validation Error",
                                                                     "Customer name cannot be empty."); self.txt_customer.setFocus(); return
        if save_customer_data(self._collect_data(), is_update=self.is_update): super().accept()


# --- Main Execution ---
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET_WHITE_CLEAN)
    initialize_database()
    main_win = MainWindow()
    main_win.show()
    sys.exit(app.exec())