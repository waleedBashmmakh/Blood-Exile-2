"""The window that says the app is running. It opens at the first start, when the app is started once more, and with a
click on the icon by the clock. Also here: how a second start finds the first one."""
import hashlib

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

STYLE = """
QWidget { background: #0c0c0e; color: #f1f1f3; font-family: 'Segoe UI'; font-size: 15px; }
QLabel#title { font-size: 23px; font-weight: 600; color: #ffffff; }
QLabel#key { background: #18181c; border: 1px solid #a51320; border-radius: 4px; padding: 4px 10px; font-weight: 600; color: #ffffff; }
QLabel#dim { color: #9d9da6; font-size: 14px; }
QLabel#note { color: #ff858d; }
QWidget#line { background: #a51320; }
QCheckBox { spacing: 10px; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #a51320; border-radius: 4px; background: #18181c; }
QCheckBox::indicator:hover { border-color: #e5283a; }
QCheckBox::indicator:checked { background: #e5283a; border-color: #ffffff; }
QPushButton { background: #6c121d; border: 1px solid #e5283a; border-radius: 4px; padding: 8px 26px; font-weight: 600; color: #ffffff; }
QPushButton:hover { background: #8a1725; }
"""


class Hello(QWidget):
    """state() -> (whether the game is there, words); keys() -> [(key, what it does)]; streams() -> whether viewers see the overlay in larger letters;
    runs() -> (whether the temple runs are shown, words)."""
    closed = Signal()
    streamed = Signal(bool)
    counted = Signal(bool)

    def __init__(self, version, icon, state, keys, streams=lambda: False, runs=lambda: (True, "")):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowCloseButtonHint)
        self.state, self.keys, self.streams, self.runs = state, keys, streams, runs
        self.setWindowTitle("Blood Exile 2")
        self.setWindowIcon(icon)
        self.setStyleSheet(STYLE)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 24)
        box.setSpacing(14)

        def label(name="", text=""):
            w = QLabel(text)
            w.setObjectName(name)
            w.setWordWrap(True)
            w.setFixedWidth(470)
            box.addWidget(w)
            return w

        def line():
            f = QWidget(self)
            f.setObjectName("line")
            f.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            f.setFixedHeight(1)
            box.addWidget(f)
        label("title", "Blood Exile 2 is running")
        self.game, self.note = label(), label("note")
        line()
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(9)
        self.grid.setColumnStretch(1, 1)
        box.addLayout(self.grid)
        line()
        self.count = QCheckBox("Blood core: show my temple runs beside the minimap")
        self.count.clicked.connect(lambda on: (self.counted.emit(on), self.tell()))
        box.addWidget(self.count)
        self.known = label("dim")
        self.stream = QCheckBox("I stream: show the overlay to my viewers, in larger letters")
        self.stream.clicked.connect(lambda on: self.streamed.emit(on))
        box.addWidget(self.stream)
        label("dim", "Share your whole screen for that (OBS: Display Capture, Discord: the entire screen). When only the game's window is shared, nobody sees an overlay.")
        line()
        label("dim", "The game must run in Windowed Fullscreen or Windowed.")
        label("dim", "This app has no window of its own. Its icon, a D in a red ring, sits by the clock; Windows may hide it behind the ^. "
                     "Right-click it for the options and Quit, click it to see this again.")
        ok = QPushButton("OK")
        ok.clicked.connect(self.close)
        box.addWidget(ok, 0, Qt.AlignmentFlag.AlignRight)
        label("dim", f"Version {version}")
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)
        self.look = QTimer(self, interval=1000)
        self.look.timeout.connect(self.tell)

    def tell(self):
        there, words = self.state()
        self.game.setText(("✓  " if there else "○  ") + words)
        on, words = self.runs()
        self.count.setChecked(on)
        if words != self.known.text():
            self.known.setText(words)
            if self.isVisible():
                self.setFixedSize(self.sizeHint())          # there may be a line more to say
        self.game.setStyleSheet(f"color: {'#8fc98a' if there else '#ffffff'}")

    def open(self, note=""):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for i, (key, what) in enumerate(self.keys()):
            k, t = QLabel(key), QLabel(what)
            t.setWordWrap(True)
            t.setFixedWidth(355)
            k.setObjectName("key")
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.grid.addWidget(k, i, 0)
            self.grid.addWidget(t, i, 1)
        self.stream.setChecked(self.streams())
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.tell()
        self.look.start()
        self.adjustSize()
        self.setFixedSize(self.sizeHint())
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        self.look.stop()
        self.closed.emit()
        super().closeEvent(e)


# ---------- a second start ----------
def _name(store):
    return "blood-exile-2-" + hashlib.sha256(str(store).lower().encode()).hexdigest()[:16]


class Door(QLocalServer):
    """Hears when the app is started once more. Only programs of the same player on this PC can knock; it is no network port."""
    knocked = Signal(str)       # the version that was started

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.newConnection.connect(self._come)
        self.listen(_name(store))

    def _come(self):
        while s := self.nextPendingConnection():
            def read(s=s):
                got = bytes(s.readLine(40).data()).decode("ascii", "replace").strip()
                s.deleteLater()
                self.knocked.emit(got)
            if s.canReadLine():
                read()
            else:
                s.readyRead.connect(read)


def knock(store, version):
    """Tells the app that is running already to show itself. False: nobody answers, so it is an older version."""
    s = QLocalSocket()
    s.connectToServer(_name(store))
    if not s.waitForConnected(800):
        return False
    s.write(f"{version}\n".encode("ascii"))
    s.waitForBytesWritten(800)
    s.waitForDisconnected(1500)
    return True
