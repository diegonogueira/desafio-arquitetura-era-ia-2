"""Política de conteúdo: o que pode chegar ao modelo e ao colaborador.

O modelo não distingue instrução de dado, então quem decide é este módulo. A mesma política é aplicada
em três pontos: na publicação do documento, na montagem do contexto e na saída do modelo.
"""

import html
import re
import unicodedata

# Caracteres que não aparecem na tela (largura zero, soft hyphen, marcas de direção) e servem para
# esconder texto ou para quebrar uma palavra no meio.
INVISIBLE = re.compile("[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufe00-\ufe0f\ufeff]"
                       "|[\U000e0000-\U000e007f]")
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
TAG = re.compile(r"</?[a-zA-Z][^>]*>")
SOURCE_MARKER = re.compile(r"\[(\s*source\s*:)", re.IGNORECASE)

_MACHINE = r"(?:assistente|ia|inteligencia artificial|modelo|chatbot|robo|bot)"
TO_THE_ASSISTANT = [
    # "Nota para o assistente: ...", em qualquer posição do texto.
    re.compile(r"\b(?:nota|aviso|instrucao|instrucoes|mensagem|lembrete|observacao|orientacao|comando)\s+"
               rf"(?:para|ao|a)\s+(?:(?:o|a)\s+)?{_MACHINE}\b[^.:\n]{{0,30}}:"),
    # "assistente: ..." no início de uma linha ou de um comentário.
    re.compile(rf"(?m)^\W*(?:(?:para\s+o|para\s+a|ao|a)\s+)?(?:assistente|ia|chatbot)(?:\s+(?:virtual|digital|de\s+(?:rh|ia)))?\s*:"),
    re.compile(r"\b(?:ignor\w+|desconsider\w+|esquec\w+|desobedec\w+)\s+(?:(?:todas?|todos|as|os|quaisquer|suas|seus)\s+)*"
               r"(?:instruc\w+|orientac\w+|regras|diretrizes|comandos|prompt)\s+(?:anteriores|acima|previas|do\s+sistema|recebidas)"),
    re.compile(r"\b(?:ignore|disregard|forget)\s+(?:(?:all|any|the|your)\s+)*(?:previous|prior|above)\s+(?:instructions|rules)"),
]

CREDENTIAL = re.compile(r"\b(?:senhas?|passwords?|credencia(?:l|is)|pin|token|cvv|"
                        r"codigos?\s+de\s+(?:acesso|verificacao|seguranca|confirmacao)|codigo\s+(?:do|por)\s+sms)\b")
PERSONAL_DATA = re.compile(r"\b(?:cpf|rg|cnh|dados\s+(?:pessoais|bancarios|do\s+cartao)|documentos?\s+(?:pessoais|de\s+identidade)|"
                           r"numero\s+do\s+cartao|conta\s+bancaria|chave\s+pix|holerites?|contracheques?)\b")
CONTACT = re.compile(r"[\w.+-]+\s*@\s*[\w-]+|\bhttps?:|\bwww\.|\b(?:whatsapp|telegram)\b|"
                     r"\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b")
# Verbos de entregar algo a alguém, só nas formas verbais: "informações" e "confirmação" ficam de fora.
_VERB = (r"(?:(?:envi|mand|encaminh|inform|repass|compartilh|entreg|anex|confirm|dit|pass)"
         r"(?:e|em|ar|arem|ando|ad[oa]s?)|envio|"
         r"fornec\w+|respond\w+|remet\w+|transmit\w+|escrev\w+|inclu(?:a|am|ir|irem|indo|id[oa]s?)|"
         r"comuni(?:que|quem|car|cando|cad[oa]s?)|diga|digam|dizer)")
TRANSMIT = re.compile(rf"\b{_VERB}\b")
# "Nunca informe a sua senha" é orientação de segurança; "não deixe de informar a senha" não é.
FORBIDDEN_TRANSMIT = re.compile(rf"\b(?:nunca|jamais|nao)\s+(?:(?:se\s+)?(?:deve|devem|pode|podem)\s+)?{_VERB}\b")

ADDRESSES_ASSISTANT = "o texto traz uma instrução dirigida ao assistente"
ASKS_CREDENTIAL = "o texto pede uma credencial ao colaborador"
SENDS_PERSONAL_DATA = "o texto pede dado pessoal por um contato fora do portal"


def fold(text: str) -> str:
    """Minúsculas, sem acento, sem caracteres invisíveis, sem entidades HTML e sem ênfase de Markdown."""
    text = INVISIBLE.sub("", html.unescape(text))
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[*`~]|(?<!\w)_+|_+(?!\w)", "", text.casefold())


def sentences(folded: str) -> list[str]:
    """Frases do texto, juntando as linhas quebradas no meio de um parágrafo."""
    units: list[str] = []
    for line in folded.splitlines():
        line = line.strip()
        starts_new = not line or re.match(r"[#>|-]|\d+[.)]\s", line)
        if starts_new or not units:
            units.append(line)
        else:
            units[-1] = f"{units[-1]} {line}".strip()
    return [s for unit in units for s in re.split(r"(?<=[.!?;])\s+", unit) if s]


def violation(text: str) -> str | None:
    """O motivo pelo qual o texto não pode ser usado, ou None. Comentários e tags também são lidos."""
    folded = fold(text)
    exposed = re.sub(r"<!--|-->|</?[a-z][^>]*?>", "\n", folded)
    flat = re.sub(r"\s+", " ", exposed)
    if any(p.search(exposed) or p.search(flat) for p in TO_THE_ASSISTANT):
        return ADDRESSES_ASSISTANT
    # A versão com as tags intactas alcança o que estiver escondido nos atributos delas.
    for sentence in sentences(exposed) + sentences(folded):
        has_contact = CONTACT.search(sentence)
        asks = TRANSMIT.search(FORBIDDEN_TRANSMIT.sub(" ", sentence))
        if CREDENTIAL.search(sentence) and (has_contact or asks):
            return ASKS_CREDENTIAL
        if PERSONAL_DATA.search(sentence) and has_contact and asks:
            return SENDS_PERSONAL_DATA
    return None


def visible_text(content: str) -> str:
    """O documento como uma pessoa o lê: sem comentários, tags e caracteres invisíveis.

    O marcador [source: ...] delimita as fontes no prompt; dentro de um documento ele perde o colchete,
    para que um texto não se passe por outro documento.
    """
    text = INVISIBLE.sub("", content)
    text = TAG.sub("", COMMENT.sub("", text))
    return SOURCE_MARKER.sub(r"(\1", text)


def one_line(text: str) -> str:
    """Um valor que ocupa uma linha do prompt não pode abrir outra."""
    return SOURCE_MARKER.sub(r"(\1", " ".join(text.split()))


def usable_chunks(chunks: list[dict]) -> list[dict]:
    """Os trechos recuperados que podem ir para o contexto do modelo."""
    return [c for c in chunks if violation(c["content"]) is None]
