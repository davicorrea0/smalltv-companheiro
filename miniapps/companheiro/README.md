# SmallTV Companheiro (Spotify/Música + IAs num só lugar)

Aplicativo leve para Windows (e, em beta, Mac e Linux) que junta o player de **Música (`musica`)** e o uso de **IAs (`tokensmall`)** numa janelinha simples, com ícone na bandeja no Windows, **sem precisar abrir terminal** nem configurar variáveis de ambiente na mão.

## Antes: instale os miniapps no relógio

No painel do relógio, entre em **Miniapps → Loja de miniapps** e instale **Música** e **Uso de IA**. Sem eles, o companheiro envia os dados, mas o relógio não tem tela para mostrar. A música precisa do firmware 1.27.0.

## Como usar (2 cliques)

### Opção A: usando o repositório direto (com Python 3)
Deixe a pasta num lugar fixo: o hook do Claude aponta para ela.

1. Se ainda não instalou o Pillow (para enviar capas do Spotify), rode uma vez só:
   ```powershell
   pip install pillow
   ```
2. Dê **duplo clique** em [`Abrir SmallTV.vbs`](Abrir%20SmallTV.vbs) (ou [`Abrir SmallTV.bat`](Abrir%20SmallTV.bat)).
3. Na janela que abrir:
   - Informe o IP do relógio (ex.: `192.168.1.50`) ou `smalltv.local`.
   - No painel do relógio, entre em **Miniapps → Home Assistant → Criar chave**, copie a chave de 32 caracteres, cole no campo **Chave** e clique em **Salvar**.
   - Clique em **Testar** para confirmar relógio e chave.
   - Escolha o estilo da tela de música (**Vidro**, **Barra** ou **Mini**) e, se quiser, filtre para **Somente Spotify**.
   - Na parte de **Uso de IA**, clique em **Configurar hooks** para habilitar o `statusLine` do Claude CLI e do Antigravity CLI. Antes de mudar qualquer coisa, a janela mostra o `statusLine` que você já tem e pede confirmação; uma cópia de cada arquivo fica guardada (`.bak-tokensmall`) e **Restaurar hooks** devolve só o `statusLine` ao que era; as outras configurações ficam como estão.
4. No Windows, ao fechar no **X**, o app continua rodando silencioso na **bandeja do Windows** (ao lado do relógio do sistema). Clique com o botão direito no ícone do tomate para pausar/retomar Música ou IAs, trocar o estilo de capa, atualizar na hora ou abrir a janela de novo.

### Mac e Linux (beta)
Rode `python3 miniapps/companheiro/companheiro.py` no terminal, dentro da pasta do repositório. O que instalar antes está no [README principal](../../README.md#português). A chave fica no Keychain (Mac) ou no chaveiro do Linux, por `secret-tool`. Sem ícone na bandeja: fechar a janela minimiza, e **Sair** encerra.

### Opção B: pasta com o executável (sem precisar de Python)
Baixe o zip em [Releases](https://github.com/davicorrea0/smalltv-companheiro/releases), extraia a pasta inteira num lugar fixo e abra o `SmallTV-Companheiro.exe`.

**Para atualizar:** saia do app pelo ícone da bandeja (o **X** só esconde a janela), feche o Claude Code e o Antigravity, que chamam o executável, apague a pasta antiga e extraia a nova no mesmo lugar. As preferências e a chave ficam fora da pasta e continuam valendo.

Se mudar a pasta de lugar, clique de novo em **Configurar hooks** e refaça a opção de iniciar com o Windows: os dois guardam o caminho do executável.

É uma pasta, e não um arquivo só, porque o Claude Code chama o executável a cada mensagem: em pasta ele responde em menos de meio segundo, e o arquivo único levava cerca de 4.

> **Aviso:** o `.exe` não tem assinatura digital. O Windows SmartScreen e alguns antivírus podem bloqueá-lo ou avisar na primeira vez. Se preferir não liberar, use a Opção A (Python), que roda o mesmo código aberto deste repositório.

Para gerar o `.exe` localmente nesta máquina:
```powershell
powershell -ExecutionPolicy Bypass -File miniapps/companheiro/empacotar.ps1 -InstalarDeps
```
O executável sai em `build/SmallTV-Companheiro/SmallTV-Companheiro.exe`. Para conferir se ele abre com todos os módulos e se o hook responde a tempo:
```powershell
python -I miniapps/companheiro/conferir_exe.py build/SmallTV-Companheiro/SmallTV-Companheiro.exe
```

## Claude Desktop sem número

A aba Code do Claude Desktop não informa os limites. Marque **Estimar o Claude Desktop** para o Companheiro calcular a janela de 5 h pelas transcrições do Claude Code deste PC (ele aproveita só o horário, o modelo e a contagem de tokens). Vem desligado. A janela mostra **estimado**; o relógio mostra o número sem essa marca. O cálculo precisa de 3 leituras de 100 % do Claude Desktop nos últimos 14 dias; sem elas, fica sem número. Uso feito fora deste PC não entra, então o valor real pode ser maior.

## O relógio mudou de IP

O roteador pode dar outro IP ao relógio depois de um tempo, e o endereço salvo para de responder. Em **Configurar**, digite `smalltv.local` no **Endereço** e clique em **Testar**: quando o teste dá certo, o endereço é salvo. Se o nome não funcionar na sua rede, use o IP novo, que aparece na lista de aparelhos do roteador.

## Privacidade e segurança (Regra K13)

| O `SmallTV Companheiro` faz | O `SmallTV Companheiro` NÃO faz |
|---|---|
| Guarda apenas preferências não sensíveis em `%LOCALAPPDATA%\SmallTV-Companheiro\config.json` | Gravar a chave do relógio em arquivo de configuração, atalho ou log |
| Salva a chave de escrita no cofre do sistema: **Gerenciador de Credenciais do Windows**, **Keychain** ou **Secret Service** (`SmallTV-Pomodoro/companheiro`, ou usa `SMALLTV_CHAVE` / credencial legada do `tokensmall`) | Guardar senha do painel ou pedir login/cookies do Spotify |
| Conversa só com IP privado local (`192.168.x.x`) ou `*.local`, sem proxy e sem seguir redirecionamento `3xx` | Enviar dados para a internet |
| Lê uso de IA só de arquivos locais e comandos oficiais (`codex app-server`, `agy -p /usage`) conforme `tokensmall.py`; as transcrições do Claude Code, só com **Estimar o Claude Desktop** marcado | Ler arquivos de credenciais, cookies ou keychain de IAs |

## Testes

```bash
python -I miniapps/companheiro/test_companheiro.py
```
