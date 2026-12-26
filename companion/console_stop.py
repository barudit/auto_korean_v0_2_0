"""Foreground Windows console stop key; no global keyboard hook."""
import signal
import threading

class WindowsConsoleMode:
    """Prevent the shared CMD/PowerShell console from treating Ctrl+C as termination."""
    def __init__(self, kernel=None):
        self.kernel=kernel
        self.handle=None
        self.previous=None

    def enter(self):
        import ctypes
        from ctypes import wintypes
        if self.kernel is None:
            try:self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            except (AttributeError,OSError):return False
            self.kernel.GetStdHandle.argtypes=[wintypes.DWORD]
            self.kernel.GetStdHandle.restype=wintypes.HANDLE
            self.kernel.GetConsoleMode.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
            self.kernel.SetConsoleMode.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        handle=self.kernel.GetStdHandle(-10)
        flags=wintypes.DWORD()
        if not self.kernel.GetConsoleMode(handle,ctypes.byref(flags)):return False
        if not self.kernel.SetConsoleMode(handle,flags.value & ~0x0001):return False
        self.handle=handle
        self.previous=flags.value
        return True

    def close(self):
        if self.previous is not None:
            self.kernel.SetConsoleMode(self.handle,self.previous)
            self.previous=None

class ConsoleStop:
    def __init__(self, server, keyboard=None, signals=signal, mode=None):
        self.server=server
        self.signals=signals
        self.keyboard=keyboard
        self.mode=mode
        self.finished=threading.Event()
        self.thread=None
        self.previous=None

    def start(self):
        if self.keyboard is None:
            try:import msvcrt
            except ImportError:return False
            self.keyboard=msvcrt
            if self.mode is None:self.mode=WindowsConsoleMode()
        if self.mode is not None:self.mode.enter()
        self.previous=self.signals.getsignal(self.signals.SIGINT)
        self.signals.signal(self.signals.SIGINT,self.on_interrupt)
        self.thread=threading.Thread(target=self.watch,name='console-ctrl-g',daemon=True)
        self.thread.start()
        return True

    def on_interrupt(self, signum, frame):
        print('Press Ctrl+G to stop.',flush=True)

    def watch(self):
        while not self.finished.wait(0.1):
            if self.keyboard.kbhit():
                key=self.keyboard.getwch()
                if key in ('\x00','\xe0'):
                    # Ignore the second byte of a function/arrow key.
                    self.keyboard.getwch()
                elif key=='\x03':
                    self.on_interrupt(None,None)
                elif key=='\x07':
                    self.finished.set()
                    self.server.shutdown()
                    return

    def close(self):
        self.finished.set()
        if self.thread:self.thread.join(timeout=2)
        if self.mode is not None:self.mode.close()
        if self.previous is not None:
            self.signals.signal(self.signals.SIGINT,self.previous)
