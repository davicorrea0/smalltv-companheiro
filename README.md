# SmallTV Companheiro

![The Companion window next to two clock screens: the song playing with its cover, and the usage of Claude, Codex and Antigravity](docs/img/companheiro.png)

A small window that feeds your [SmallTV Pomodoro](https://github.com/davicorrea0/smalltv-pomodoro) clock (Pomo Desk firmware on the GeekMagic SmallTV Ultra) with two things from your PC:

- **Music:** what is playing (Spotify and other players), with the album cover.
- **AI usage:** the 5 hour and weekly limits of Claude Code (terminal) and Codex, and the 5 hour limit of Antigravity CLI. Claude Desktop works too, but it updates only now and then.

It runs on Windows, and in beta on Mac and Linux:

| | Windows | Mac (beta) | Linux (beta) |
|---|---|---|---|
| AI usage | Yes | Yes | Yes |
| Music | Any player | Spotify and the Music app | Any player with MPRIS (Spotify, browsers, VLC) |
| Album art | Yes | Music app only | When the player saves it as a local file |
| Tray icon, start with the system | Yes | No, the window minimizes | No, the window minimizes |
| Clock write key | Credential Manager | Keychain | Secret Service (GNOME Keyring, KWallet) |

Everything runs on your PC and talks only to the clock on your local network.

[Versão em português](#português)

## On the clock

**Music**, in three styles (Glass, Bar and Mini):

![Three clock screens with the same song: full screen cover, cover with a bottom bar and a small player card](docs/img/relogio-musica.png)

**AI usage**, some of the screens in the store:

![Three clock screens with AI usage: Claude, Codex and Antigravity in rows, Claude and Codex with weekly limits, and a mascot at a desk](docs/img/relogio-ia.png)

The clock screens are drawn by the firmware simulator and the window is the real program (its interface is in Portuguese), all with sample data. Mascot art, adapted for the small screen: [Clawd Quest](https://github.com/ImTBY/clawd-quest) (MIT, © 2026 ImTBY) and [TokenTV](https://github.com/click6067-ship-it/token-tv) (MIT, © 2026 click6067-ship-it). Unofficial: Claude is a trademark of Anthropic, Codex of OpenAI and Antigravity of Google.

## Install

**First, on the clock:** open the panel, go to *Mini apps store* and install **Music** and **AI usage**. Without them the clock has no screen to show the data. Music needs firmware 1.27.0.

**Windows, option A, Python 3 (recommended for now):**

1. Clone or download this repository and keep the folder in a permanent place (the Claude hook points to it).
2. Once: `pip install pillow==12.3.0` (only needed for album covers).
3. Double click `miniapps/companheiro/Abrir SmallTV.vbs`.

**Windows, option B, no Python (in testing):** download the zip from [Releases](https://github.com/davicorrea0/smalltv-companheiro/releases), extract the `SmallTV-Companheiro` folder to a permanent place (the hooks and the startup shortcut point to it) and open `SmallTV-Companheiro.exe`. The `.exe` is not digitally signed, so Windows SmartScreen and some antivirus programs may warn the first time. If you prefer not to allow it, use Option A: it runs the same open code.

**Mac (beta):** install Python 3 from [python.org](https://www.python.org/downloads/), which already includes the window toolkit (Homebrew's Python needs `brew install python-tk`). For the album art, run `python3 -m pip install pillow` once. Download this repository, keep the folder outside Desktop, Documents and Downloads (macOS restricts programs there), and in the Terminal, inside the folder:

```
python3 miniapps/companheiro/companheiro.py
```

**Linux (beta):** on Debian and Ubuntu, once:

```
sudo apt install python3-tk python3-pil libsecret-tools
```

Then, inside the folder of this repository, run `python3 miniapps/companheiro/companheiro.py`.

On Mac, macOS may ask two things; allow both. **Local network**: without it, the program cannot find the clock. **Controlling Spotify or Music**: asked the first time music plays. You can change them later in System Settings, Privacy & Security, under Local Network and Automation.

On Mac and Linux, closing the window minimizes it; use **Sair** (Quit) to stop. If you update or remove Python, click **Configurar hooks** (Set up hooks) again, because the Claude hook keeps its path.

Then, in the window:

1. Type the clock address (`192.168.x.x` or `smalltv.local`).
2. On the clock panel, open *Miniapps → Home Assistant*, create the write key, paste it in the **Chave** field and click **Salvar** (Save). The key goes to the system's credential store, never to a file.
3. Click **Testar** (Test). Once the key is saved, these fields are behind **Configurar** (Set up).
4. For Claude and Antigravity, **Configurar hooks** (Set up hooks) shows your current `statusLine` and asks before changing anything. A backup is kept, and **Restaurar hooks** (Restore) brings it back.

Full guide: [miniapps/companheiro/README.md](miniapps/companheiro/README.md) (in Portuguese).

## Privacy

| Does | Does not |
|---|---|
| Reads AI limits from local files the tools already write (`statusLine`, Codex sessions, Claude Desktop usage history) | Open login files, `auth.json`, `.credentials.json`, cookies or keychain |
| Sends short numbers and texts to a private IP or `.local` name, without proxy and without following redirects | Send anything to the internet |
| Keeps the clock write key in the system's credential store (Credential Manager, Keychain or Secret Service) | Store the key or the panel password in files or logs |

## Where the code comes from

`miniapps/tokensmall/` and `miniapps/musica/` are exact copies of the official repository at the commit written in [miniapps/ORIGEM.txt](miniapps/ORIGEM.txt), made by [sincronizar.py](sincronizar.py). A test refuses copies edited by hand, so fixes to those two programs go to [the official repository](https://github.com/davicorrea0/smalltv-pomodoro) first and come back here in a sync PR.

## Tests

```
python -I miniapps/test_origem.py
python -I miniapps/tokensmall/test_tokensmall.py
python -I miniapps/musica/test_musica.py
python -I miniapps/companheiro/test_companheiro.py
```

After packaging, `python -I miniapps/companheiro/conferir_exe.py build/SmallTV-Companheiro/SmallTV-Companheiro.exe` runs the real `.exe` and fails if a module is missing or the Claude hook takes more than 2 seconds.

## License

GPL-3.0, the same as the official repository, from which `tokensmall` and `musica` are copied.

---

## Português

O SmallTV Companheiro é uma janela que leva ao relógio [SmallTV Pomodoro](https://github.com/davicorrea0/smalltv-pomodoro) duas coisas do seu PC:

- **Música:** o que está tocando, com a capa.
- **Uso de IA:** os limites de 5 h e da semana do Claude Code (terminal) e do Codex, e o de 5 h do Antigravity CLI. O Claude Desktop também funciona, mas atualiza só de vez em quando.

Tudo roda no seu PC e só conversa com o relógio na rede local.

![A janela do Companheiro ao lado de duas telas do relógio: a música tocando com a capa e o uso do Claude, do Codex e do Antigravity](docs/img/companheiro.png)

A **música** tem três estilos (Vidro, Barra e Mini):

![Três telas do relógio com a mesma música: capa em tela cheia, capa com barra embaixo e um cartão de miniplayer](docs/img/relogio-musica.png)

O **uso de IA** tem várias telas na loja, por exemplo:

![Três telas do relógio com o uso de IA: Claude, Codex e Antigravity em linhas, Claude e Codex com o limite da semana e um mascote numa mesa](docs/img/relogio-ia.png)

As telas do relógio são desenhadas pelo simulador do firmware e a janela é a do programa, tudo com dados de exemplo. Arte dos mascotes, adaptada para a tela pequena: [Clawd Quest](https://github.com/ImTBY/clawd-quest) (MIT, © 2026 ImTBY) e [TokenTV](https://github.com/click6067-ship-it/token-tv) (MIT, © 2026 click6067-ship-it). Não oficial: Claude é marca da Anthropic, Codex da OpenAI e Antigravity do Google.

**Antes, no relógio:** abra o painel, entre na *Loja de miniapps* e instale **Música** e **Uso de IA**. Sem eles, o relógio não tem tela para mostrar os dados. A música precisa do firmware 1.27.0.

Roda no Windows e, em beta, no Mac e no Linux. No Mac, a música vem do Spotify e do app Música, e a capa aparece só com o app Música. No Linux, funciona com qualquer player que use MPRIS (Spotify, navegadores, VLC), e a capa aparece quando o player a guarda no computador.

**Windows, pelo Python:** baixe este repositório, deixe a pasta num lugar fixo (o hook do Claude aponta para ela), rode uma vez `pip install pillow==12.3.0` e dê duplo clique em `miniapps/companheiro/Abrir SmallTV.vbs`. O guia completo está em [miniapps/companheiro/README.md](miniapps/companheiro/README.md).

**Mac (beta):** instale o Python 3 de [python.org](https://www.python.org/downloads/), que já traz a parte da janela (o do Homebrew precisa de `brew install python-tk`). Para as capas, rode uma vez `python3 -m pip install pillow`. Baixe este repositório, deixe a pasta fora da Mesa, de Documentos e de Downloads (o macOS restringe programas ali) e, no Terminal, dentro da pasta, rode `python3 miniapps/companheiro/companheiro.py`.

**Linux (beta):** no Debian e no Ubuntu, rode uma vez `sudo apt install python3-tk python3-pil libsecret-tools`. Depois, dentro da pasta deste repositório, `python3 miniapps/companheiro/companheiro.py`.

No Mac, o sistema pode pedir duas permissões; aceite as duas. **Rede local**: sem ela, o programa não encontra o relógio. **Controlar o Spotify ou o Música**: aparece na primeira música. Dá para mudar depois em Ajustes do Sistema, Privacidade e Segurança, em Rede Local e em Automação.

No Mac e no Linux, fechar a janela minimiza; para encerrar, use **Sair**. Se trocar ou remover o Python, clique de novo em **Configurar hooks**, porque o hook do Claude guarda o caminho dele.

**Windows, sem Python (em teste):** baixe o zip em [Releases](https://github.com/davicorrea0/smalltv-companheiro/releases), extraia a pasta `SmallTV-Companheiro` num lugar fixo (os hooks e o atalho de início apontam para ela) e abra o `SmallTV-Companheiro.exe`. Ele não tem assinatura digital, e o SmartScreen pode avisar na primeira vez.

O `tokensmall` e o `musica` são cópias exatas do repositório oficial, no commit anotado em `miniapps/ORIGEM.txt`. Correções nesses dois vão primeiro ao oficial e depois voltam para cá pelo `sincronizar.py`.
