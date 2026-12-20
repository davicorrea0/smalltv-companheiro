# musica: Spotify / mídia do Windows no relógio

Mostra a capa do álbum ao vivo (`$live`), título, artista, estado (`PLAY`/`PAUSE`) e progresso em tempo real — com três visuais em [`docs/exemplos/`](../../docs/exemplos/):
- [`docs/exemplos/musica-vidro.json`](../../docs/exemplos/musica-vidro.json) (**Música Vidro**, padrão): capa em tela cheia com desfoque sutil de baixo para cima e texto direto por cima, sem caixas nem bordas.
- [`docs/exemplos/musica-player.json`](../../docs/exemplos/musica-player.json) (**Música**): barra inferior discreta com a própria linha divisória funcionando como progresso da música.
- [`docs/exemplos/musica-mini.json`](../../docs/exemplos/musica-mini.json) (**Música Miniplayer**): cartão estilo miniplayer do Spotify com capa arredondada, botão circular de play/pause na lateral e linha fina de progresso embaixo.

Funciona direto com a sessão de mídia ativa do **Windows 10/11** (GSMTC via PowerShell/WinRT — Spotify, YouTube Music, Tidal, navegador etc.), **sem precisar criar conta de desenvolvedor nem colar credenciais do Spotify**.

## Como usar

1. **No painel do relógio:**
   - Em *Miniapps → Instalar miniapp de um arquivo*, envie um dos `.json` acima e crie/copie a **chave de escrita** em *Home Assistant*.
   - Para deixar fixo na tela, toque em **Música Vidro → Usar este** (se o relógio estiver em *Álbum de fotos*, ele muda automaticamente para *Só o relógio*). Com `--mostrar-agora`, o script também interrompe o álbum temporariamente sem mudar suas configurações.
2. **Dependência para capas:**
   - Python 3 com Pillow (`pip install pillow`). Se preferir rodar sem capas, use `--sem-capa`.
3. **Conferir antes sem mandar nada (e descobrir os IDs exatos no Windows):**
   ```powershell
   python miniapps/musica/musica.py ver --listar
   python miniapps/musica/musica.py ver --app spotify --salvar-capa capa.jpg
   ```
4. **Enviar ao vivo para o relógio (atalho ou comando direto):**
   ```powershell
   .\miniapps\musica\iniciar.ps1 -App spotify
   ```
   Ou passando explicitamente chave, endereço e filtro:
   ```powershell
   $env:SMALLTV_CHAVE = "sua_chave_de_32_hex"
   python miniapps/musica/musica.py enviar --relogio http://smalltv.local --app spotify --mostrar-agora
   ```
   - `--app spotify` ou `--app spotify,youtube`: limita o player a um ou mais apps específicos (separados por vírgula). *Dica:* como várias abas do navegador compartilham o ID `Chrome`/`msedge.exe`, para separar YouTube Music das demais abas instale-o como **App / PWA** no Chrome/Edge ou use o app desktop do **Spotify** com `--app spotify`.
   - `--ignorar edge,vlc`: ignora sessões indesejadas mesmo se `--app` estiver aberto.
   - `--estilo vidro|limpo`: `vidro` (padrão) gera o desfoque sutil de baixo para cima + vinheta suave no topo do `$live`; `limpo` envia a capa pura sem sobreposição.
   - `--intervalo 1.0`: intervalo em segundos entre consultas locais (`0.5` s ou mais).
   - `--mostrar-agora` / `--pacote`: pede para o relógio mostrar o miniapp temporariamente (`POST /api/apps/show`, padrão `musica-vidro`). Se o estilo pedido não estiver instalado, o script abre o estilo de música que estiver.
   - `--uma-vez`: faz uma sincronização e sai.

## Privacidade e rede

- Aceita somente IPv4 da rede local ou nome `.local` (nunca envia dados ou chave para endereços públicos, proxies ou redirecionamentos HTTP).
- Usa apenas `SMALLTV_CHAVE` (`Authorization: Bearer`), nunca a senha do painel.
- Só reenvia a capa quando muda a faixa e o hash SHA-256 da arte muda (em consulta única com `TCP_NODELAY`), e só reenvia dados em troca de música, pausa, adiantamento/retrocesso (`seek ≥ 3 s`) ou renovação periódica.
