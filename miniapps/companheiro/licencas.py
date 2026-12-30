"""Junta as licenças do que vai dentro do .exe: python licencas.py saida.txt (usado pelo empacotar.ps1)."""
import importlib.metadata
import os
import sys


def _do_pacote(nome):
    dist = importlib.metadata.distribution(nome)
    textos = [dist.locate_file(f).read_text(encoding="utf-8", errors="replace") for f in dist.files or ()
              if ".dist-info" in str(f) and os.path.basename(str(f)).upper().startswith(("LICENSE", "COPYING"))]
    if not textos:
        raise SystemExit("licença não encontrada: " + nome)
    return "%s %s" % (nome, dist.version), "\n\n".join(textos)


def main(saida):
    # a do Python no Windows já traz as do OpenSSL, Tcl/Tk, libffi, bzip2, xz e zlib que ele inclui
    with open(os.path.join(sys.base_prefix, "LICENSE.txt"), encoding="utf-8", errors="replace") as f:
        partes = [("Python " + sys.version.split()[0], f.read()), _do_pacote("pillow"), _do_pacote("pyinstaller")]
    with open(saida, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("O SmallTV Companheiro usa a GPL-3.0 (LICENSE.txt). O código está em\n"
                "https://github.com/davicorrea0/smalltv-companheiro\n\nLicenças dos componentes incluídos:\n")
        for nome, texto in partes:
            f.write("\n\n%s\n%s\n%s\n\n%s\n" % ("=" * 78, nome, "=" * 78, texto.strip()))


if __name__ == "__main__":
    main(sys.argv[1])
