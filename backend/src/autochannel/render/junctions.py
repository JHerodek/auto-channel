"""Segmentos de junção com `xfade` (F3-T13, passo 1): divisão A/B/J pura, sem I/O.

Para uma transição de `d` quadros (sempre par; ímpar sobe para o par seguinte): A perde os
últimos d/2 quadros, B perde os primeiros d/2, e a junção J tem d quadros, feita de
A[fim-d/2 : fim+d/2] e B[início-d/2 : início+d/2]. Assim A' + J + B' = A + B, sem desvio de áudio.
"""

from dataclasses import dataclass
from uuid import UUID

from autochannel.domain.errors import DomainError
from autochannel.render.timeline import Caption, SceneEntry, Timeline


@dataclass(frozen=True)
class JunctionPlan:
    a_frames: int  # A' : quadros de A que ainda são renderizados como cena
    junction_frames: int  # J : quadros do segmento de transição
    b_frames: int  # B' : quadros de B que ainda são renderizados como cena
    d: int  # duração efetiva (par)


def even_duration(d: int) -> int:
    """Transição ímpar sobe para o par seguinte (regra do xfade com metades inteiras)."""
    if d < 2:
        raise DomainError(code="transition.too_short", title="Transição muito curta", status=422)
    return d + (d % 2)


def split_for_junction(a_frames: int, b_frames: int, d: int) -> JunctionPlan:
    """Divide A, B e a junção. Exemplo da ficha: (102, 111, 15) -> A'=94, J=16, B'=103."""
    d = even_duration(d)
    half = d // 2
    if d > min(a_frames, b_frames) // 2:  # regra da timeline: no máximo metade do menor clipe
        raise DomainError(
            code="transition.too_long",
            title="Transição longa demais",
            status=422,
            errors=[{"field": "frame_count", "message": "passa da metade do menor clipe"}],
        )
    return JunctionPlan(
        a_frames=a_frames - half,
        junction_frames=d,
        b_frames=b_frames - half,
        d=d,
    )


@dataclass(frozen=True)
class ScenePiece:
    """Trecho de cena na montagem: a cena menos as metades das junções vizinhas."""

    scene_id: UUID
    entry: SceneEntry  # cena já aparada (frame_count, clip.in_s e legendas ajustados)
    start_frame: int  # posição na montagem final
    frame_count: int


@dataclass(frozen=True)
class JunctionPiece:
    """Segmento J(A,B) de `d` quadros, no ponto de encontro de duas cenas."""

    from_scene_id: UUID
    to_scene_id: UUID
    start_frame: int  # posição na montagem final
    d: int
    kind: str
    # Cenas completas (sem aparar): o hash da junção usa estas, não o lookup por scene_id.
    from_entry: SceneEntry
    to_entry: SceneEntry
    # Início (em segundos, no clipe fonte) dos trechos de A e B. Podem passar do fim de A ou
    # ficar antes do início de B; quem renderiza repete o quadro de borda nesse caso.
    a_tail_from_s: float
    b_head_from_s: float

    @property
    def frame_count(self) -> int:
        return self.d


Piece = ScenePiece | JunctionPiece


def _scene_entry_trimmed(
    entry: SceneEntry, head_frames: int, tail_frames: int, fps: int
) -> SceneEntry:
    if head_frames == 0 and tail_frames == 0:
        return entry  # sem junção dos dois lados: a cena fica exatamente como está
    count = entry.frame_count - head_frames - tail_frames
    head_s = head_frames / fps
    clip = entry.clip.model_copy(update={"in_s": entry.clip.in_s + head_s})
    end_s = count / fps
    captions: list[Caption] = []
    for caption in entry.captions:
        start = max(0.0, caption.start_s - head_s)
        end = min(end_s, caption.end_s - head_s)
        if end > start:
            captions.append(Caption(start_s=start, end_s=end, text=caption.text))
    return entry.model_copy(update={"frame_count": count, "clip": clip, "captions": captions})


def build_montage(timeline: Timeline) -> list[Piece]:
    """Cenas aparadas e junções em ordem. A soma dos quadros é `timeline.total_frames`.

    Cada fronteira com transição vira J de `d` quadros. A e B perdem `d/2` quadros cada no
    encontro, e o áudio mestre não muda. Sem transição, a montagem é a própria timeline.
    """
    fps = timeline.profile.fps
    scenes = timeline.scenes
    durations: list[int | None] = []
    for index in range(len(scenes) - 1):
        transition = scenes[index].transition_out
        if transition is None or transition.kind == "cut":
            durations.append(None)
            continue
        d = even_duration(round(transition.duration_s * fps))
        split_for_junction(scenes[index].frame_count, scenes[index + 1].frame_count, d)
        durations.append(d)

    pieces: list[Piece] = []
    cursor = 0
    for index, entry in enumerate(scenes):
        d_before = durations[index - 1] if index > 0 else None
        d_after = durations[index] if index < len(scenes) - 1 else None
        head = (d_before // 2) if d_before else 0
        tail = (d_after // 2) if d_after else 0
        trimmed = _scene_entry_trimmed(entry, head, tail, fps)
        pieces.append(
            ScenePiece(
                scene_id=entry.scene_id,
                entry=trimmed,
                start_frame=cursor,
                frame_count=trimmed.frame_count,
            )
        )
        cursor += trimmed.frame_count
        if d_after is not None:
            nxt = scenes[index + 1]
            half = d_after // 2
            pieces.append(
                JunctionPiece(
                    from_scene_id=entry.scene_id,
                    to_scene_id=nxt.scene_id,
                    start_frame=cursor,
                    d=d_after,
                    kind=entry.transition_out.kind,  # type: ignore[union-attr]
                    a_tail_from_s=entry.clip.in_s + (entry.frame_count - half) / fps,
                    b_head_from_s=nxt.clip.in_s - half / fps,
                    from_entry=entry,
                    to_entry=nxt,
                )
            )
            cursor += d_after
    if cursor != timeline.total_frames:
        raise DomainError(
            code="timeline.montage_mismatch",
            title="A montagem não bate com a timeline",
            status=500,
        )
    return pieces
