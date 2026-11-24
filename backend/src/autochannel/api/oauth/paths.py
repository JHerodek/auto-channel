"""Caminhos de retorno do OAuth. Por plataforma: `/api/v1/oauth/{plataforma}/callback`.

O retorno chega ao navegador do sistema, sem o token da instância. A segurança dessas rotas é o
`state` de uso único (com a porta do loopback), o PKCE e o prazo curto (ver oauth/generic.py).
"""

import re

OAUTH_CALLBACK_RE = re.compile(r"/api/v1/oauth/[a-z]+/callback")


def is_oauth_callback_path(path: str) -> bool:
    return OAUTH_CALLBACK_RE.fullmatch(path) is not None
