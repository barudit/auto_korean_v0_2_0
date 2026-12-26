import signal,sys,time,threading,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from console_stop import ConsoleStop,WindowsConsoleMode
from bridge import LocalServer
from http.server import BaseHTTPRequestHandler
class Keys:
    def __init__(self,values):self.values=list(values)
    def kbhit(self):return bool(self.values)
    def getwch(self):return self.values.pop(0)
class ConsoleTests(unittest.TestCase):
    def test_ctrl_g_and_signal_restore(self):
        from unittest.mock import Mock
        previous=signal.getsignal(signal.SIGINT)
        server=Mock()
        stop=ConsoleStop(server,Keys(['g','\x03','\xe0','H','\x07']))
        try:
            self.assertTrue(stop.start())
            stop.on_interrupt(signal.SIGINT,None)
            self.assertFalse(server.shutdown.called)
            stop.thread.join(timeout=3)
            server.shutdown.assert_called_once()
        finally:stop.close()
        self.assertEqual(signal.getsignal(signal.SIGINT),previous)
    def test_console_mode_disables_only_ctrl_c_processing_and_restores(self):
        import ctypes
        from ctypes import wintypes
        class Kernel:
            def __init__(self):self.calls=[]
            def GetStdHandle(self,n):return 123
            def GetConsoleMode(self,h,p):
                ctypes.cast(p,ctypes.POINTER(wintypes.DWORD)).contents.value=0x01F7
                return 1
            def SetConsoleMode(self,h,n):self.calls.append((h,n));return 1
        kernel=Kernel();mode=WindowsConsoleMode(kernel)
        self.assertTrue(mode.enter());self.assertEqual(kernel.calls,[(123,0x01F6)])
        mode.close();self.assertEqual(kernel.calls[-1],(123,0x01F7))

    def test_real_server_shutdown_without_game(self):
        from http.server import ThreadingHTTPServer
        server=ThreadingHTTPServer(('127.0.0.1',0),BaseHTTPRequestHandler)
        runner=threading.Thread(target=server.serve_forever)
        runner.start()
        stop=ConsoleStop(server,Keys(['\x07']))
        try:
            stop.start();runner.join(timeout=3)
            self.assertFalse(runner.is_alive())
        finally:
            stop.close();server.shutdown();server.server_close();runner.join(timeout=3)
if __name__=='__main__':unittest.main()
