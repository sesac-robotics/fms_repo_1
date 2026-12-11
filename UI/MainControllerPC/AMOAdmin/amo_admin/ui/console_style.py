"""FMS-only theme shared by the signed-in dashboard and the simulator."""

CONSOLE_STYLE = """
QWidget#console { background: #f2f5f9; }
QLabel, QCheckBox { color: #1c3249; font-size: 14px; }
QLabel#title { color: #122e46; font-size: 21px; font-weight: 700; }
QLabel#sectionTitle { color: #122e46; font-size: 17px; font-weight: 700; padding: 5px 0; }
QLabel#muted { color: #5b7287; font-size: 13px; }
QLabel#offline { background: #ffe9e5; color: #9e2e23; padding: 10px; border-radius: 6px; }
QScrollArea, QScrollArea > QWidget > QWidget, QSplitter { background: transparent; border: none; }
QSplitter::handle { background: transparent; height: 13px; }
QFrame#mapBox { background: white; border: 1px solid #dce5ee; border-radius: 12px; }
QGraphicsView { border: none; background: #f7f9fb; }
QTableWidget, QListWidget, QTabWidget::pane {
    color: #17344f; background: white; alternate-background-color: #f5f8fc;
    border: 1px solid #dce5ee; border-radius: 8px; font-size: 14px;
    selection-background-color: #d8ebfb; selection-color: #124477;
}
QHeaderView, QHeaderView::section {
    color: #405b73; background: #e6eef5; border: none; font-weight: 600; padding: 6px 1px;
}
QHeaderView { padding: 0; }
QTabBar::tab, QPushButton {
    background: white; color: #213f5d; padding: 8px 10px;
    border-radius: 6px; border: 1px solid #d6e0ea;
}
QTabBar::tab { margin: 0 4px 5px 0; padding: 9px 17px; }
QTabBar::tab:selected, QPushButton:hover { background: #175a97; color: white; }
QPushButton:disabled { background: #e8edf2; color: #708395; }
QPushButton#vehicleCard { background: white; border: 1px solid #d6e0ea; border-radius: 10px; }
QPushButton#vehicleCard:hover, QPushButton#vehicleCard:focus {
    background: #edf6ff; border: 2px solid #2474bb;
}
QLabel#vehicleNumber { color: #132f4a; font-size: 16px; font-weight: 700; }
QFrame#rail { background: #112e45; }
QFrame#rail QLabel { color: #adc2d2; font-size: 13px; }
QFrame#rail QLabel#brand { color: white; font-size: 23px; font-weight: 800; letter-spacing: 1px; }
QFrame#rail QPushButton {
    background: transparent; border: none; color: #d4e0ec; padding: 15px 4px;
    font-size: 14px; font-weight: 600; border-radius: 8px;
}
QFrame#rail QPushButton:hover { background: #25475f; }
QFrame#rail QPushButton:checked { background: #226ba7; color: white; }
QCheckBox::indicator { background: white; border: 1px solid #829bb1; border-radius: 3px; }
QCheckBox::indicator:checked { background: #146ac0; border: 1px solid #1161ac; }
"""
