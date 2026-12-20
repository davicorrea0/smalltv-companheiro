# SmallTV Companheiro

A small Windows window and tray icon that feeds your [SmallTV Pomodoro](https://github.com/davicorrea0/smalltv-pomodoro) clock (Pomo Desk firmware on the GeekMagic SmallTV Ultra) with two things from your PC:

- **Music:** what is playing (Spotify and other Windows media players), with the album cover.
- **AI usage:** the 5 hour and weekly limits of Claude, Codex and Antigravity, shown on the clock.

No terminal and no environment variables to set by hand. Everything runs on your PC and talks only to the clock on your local network.

[Versão em português](#português)

## Install

**Option A, Python 3 (recommended for now):**

1. Clone or download this repository.
2. Once: `pip install pillow==12.3.0` (only needed for album covers).
3. Double click `miniapps/companheiro/Abrir SmallTV.vbs`.

**Option B, single `.exe`:** each build of the [companheiro workflow](.github/workflows/companheiro.yml) produces `SmallTV-Companheiro.exe` as an Actions artifact. The `.exe` is not digitally signed, so Windows SmartScreen and some antivirus programs may warn the first time. If you prefer not to allow it, use Option A: it runs the same open code.

Then, in the window:

1. Type the clock address (`192.168.x.x` or `smalltv.local`).
2. On the clock panel, open *Settings → Home Assistant*, create the write key and paste it in **Save key**. The key goes to the Windows Credential Manager, never to a file.
3. Click **Test connection**.
4. For Claude and Antigravity, **Configure hooks** shows your current `statusLine` and asks before changing anything. A backup is kept, and **Restore hooks** brings it back.

Full guide: [miniapps/companheiro/README.md](miniapps/companheiro/README.md) (in Portuguese).

## Privacy

| Does | Does not |
|---|---|
| Reads AI limits from local files the tools already write (`statusLine`, Codex sessions, Claude Desktop usage history) | Open login files, `auth.json`, `.credentials.json`, cookies or keychain |
| Sends short numbers and texts to a private IP or `.local` name, without proxy and without following redirects | Send anything to the internet |
| Keeps the clock write key in the Windows Credential Manager | Store the key or the panel password in files or logs |

## Where the code comes from

`miniapps/tokensmall/` and `miniapps/musica/` are exact copies of the official repository at the commit written in [miniapps/ORIGEM.txt](miniapps/ORIGEM.txt), made by [sincronizar.py](sincronizar.py). A test refuses copies edited by hand, so fixes to those two programs go to [the official repository](https://github.com/davicorrea0/smalltv-pomodoro) first and come back here in a sync PR.

## Tests

```
python -I miniapps/test_origem.py
python -I miniapps/tokensmall/test_tokensmall.py
python -I miniapps/musica/test_musica.py
python -I miniapps/companheiro/test_companheiro.py
```

## License

GPL-3.0, the same as the official repository, from which `tokensmall` and `musica` are copied.

---

## Português

O SmallTV Companheiro é uma janela com ícone na bandeja do Windows que leva ao relógio [SmallTV Pomodoro](https://github.com/davicorrea0/smalltv-pomodoro) duas coisas do seu PC:

- **Música:** o que está tocando, com a capa.
- **Uso de IA:** os limites de 5 h e da semana do Claude, do Codex e do Antigravity.

Tudo roda no seu PC e só conversa com o relógio na rede local.

**Instalar pelo Python:** baixe este repositório, rode uma vez `pip install pillow==12.3.0` e dê duplo clique em `miniapps/companheiro/Abrir SmallTV.vbs`. O guia completo está em [miniapps/companheiro/README.md](miniapps/companheiro/README.md).

**Executável:** cada build do workflow gera o `SmallTV-Companheiro.exe` como artifact. Ele não tem assinatura digital, e o SmartScreen pode avisar na primeira vez.

O `tokensmall` e o `musica` são cópias exatas do repositório oficial, no commit anotado em `miniapps/ORIGEM.txt`. Correções nesses dois vão primeiro ao oficial e depois voltam para cá pelo `sincronizar.py`.
