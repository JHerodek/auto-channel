"""Testadores de credencial por provedor (F0-T18a). A F1 registra o de cada adaptador.

Um testador recebe o segredo já decifrado e levanta exceção se a conexão falhar. O segredo
nunca volta na resposta da API: só o status.
"""

from collections.abc import Awaitable, Callable

CredentialTester = Callable[[str], Awaitable[None]]

TESTERS: dict[str, CredentialTester] = {}
