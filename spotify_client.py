"""
Cliente mínimo da API oficial do Spotify (apenas metadados).
O áudio NÃO vem do Spotify: devolvemos strings "Artista - Música"
para você buscar no YouTube com o yt-dlp, como o bot já faz.

Usa aiohttp (já é dependência do discord.py).

Variáveis de ambiente (.env):
  SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET   -> obrigatórias
  SPOTIFY_REFRESH_TOKEN                      -> gerada por spotify_login.py;
      necessária para ler playlists (o Spotify só libera os itens de
      playlists do usuário logado ou colaborativas). Sem ela, o cliente usa
      o acesso só do app (Client Credentials), que não lê playlists.
"""
import asyncio
import base64
import os
import re
import time

import aiohttp
from dotenv import load_dotenv

load_dotenv()

API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"

# Nenhuma chamada ao Spotify pode ficar presa para sempre
TIMEOUT = aiohttp.ClientTimeout(total=20)

# Aceita links https://open.spotify.com/(intl-xx/)track/ID e URIs spotify:track:ID
_LINK = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z]+/)?|spotify:)(track|album|playlist)[/:]([A-Za-z0-9]+)"
)


def parse_link(texto: str):
    """Retorna (tipo, id) ou None se não for link do Spotify."""
    m = _LINK.search(texto)
    return (m.group(1), m.group(2)) if m else None


def _nome(track: dict) -> str:
    nome = track["name"]
    artistas = ", ".join(a["name"] for a in track.get("artists", []))
    return f"{artistas} - {nome}" if artistas else nome


class SpotifyClient:
    def __init__(self):
        self.client_id = os.environ["SPOTIFY_CLIENT_ID"]
        self.client_secret = os.environ["SPOTIFY_CLIENT_SECRET"]
        self.refresh_token = os.getenv("SPOTIFY_REFRESH_TOKEN") or None
        self._token = None
        self._expira = 0.0
        self._lock = asyncio.Lock()

    async def _get_token(self, session: aiohttp.ClientSession, forcar=False) -> str:
        async with self._lock:
            if not forcar and self._token and time.time() < self._expira - 30:
                return self._token

            cred = base64.b64encode(
                f"{self.client_id}:{self.client_secret}".encode()
            ).decode()
            if self.refresh_token:
                corpo = {
                    "grant_type": "refresh_token",
                    "refresh_token": self.refresh_token,
                }
            else:
                corpo = {"grant_type": "client_credentials"}

            async with session.post(
                TOKEN_URL, data=corpo, headers={"Authorization": f"Basic {cred}"}
            ) as r:
                r.raise_for_status()
                dados = await r.json()

            self._token = dados["access_token"]
            self._expira = time.time() + dados["expires_in"]
            # às vezes o Spotify devolve um refresh token novo
            if dados.get("refresh_token"):
                self.refresh_token = dados["refresh_token"]
            return self._token

    async def _get(self, path: str, params: dict | None = None, _tentativa: int = 0) -> dict:
        async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
            token = await self._get_token(session, forcar=_tentativa > 0)
            url = path if path.startswith("http") else f"{API}{path}"
            async with session.get(
                url, params=params, headers={"Authorization": f"Bearer {token}"}
            ) as r:
                if r.status == 429:
                    espera = int(r.headers.get("Retry-After", "2"))
                    if espera > 10:
                        raise RuntimeError(
                            f"Spotify pediu para esperar {espera}s (limite de requisições)"
                        )
                    await asyncio.sleep(espera)
                    return await self._get(path, params, _tentativa)
                if r.status == 401 and _tentativa == 0:
                    # token pode ter expirado: renova e tenta uma vez
                    return await self._get(path, params, 1)
                r.raise_for_status()
                return await r.json()

    async def faixas_do_link(self, texto: str, limite: int = 50) -> list[str]:
        """Link de faixa, álbum ou playlist -> lista de 'Artista - Música'."""
        parsed = parse_link(texto)
        if not parsed:
            return []
        tipo, sid = parsed

        if tipo == "track":
            return [_nome(await self._get(f"/tracks/{sid}"))]

        if tipo == "album":
            url = f"/albums/{sid}/tracks"
        else:
            # Em 2026 o Spotify renomeou /tracks para /items nas playlists
            url = f"/playlists/{sid}/items"

        resultado: list[str] = []
        params = {"limit": 50}
        while url and len(resultado) < limite:
            pagina = await self._get(url, params)
            for item in pagina.get("items", []):
                # playlists podem trazer "item" (novo) ou "track" (antigo)
                faixa = item.get("item") or item.get("track") or item
                if faixa and faixa.get("name"):
                    resultado.append(_nome(faixa))
            url, params = pagina.get("next"), None
        return resultado[:limite]

    async def buscar(self, consulta: str, limite: int = 5) -> list[str]:
        dados = await self._get(
            "/search", {"q": consulta, "type": "track", "limit": limite}
        )
        return [_nome(t) for t in dados["tracks"]["items"]]


if __name__ == "__main__":
    # Teste rápido: python spotify_client.py
    async def teste():
        sp = SpotifyClient()
        modo = "login de usuário" if sp.refresh_token else "só app (sem playlists)"
        print("Modo:", modo)
        print("Busca:", await sp.buscar("Daft Punk Get Lucky", 3))
        link = input("Cole um link de faixa/álbum/playlist do Spotify: ")
        print(await sp.faixas_do_link(link, 10))

    asyncio.run(teste())