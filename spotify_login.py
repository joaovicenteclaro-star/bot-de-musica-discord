"""
Login único no Spotify: gera o SPOTIFY_REFRESH_TOKEN e grava no .env.

Antes de rodar, cadastre esta Redirect URI no app, no Spotify Developer
Dashboard (Settings > Redirect URIs), e salve:

    http://127.0.0.1:8888/callback

Depois rode (com o .venv ativo, na pasta do bot):

    python spotify_login.py

Faça login com a conta dona das playlists que o bot vai ler.
"""
import base64
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from dotenv import load_dotenv

PASTA = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(PASTA, ".env")
load_dotenv(ENV_PATH)

CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
PORTA = 8888
REDIRECT_URI = f"http://127.0.0.1:{PORTA}/callback"
SCOPES = "playlist-read-private playlist-read-collaborative"

resultado = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        params = urllib.parse.parse_qs(url.query)
        resultado["code"] = params.get("code", [None])[0]
        resultado["error"] = params.get("error", [None])[0]
        resultado["state"] = params.get("state", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            "<h2>Pronto! Pode fechar esta aba e voltar ao terminal.</h2>".encode("utf-8")
        )

    def log_message(self, *args):
        pass  # sem logs no terminal


def gravar_env(chave: str, valor: str):
    """Troca a linha CHAVE=... do .env (ou acrescenta, se não existir)."""
    linhas = []
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            linhas = f.read().splitlines()
    nova = f"{chave}={valor}"
    for i, linha in enumerate(linhas):
        if linha.startswith(f"{chave}="):
            linhas[i] = nova
            break
    else:
        linhas.append(nova)
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")


def main():
    if not CLIENT_ID or not CLIENT_SECRET:
        sys.exit("Faltam SPOTIFY_CLIENT_ID e SPOTIFY_CLIENT_SECRET no .env.")

    state = secrets.token_urlsafe(16)
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "state": state,
    })

    servidor = HTTPServer(("127.0.0.1", PORTA), Handler)
    servidor.timeout = 5

    print("Abrindo o navegador para você fazer login no Spotify...")
    print("Se ele não abrir, copie e cole este link no navegador:\n")
    print(url, "\n")
    webbrowser.open(url)

    limite = time.time() + 300  # espera até 5 minutos
    while not resultado and time.time() < limite:
        servidor.handle_request()
    servidor.server_close()

    if not resultado:
        sys.exit("Tempo esgotado. Rode o script de novo.")
    if resultado.get("error"):
        sys.exit(f"O Spotify recusou o login: {resultado['error']}")
    if resultado.get("state") != state:
        sys.exit("Resposta inesperada (state diferente). Rode o script de novo.")
    if not resultado.get("code"):
        sys.exit("O Spotify não devolveu o código de login.")

    cred = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    corpo = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": resultado["code"],
        "redirect_uri": REDIRECT_URI,
    }).encode()
    req = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=corpo,
        headers={
            "Authorization": f"Basic {cred}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            tokens = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"Erro ao trocar o código por token: {e.code} {e.read().decode()}")

    refresh = tokens.get("refresh_token")
    if not refresh:
        sys.exit("O Spotify não devolveu o refresh token.")

    gravar_env("SPOTIFY_REFRESH_TOKEN", refresh)
    print("Tudo certo! SPOTIFY_REFRESH_TOKEN foi gravado no .env.")
    print("Reinicie o bot para ele usar o login.")


if __name__ == "__main__":
    main()