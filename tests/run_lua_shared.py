"""Optional Linux fallback when a Lua CLI is absent (test only)."""
import ctypes
import ctypes.util
from pathlib import Path
import os

lib = ctypes.util.find_library("lua5.4") or ctypes.util.find_library("lua5.3")
if not lib:
    raise SystemExit("Lua shared library unavailable. Use lua tests/test_mod.lua instead.")
lua = ctypes.CDLL(lib)
lua.luaL_newstate.restype = ctypes.c_void_p
lua.luaL_openlibs.argtypes = [ctypes.c_void_p]
lua.luaL_loadfilex.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
lua.lua_pcallk.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_longlong, ctypes.c_void_p]
lua.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
lua.lua_tolstring.restype = ctypes.c_char_p
lua.lua_close.argtypes = [ctypes.c_void_p]
os.chdir(Path(__file__).resolve().parent.parent)
state = lua.luaL_newstate()
lua.luaL_openlibs(state)
try:
    for file in ("dst_auto_korean/modinfo.lua", "tests/test_mod.lua"):
        status = lua.luaL_loadfilex(state, file.encode(), None)
        if not status:
            status = lua.lua_pcallk(state, 0, 0, 0, 0, None)
        if status:
            raise RuntimeError(lua.lua_tolstring(state, -1, None).decode())
finally:
    lua.lua_close(state)
