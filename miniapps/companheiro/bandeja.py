"""Icone do SmallTV Companheiro na bandeja do Windows (ctypes puro + arquivo .ico)."""
import ctypes
from ctypes import wintypes
import os
import struct

try:
    from . import config_comp
except ImportError:
    import config_comp

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1
WM_ATUALIZAR = WM_APP + 2
WM_FECHAR = WM_APP + 3

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIM_SETVERSION = 0x00000004
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NOTIFYICON_VERSION_4 = 4

TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100

MF_STRING = 0x00000000
MF_GRAYED = 0x00000001
MF_SEPARATOR = 0x00000800
MF_CHECKED = 0x00000008
MF_UNCHECKED = 0x00000000

ID_ABRIR = 2001
ID_MUSICA_TOGGLE = 2002
ID_PKG_VIDRO = 2003
ID_PKG_PLAYER = 2004
ID_PKG_MINI = 2005
ID_IA_TOGGLE = 2006
ID_ATUALIZAR = 2007
ID_PAINEL = 2008
ID_SAIR = 2009

CORES_ESTADO = {
    "OK_MUSICA": (0x1D, 0xB9, 0x54),
    "OK_IA": (0x54, 0x86, 0xEA),
    "PAUSADO": (0x7A, 0x84, 0x99),
    "ERRO": (0xF0, 0x6A, 0x6A),
    "CONFIG": (0xF2, 0xB9, 0x4B),
}

_TOMATE_16 = [
    "......gGGg......",
    "....gGGGGGGg....",
    "...rRRgGGgRRr...",
    "..rRRRRggRRRRr..",
    ".rRhhRRRRRRRRRr.",
    ".rRhRRRRRRRRRRr.",
    "rRRRRRRRRRRRRRRr",
    "rRRRRRRRRRRRRRRr",
    "rRRRRkRRRRkRRRRr",
    "rRRRRkRRRRkRRRRr",
    "rRRpRRRRRRRRpRRr",
    ".rRRRRkRRkRRRRr.",
    ".rRRRRRkkRRRRRr.",
    "..rrRRRRRRRRrr..",
    "....rrrrrrrr....",
    "................",
]

_PAL_TOMATE = {
    "R": (0xE8, 0x40, 0x2F, 0xFF),
    "r": (0xA8, 0x26, 0x1E, 0xFF),
    "h": (0xFF, 0x91, 0x78, 0xFF),
    "G": (0x60, 0xC4, 0x54, 0xFF),
    "g": (0x2E, 0x80, 0x34, 0xFF),
    "k": (0x28, 0x0E, 0x0C, 0xFF),
    "p": (0xFF, 0xA0, 0xA0, 0xFF),
}


def tomate_rgba():
    """O tomate 16x16 RGBA, sem o indicador."""
    return [[(0, 0, 0, 0) if ch == "." else _PAL_TOMATE[ch] for ch in linha] for linha in _TOMATE_16]


def pixels_tomate_rgba(estado="OK_MUSICA"):
    """Gera grade 16x16 RGBA do icone do Tomate com indicador de status no canto."""
    cor_dot = CORES_ESTADO.get((estado or "OK_MUSICA").upper(), CORES_ESTADO["OK_MUSICA"])
    grade = tomate_rgba()
    for dy in range(4):
        for dx in range(4):
            y, x = 12 + dy, 12 + dx
            borda = dy in (0, 3) or dx in (0, 3)
            grade[y][x] = (0x11, 0x12, 0x17, 0xFF) if borda else (cor_dot[0], cor_dot[1], cor_dot[2], 0xFF)
    return grade


def montar_dib_icone(estado="OK_MUSICA"):
    """Monta buffer DIB 32-bit BGRA (16x16) para CreateIconFromResourceEx e .ico."""
    grade = pixels_tomate_rgba(estado)
    cab = struct.pack("<IiiHHIIiiII", 40, 16, 32, 1, 32, 0, 16 * 16 * 4, 0, 0, 0, 0)
    xor_bits = bytearray()
    for y in range(15, -1, -1):
        for r, g, b, a in grade[y]:
            xor_bits.extend((b, g, r, a))
    and_mask = b"\x00" * (16 * 4)
    return cab + bytes(xor_bits) + and_mask


def montar_ico_bytes(estado="OK_MUSICA"):
    """Gera arquivo .ico completo 16x16 (32 bpp) para atalho e executavel."""
    dib = montar_dib_icone(estado)
    icondir = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 16, 16, 0, 0, 1, 32, len(dib), 6 + 16)
    return icondir + entry + dib


def salvar_ico(caminho, estado="OK_MUSICA"):
    """Grava arquivo .ico em disco de forma simples e segura."""
    os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
    with open(caminho, "wb") as f:
        f.write(montar_ico_bytes(estado))
    return caminho


if os.name == "nt":
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)

    class _POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class _MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", WPARAM),
            ("lParam", LPARAM),
            ("time", wintypes.DWORD),
            ("pt", _POINT),
        ]

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HANDLE),
            ("hIcon", wintypes.HANDLE),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HANDLE),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HANDLE),
        ]

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HANDLE),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wintypes.HANDLE),
        ]

    _U32 = ctypes.WinDLL("user32", use_last_error=True)
    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _S32 = ctypes.WinDLL("shell32", use_last_error=True)

    _K32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _K32.GetModuleHandleW.restype = wintypes.HANDLE

    _U32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    _U32.RegisterClassExW.restype = wintypes.ATOM
    _U32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HANDLE, wintypes.HANDLE, wintypes.LPVOID,
    ]
    _U32.CreateWindowExW.restype = wintypes.HWND
    _U32.DestroyWindow.argtypes = [wintypes.HWND]
    _U32.DestroyWindow.restype = wintypes.BOOL
    _U32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    _U32.DefWindowProcW.restype = LRESULT
    _U32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    _U32.PostMessageW.restype = wintypes.BOOL
    _U32.PostQuitMessage.argtypes = [ctypes.c_int]
    _U32.PostQuitMessage.restype = None
    _U32.GetMessageW.argtypes = [ctypes.POINTER(_MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _U32.GetMessageW.restype = wintypes.BOOL
    _U32.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
    _U32.TranslateMessage.restype = wintypes.BOOL
    _U32.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
    _U32.DispatchMessageW.restype = LRESULT
    _U32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    _U32.RegisterWindowMessageW.restype = wintypes.UINT
    _U32.CreateIconFromResourceEx.argtypes = [
        ctypes.c_char_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    _U32.CreateIconFromResourceEx.restype = wintypes.HANDLE
    _U32.DestroyIcon.argtypes = [wintypes.HANDLE]
    _U32.DestroyIcon.restype = wintypes.BOOL
    _U32.CreatePopupMenu.argtypes = []
    _U32.CreatePopupMenu.restype = wintypes.HANDLE
    _U32.AppendMenuW.argtypes = [wintypes.HANDLE, wintypes.UINT, WPARAM, wintypes.LPCWSTR]
    _U32.AppendMenuW.restype = wintypes.BOOL
    _U32.DestroyMenu.argtypes = [wintypes.HANDLE]
    _U32.DestroyMenu.restype = wintypes.BOOL
    _U32.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
    _U32.GetCursorPos.restype = wintypes.BOOL
    _U32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _U32.SetForegroundWindow.restype = wintypes.BOOL
    _U32.TrackPopupMenu.argtypes = [
        wintypes.HANDLE, wintypes.UINT, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
    ]
    _U32.TrackPopupMenu.restype = wintypes.UINT
    _S32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
    _S32.Shell_NotifyIconW.restype = wintypes.BOOL


def criar_hicon(estado="OK_MUSICA"):
    if os.name != "nt":
        return None
    dib = montar_dib_icone(estado)
    return _U32.CreateIconFromResourceEx(dib, len(dib), True, 0x00030000, 16, 16, 0)


def destruir_hicon(hicon):
    if os.name == "nt" and hicon:
        _U32.DestroyIcon(hicon)


class BandejaCompanheiro:
    """Icone do SmallTV Companheiro na bandeja do sistema."""

    def __init__(self, obter_estado, ao_comando):
        self.obter_estado = obter_estado
        self.ao_comando = ao_comando
        self._hwnd = None
        self._hinst = None
        self._atom = None
        self._wndproc = None
        self._wm_taskbar = 0
        self._hicon = None
        self._nid_ativo = False
        self._ultimo_visual = None

    def atualizar(self):
        if os.name == "nt" and self._hwnd:
            _U32.PostMessageW(self._hwnd, WM_ATUALIZAR, 0, 0)

    def fechar(self):
        if os.name == "nt" and self._hwnd:
            _U32.PostMessageW(self._hwnd, WM_FECHAR, 0, 0)

    def _aplicar_icone(self, adicionar=False):
        if os.name != "nt" or not self._hwnd:
            return
        snap = self.obter_estado() or {}
        estado = snap.get("icone_estado", "CONFIG")
        tip = ("SmallTV Companheiro - " + (snap.get("resumo") or "pronto"))[:127]
        if not adicionar and self._nid_ativo and self._ultimo_visual == (estado, tip):
            return

        novo_hicon = criar_hicon(estado)
        antigo = self._hicon
        self._hicon = novo_hicon or self._hicon

        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_TIP | (NIF_ICON if self._hicon else 0)
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = tip
        nid.uTimeoutOrVersion = NOTIFYICON_VERSION_4

        ok = _S32.Shell_NotifyIconW(NIM_ADD if (adicionar or not self._nid_ativo) else NIM_MODIFY, ctypes.byref(nid))
        if ok and (adicionar or not self._nid_ativo):
            _S32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))
            self._nid_ativo = True
        if ok:
            self._ultimo_visual = (estado, tip)
        if antigo and antigo != self._hicon:
            destruir_hicon(antigo)

    def _abrir_menu(self):
        snap = self.obter_estado() or {}
        mus = snap.get("musica") or {}
        mus_on = bool(mus.get("ativa", True))
        pkg = mus.get("pacote") or "musica-vidro"
        ia_on = bool((snap.get("ia") or {}).get("ativa", True))
        resumo = (snap.get("resumo") or "SmallTV Companheiro")[:58]

        hmenu = _U32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            _U32.AppendMenuW(hmenu, MF_STRING | MF_GRAYED, 0, resumo)
            _U32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            _U32.AppendMenuW(hmenu, MF_STRING, ID_ABRIR, "Abrir SmallTV Companheiro")
            _U32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            _U32.AppendMenuW(
                hmenu,
                MF_STRING | (MF_CHECKED if mus_on else MF_UNCHECKED),
                ID_MUSICA_TOGGLE,
                "Música (Spotify / Windows)",
            )
            for cmd_id, pkg_id, rotulo, _ in (
                (ID_PKG_VIDRO, config_comp.PACOTES_MUSICA[0][0], "  Estilo: " + config_comp.PACOTES_MUSICA[0][1], 0),
                (ID_PKG_PLAYER, config_comp.PACOTES_MUSICA[1][0], "  Estilo: " + config_comp.PACOTES_MUSICA[1][1], 0),
                (ID_PKG_MINI, config_comp.PACOTES_MUSICA[2][0], "  Estilo: " + config_comp.PACOTES_MUSICA[2][1], 0),
            ):
                flag = MF_CHECKED if pkg == pkg_id else MF_UNCHECKED
                _U32.AppendMenuW(hmenu, MF_STRING | flag, cmd_id, rotulo)
            _U32.AppendMenuW(
                hmenu,
                MF_STRING | (MF_CHECKED if ia_on else MF_UNCHECKED),
                ID_IA_TOGGLE,
                "Uso de IA (Codex · Antigravity · Claude)",
            )
            _U32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            _U32.AppendMenuW(hmenu, MF_STRING, ID_ATUALIZAR, "Atualizar agora")
            _U32.AppendMenuW(hmenu, MF_STRING, ID_PAINEL, "Abrir painel do relógio")
            _U32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            _U32.AppendMenuW(hmenu, MF_STRING, ID_SAIR, "Sair")

            pt = _POINT()
            _U32.GetCursorPos(ctypes.byref(pt))
            _U32.SetForegroundWindow(self._hwnd)
            cmd = _U32.TrackPopupMenu(
                hmenu, TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON | TPM_RETURNCMD,
                pt.x, pt.y, 0, self._hwnd, None,
            )
            _U32.PostMessageW(self._hwnd, WM_NULL, 0, 0)
            if cmd:
                self._tratar_comando(cmd)
        finally:
            _U32.DestroyMenu(hmenu)

    def _tratar_comando(self, cmd):
        mapa = {
            ID_ABRIR: "abrir",
            ID_MUSICA_TOGGLE: "toggle_musica",
            ID_PKG_VIDRO: "pkg:musica-vidro",
            ID_PKG_PLAYER: "pkg:musica-player",
            ID_PKG_MINI: "pkg:musica-mini",
            ID_IA_TOGGLE: "toggle_ia",
            ID_ATUALIZAR: "atualizar",
            ID_PAINEL: "painel",
            ID_SAIR: "sair",
        }
        acao = mapa.get(cmd)
        if acao == "sair":
            _U32.DestroyWindow(self._hwnd)
        if acao:
            self.ao_comando(acao)

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        if msg == self._wm_taskbar and self._wm_taskbar:
            self._aplicar_icone(adicionar=True)
            return 0
        if msg == WM_ATUALIZAR:
            self._aplicar_icone(adicionar=not self._nid_ativo)
            return 0
        if msg == WM_FECHAR:
            _U32.DestroyWindow(hwnd)
            return 0
        if msg == WM_TRAYICON:
            ev = lparam & 0xFFFF
            if ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._abrir_menu()
            elif ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                self.ao_comando("abrir")
            return 0
        if msg == WM_COMMAND:
            self._tratar_comando(wparam & 0xFFFF)
            return 0
        if msg == WM_DESTROY:
            self._limpar()
            _U32.PostQuitMessage(0)
            return 0
        return _U32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _limpar(self):
        if self._nid_ativo and self._hwnd:
            nid = _NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            _S32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self._nid_ativo = False
        if self._hicon:
            destruir_hicon(self._hicon)
            self._hicon = None

    def executar(self):
        if os.name != "nt":
            return
        self._wm_taskbar = _U32.RegisterWindowMessageW("TaskbarCreated")
        self._hinst = _K32.GetModuleHandleW(None)
        self._wndproc = WNDPROC(self._wnd_proc)
        classe = f"SmallTVCompTrayWnd_{os.getpid()}"
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = self._hinst
        wc.lpszClassName = classe
        self._atom = _U32.RegisterClassExW(ctypes.byref(wc))
        if not self._atom:
            raise OSError(f"RegisterClassExW falhou: {ctypes.get_last_error()}")
        self._hwnd = _U32.CreateWindowExW(
            0, classe, "SmallTV Companheiro", 0, 0, 0, 0, 0, None, None, self._hinst, None
        )
        if not self._hwnd:
            raise OSError(f"CreateWindowExW falhou: {ctypes.get_last_error()}")
        self._aplicar_icone(adicionar=True)
        msg = _MSG()
        while _U32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _U32.TranslateMessage(ctypes.byref(msg))
            _U32.DispatchMessageW(ctypes.byref(msg))
