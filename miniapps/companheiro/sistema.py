"""O que muda de um sistema para o outro: nomes na janela, pasta de dados, instância única e dicas de instalação."""
import os
import sys

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"

NOME = "Windows" if WINDOWS else "Mac" if MAC else "Linux"
COFRE = "Gerenciador de Credenciais do Windows" if WINDOWS else "Keychain do Mac" if MAC else "chaveiro do Linux"

if WINDOWS:
    DICA_PILLOW = "pip install pillow ou use o .exe"
elif MAC:
    DICA_PILLOW = "python3 -m pip install pillow"
else:
    DICA_PILLOW = "sudo apt install python3-pil"  # o pip global é recusado no Debian e no Ubuntu
DICA_TK = (
    "instale o Python de python.org/downloads (ou, no Homebrew: brew install python-tk)" if MAC
    else "no Debian e no Ubuntu: sudo apt install python3-tk"
)


def pasta_dados():
    if WINDOWS:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "SmallTV-Companheiro")
    if MAC:
        return os.path.expanduser("~/Library/Application Support/SmallTV-Companheiro")
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "smalltv-companheiro")


def travar_instancia(pasta):
    """Mac e Linux: arquivo aberto e travado, ou False se outra instância já está com ele. O sistema solta a trava
    sozinho quando o programa termina, mesmo que ele caia."""
    import fcntl

    os.makedirs(pasta, exist_ok=True)
    f = open(os.path.join(pasta, "instancia.lock"), "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    return f
